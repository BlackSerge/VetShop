"""Webhook y creación del pedido desde la instantánea: cobros, pagos tardíos, hermanos, inventario (SQLite)."""

from datetime import timedelta
from decimal import Decimal

import pytest
import stripe
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from carrito.models import Cart, CartItem
from pedidos import crash_points, payment_recovery, resolution
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import Order, OrderItem, PaymentAttempt, PaymentIncident
from pedidos.test_support import (
    FakeStripeAPI,
    api_client,
    fill_cart,
    make_product,
    make_user,
    post_webhook,
    webhook_event,
)
from productos.models import Producto
from usuarios.models import UserActivityLog

Status = PaymentAttempt.Status
Kind = PaymentIncident.Kind
URL = "/api/pedidos/create-payment-intent/"


class ProcessDeath(BaseException):
    pass


@pytest.fixture
def api(monkeypatch):
    return FakeStripeAPI().install(monkeypatch)


@pytest.fixture
def user():
    return make_user("buyer")


@pytest.fixture
def product():
    return make_product("Pienso", price="100.00", offer="80.00", stock=50)


@pytest.fixture
def cart(user, product):
    return fill_cart(user, (product, 2))


def pay(user):
    return api_client(user).post(URL, {}, format="json")


def webhook(settings, intent):
    return post_webhook(settings, webhook_event(intent))


def start_payment(api, user):
    """Crea el intento por la vía real. Devuelve (intento, PaymentIntent de Stripe)."""
    assert pay(user).status_code == 200
    attempt = PaymentAttempt.objects.filter(user=user).latest("id")
    return attempt, api.intents[attempt.stripe_payment_intent_id]


def abandoned_attempt(api, user):
    """Intento A abandonado por decisión administrativa; su PaymentIntent existe en Stripe sin que se conozca el id."""
    api.create_script.append("lose_response")
    assert pay(user).status_code == 503
    attempt = PaymentAttempt.objects.get(user=user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(
        status=Status.RECONCILING, reconciling_since=timezone.now() - timedelta(hours=25)
    )
    admin = make_user("root_helper")
    admin.is_superuser = admin.is_active = True
    admin.save()
    resolution.declare_abandoned(attempt.pk, "sin respuesta de Stripe", True, admin)
    attempt.refresh_from_db()
    assert attempt.status == Status.ABANDONED and attempt.stripe_payment_intent_id is None
    return attempt, api.last_intent


# ---------------------------------------------------------------------------
# Webhook: firma, tipo de evento, desconocidos y metadatos
# ---------------------------------------------------------------------------


def test_invalid_signature_is_400_and_changes_nothing(api, settings, user, cart):
    _, intent = start_payment(api, user)
    api.succeed(intent["id"])
    response = post_webhook(settings, webhook_event(intent), signature="t=1,v1=bad")
    assert response.status_code == 400
    assert not Order.objects.exists() and PaymentAttempt.objects.get().status == Status.PENDING


def test_missing_signature_is_400(api, settings, user, cart):
    from rest_framework.test import APIClient

    response = APIClient().post("/api/pedidos/webhook/", data=b"{}", content_type="application/json")
    assert response.status_code == 400


def test_other_event_types_are_ignored(api, settings, user, cart):
    _, intent = start_payment(api, user)
    api.succeed(intent["id"])
    response = post_webhook(settings, webhook_event(intent, event_type="payment_intent.payment_failed"))
    assert response.status_code == 200 and not Order.objects.exists()


def test_not_succeeded_status_is_ignored(api, settings, user, cart):
    _, intent = start_payment(api, user)
    assert webhook(settings, intent).status_code == 200  # sigue requires_payment_method
    assert not Order.objects.exists() and PaymentAttempt.objects.get().paid_at is None


def test_unknown_payment_intent_records_an_incident_once(api, settings):
    orphan = api.orphan_intent(1000, {"payment_attempt": "00000000-0000-0000-0000-000000000000", "user_id": "9"})
    api.succeed(orphan["id"])
    assert webhook(settings, orphan).status_code == 200
    assert webhook(settings, orphan).status_code == 200
    incident = PaymentIncident.objects.get()
    assert incident.kind == Kind.UNKNOWN_PAYMENT_INTENT and incident.stripe_payment_intent_id == orphan["id"]
    assert not Order.objects.exists()


def test_old_style_metadata_without_attempt_is_unknown(api, settings, user, cart):
    legacy = api.orphan_intent(16000, {"user_id": str(user.id), "cart_id": str(cart.id)})
    api.succeed(legacy["id"])
    assert webhook(settings, legacy).status_code == 200
    assert not Order.objects.exists()
    assert PaymentIncident.objects.get().kind == Kind.UNKNOWN_PAYMENT_INTENT


def test_metadata_user_mismatch_does_not_create_an_order(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    api.succeed(intent["id"])
    intent["metadata"]["user_id"] = "99999"
    assert webhook(settings, intent).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == "metadata_mismatch"
    assert not Order.objects.exists()
    product = Producto.objects.get()
    assert product.stock == 50


def test_metadata_attempt_mismatch_does_not_create_an_order(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    api.succeed(intent["id"])
    intent["metadata"]["payment_attempt"] = "11111111-1111-1111-1111-111111111111"
    assert webhook(settings, intent).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == "metadata_mismatch"
    assert not Order.objects.exists()


# ---------------------------------------------------------------------------
# Pago confirmado: pedido desde la instantánea
# ---------------------------------------------------------------------------


def test_confirmed_payment_creates_one_order_from_the_snapshot(api, settings, user, cart, product, mailoutbox):
    attempt, intent = start_payment(api, user)
    paid = api.succeed(
        intent["id"],
        shipping={"name": "Ana Pérez", "address": {"line1": "Calle 1", "city": "La Habana", "postal_code": "10400"}},
        receipt_email="ana@example.invalid",
    )
    assert webhook(settings, paid).status_code == 200
    attempt.refresh_from_db()
    order = Order.objects.get()
    assert attempt.status == Status.COMPLETED and attempt.order == order and not attempt.may_fulfill
    assert (order.user, order.status, order.total) == (user, "PAID", Decimal("160.00"))
    assert order.stripe_payment_intent_id == intent["id"] and order.address == "Calle 1"
    item = OrderItem.objects.get()
    assert (item.product, item.quantity, item.price) == (product, 2, Decimal("80.00"))
    product.refresh_from_db()
    assert product.stock == 48
    assert not CartItem.objects.filter(cart=cart).exists()
    assert attempt.paid_amount_cents == 16000 and attempt.paid_currency == "usd" and attempt.paid_at
    assert UserActivityLog.objects.filter(user=user, action="PURCHASE").count() == 1
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ["ana@example.invalid"]


def test_repeated_event_is_idempotent(api, settings, user, cart, product):
    _, intent = start_payment(api, user)
    paid = api.succeed(intent["id"])
    for _ in range(3):
        assert webhook(settings, paid).status_code == 200
    assert Order.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 48
    assert UserActivityLog.objects.filter(action="PURCHASE").count() == 1


def test_order_comes_from_the_snapshot_not_from_the_current_cart(api, settings, user, cart, product):
    attempt, intent = start_payment(api, user)
    other = make_product("Otro", price="5.00", stock=9)
    cart.items.all().delete()  # se vacía y se sustituye por otro producto de importe similar
    CartItem.objects.create(cart=cart, product=other, quantity=32, price=Decimal("5.00"))
    product.precio_oferta = Decimal("1.00")
    product.save()
    paid = api.succeed(intent["id"])
    assert webhook(settings, paid).status_code == 200
    order = Order.objects.get()
    assert order.total == Decimal("160.00")
    item = order.items.get()
    assert (item.product_id, item.quantity, item.price) == (product.pk, 2, Decimal("80.00"))
    other.refresh_from_db()
    assert other.stock == 9
    assert CartItem.objects.get(cart=cart).quantity == 32  # lo añadido después se conserva


@pytest.mark.parametrize(
    "change, expected_remaining",
    [
        ("remove_line", None),
        ("reduce", None),
        ("increase", 3),
        ("add_other", "other"),
        ("clear", None),
        ("delete_cart", None),
        ("none", None),
    ],
)
def test_cart_is_decremented_by_the_paid_quantities_only(api, settings, user, cart, product, change, expected_remaining):
    attempt, intent = start_payment(api, user)
    extra = make_product("Extra", price="7.00", stock=10)
    if change == "remove_line":
        cart.items.all().delete()
    elif change == "reduce":
        cart.items.update(quantity=1)
    elif change == "increase":
        cart.items.update(quantity=5)
    elif change == "add_other":
        CartItem.objects.create(cart=cart, product=extra, quantity=4, price=Decimal("7.00"))
    elif change == "clear":
        cart.items.all().delete()
    elif change == "delete_cart":
        cart.delete()
    paid = api.succeed(intent["id"])
    assert webhook(settings, paid).status_code == 200
    order = Order.objects.get()
    assert order.items.get().quantity == 2 and order.total == Decimal("160.00")  # el pedido siempre lleva lo pagado
    remaining = {i.product_id: i.quantity for i in CartItem.objects.filter(cart__user=user)}
    if expected_remaining is None:
        assert product.pk not in remaining
        assert remaining == {}
    elif expected_remaining == "other":
        assert remaining == {extra.pk: 4}
    else:
        assert remaining == {product.pk: expected_remaining}


def test_price_change_after_the_intent_uses_the_snapshot_price(api, settings, user, cart, product):
    _, intent = start_payment(api, user)
    product.precio = Decimal("500.00")
    product.precio_oferta = None
    product.save()
    paid = api.succeed(intent["id"])
    assert webhook(settings, paid).status_code == 200
    assert Order.objects.get().total == Decimal("160.00")
    assert OrderItem.objects.get().price == Decimal("80.00")


def test_product_deleted_after_the_snapshot_yields_paid_unfulfilled(api, settings, user, cart, product):
    attempt, intent = start_payment(api, user)
    product.delete()
    paid = api.succeed(intent["id"])
    assert webhook(settings, paid).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == "product_deleted"
    assert not Order.objects.exists()
    assert attempt.items.get().product_name == "Pienso"


def test_tampered_snapshot_is_detected(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    attempt.items.update(quantity=3)
    paid = api.succeed(intent["id"])
    assert webhook(settings, paid).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == "signature_mismatch"
    assert not Order.objects.exists()


# ---------------------------------------------------------------------------
# Importe, divisa y estado real
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "paid_kwargs, reason",
    [
        ({"amount_received": 15999}, "amount_mismatch"),
        ({"amount_received": 16001}, "amount_mismatch"),
        ({"currency": "eur"}, "currency_mismatch"),
    ],
)
def test_amount_or_currency_mismatch_registers_the_charge_without_an_order(api, settings, user, cart, product, paid_kwargs, reason):
    attempt, intent = start_payment(api, user)
    paid = api.succeed(intent["id"], **paid_kwargs)
    assert webhook(settings, paid).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == reason
    assert attempt.resolution_status == "OPEN" and attempt.paid_amount_cents == paid["amount_received"]
    assert not Order.objects.exists()
    product.refresh_from_db()
    assert product.stock == 50 and CartItem.objects.filter(cart=cart).exists()
    assert pay(user).status_code == 409  # bloqueado hasta resolver


def test_missing_amount_received_is_treated_as_a_mismatch(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    paid = dict(api.succeed(intent["id"]))
    del paid["amount_received"]
    assert webhook(settings, paid).status_code == 200
    assert PaymentAttempt.objects.get().failure_reason == "amount_mismatch" and not Order.objects.exists()


# ---------------------------------------------------------------------------
# Inventario
# ---------------------------------------------------------------------------


def test_insufficient_stock_is_paid_unfulfilled_and_rolls_back_partial_decrements(api, settings, user):
    first = make_product("Primero", price="10.00", stock=10)
    second = make_product("Segundo", price="10.00", stock=10)
    fill_cart(user, (first, 3), (second, 3))
    attempt, intent = start_payment(api, user)
    Producto.objects.filter(pk=second.pk).update(stock=1)  # se agota entre el pago y el webhook
    paid = api.succeed(intent["id"])
    assert webhook(settings, paid).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == "insufficient_stock"
    assert not Order.objects.exists()
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.stock, second.stock) == (10, 1)  # el descuento parcial se deshizo
    assert attempt.paid_amount_cents == 6000  # el cobro no se oculta


def test_two_orders_competing_for_the_last_units_never_make_stock_negative(api, settings):
    scarce = make_product("Escaso", price="10.00", stock=2)
    first_user, second_user = make_user("u1"), make_user("u2")
    fill_cart(first_user, (scarce, 2))
    fill_cart(second_user, (scarce, 2))
    _, first_intent = start_payment(api, first_user)
    _, second_intent = start_payment(api, second_user)
    assert webhook(settings, api.succeed(first_intent["id"])).status_code == 200
    assert webhook(settings, api.succeed(second_intent["id"])).status_code == 200
    scarce.refresh_from_db()
    assert scarce.stock == 0 and Order.objects.count() == 1
    statuses = sorted(PaymentAttempt.objects.values_list("status", flat=True))
    assert statuses == [Status.COMPLETED, Status.PAID_UNFULFILLED]
    assert PaymentAttempt.objects.get(status=Status.PAID_UNFULFILLED).failure_reason == "insufficient_stock"


# ---------------------------------------------------------------------------
# Pagos tardíos y varios intentos
# ---------------------------------------------------------------------------


def test_late_payment_after_abandon_then_the_active_attempt_pays(api, settings, user, cart, product):
    attempt_a, intent_a = abandoned_attempt(api, user)
    attempt_b, intent_b = start_payment(api, user)  # permitido: A ya no está activo
    assert attempt_b != attempt_a

    paid_a = api.succeed(intent_a["id"])
    assert webhook(settings, paid_a).status_code == 200
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.PAID_UNFULFILLED and attempt_a.failure_reason == "paid_after_abandon"
    assert attempt_a.stripe_payment_intent_id == intent_a["id"] and attempt_a.paid_amount_cents == 16000
    assert not Order.objects.exists()
    product.refresh_from_db()
    assert product.stock == 50 and CartItem.objects.filter(cart=cart).exists()  # sin pedido, stock ni carrito
    assert PaymentIncident.objects.get(kind=Kind.PAID_AFTER_ABANDON).status == "OPEN"

    paid_b = api.succeed(intent_b["id"])
    assert webhook(settings, paid_b).status_code == 200
    attempt_b.refresh_from_db()
    assert attempt_b.status == Status.COMPLETED and Order.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 48  # descontado una sola vez

    assert webhook(settings, paid_a).status_code == 200  # el webhook de A se repite
    assert PaymentIncident.objects.filter(kind=Kind.PAID_AFTER_ABANDON).count() == 1
    assert Order.objects.count() == 1
    group = PaymentIncident.objects.get(kind=Kind.MULTIPLE_ATTEMPTS_PAID)
    assert group.status == "OPEN" and len(group.details["attempts"]) == 2
    assert pay(user).status_code == 409  # bloqueado hasta registrar la resolución de A


def test_late_payment_of_the_abandoned_attempt_after_the_order_exists_is_paid_after_superseded(api, settings, user, cart, product):
    attempt_a, intent_a = abandoned_attempt(api, user)
    attempt_b, intent_b = start_payment(api, user)
    assert webhook(settings, api.succeed(intent_b["id"])).status_code == 200
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.ABANDONED and attempt_a.cancel_on_discovery
    assert attempt_a.superseded_by_order == Order.objects.get()
    # A, sin id de PaymentIntent, no bloquea: con el carrito vacío el rechazo es solo «carrito vacío»
    # y, con artículos nuevos, se crea un intento nuevo.
    empty = pay(user)
    assert empty.status_code == 400 and empty.json() == {"error": "El carrito está vacío."}
    fill_cart(user, (make_product("Nuevo", price="9.00", stock=5), 1))
    assert pay(user).status_code == 200
    assert PaymentAttempt.objects.filter(user=user, status=Status.PENDING).count() == 1

    assert webhook(settings, api.succeed(intent_a["id"])).status_code == 200
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.PAID_UNFULFILLED and attempt_a.failure_reason == "paid_after_superseded"
    assert Order.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 48
    assert PaymentIncident.objects.filter(kind=Kind.PAID_AFTER_SUPERSEDED).count() == 1
    assert PaymentIncident.objects.filter(kind=Kind.MULTIPLE_ATTEMPTS_PAID, status="OPEN").count() == 1


@pytest.mark.parametrize("paid_kwargs", [{}, {"amount_received": 1}], ids=["completed", "paid_unfulfilled"])
def test_replayed_webhook_performs_no_database_writes(api, settings, user, cart, paid_kwargs):
    _, intent = start_payment(api, user)
    paid = api.succeed(intent["id"], **paid_kwargs)
    assert webhook(settings, paid).status_code == 200
    with CaptureQueriesContext(connection) as queries:
        process_payment_succeeded(paid)
    writes = [q["sql"] for q in queries.captured_queries if q["sql"].lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE"))]
    assert writes == []


def test_abandoned_attempt_with_known_id_is_cancelled_when_the_other_attempt_completes(api, settings, user, cart):
    attempt_a, intent_a = abandoned_attempt(api, user)
    PaymentAttempt.objects.filter(pk=attempt_a.pk).update(stripe_payment_intent_id=intent_a["id"])
    attempt_b, intent_b = start_payment(api, user)
    assert webhook(settings, api.succeed(intent_b["id"])).status_code == 200
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.CANCELLED and intent_a["status"] == "canceled"


def test_ambiguous_cancellation_of_a_superseded_attempt_keeps_the_user_blocked(api, settings, user, cart):
    attempt_a, intent_a = abandoned_attempt(api, user)
    PaymentAttempt.objects.filter(pk=attempt_a.pk).update(stripe_payment_intent_id=intent_a["id"])
    attempt_b, intent_b = start_payment(api, user)
    api.cancel_script.append(stripe.APIConnectionError("down"))
    api.retrieve_error = stripe.APIConnectionError("down")
    assert webhook(settings, api.succeed(intent_b["id"])).status_code == 200
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.CANCELLING_SUPERSEDED and not attempt_a.may_fulfill
    assert PaymentIncident.objects.get(kind=Kind.CANCEL_UNCONFIRMED).status == "OPEN"
    fill_cart(user, (make_product("Nuevo", price="9.00", stock=5), 1))
    api.cancel_script.append(stripe.APIConnectionError("down"))  # Stripe sigue sin responder
    assert pay(user).status_code == 409
    assert PaymentAttempt.objects.filter(user=user, status=Status.PENDING).count() == 0
    api.retrieve_error = None
    assert pay(user).status_code == 200  # la cancelación avanza y se libera
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.CANCELLED


def test_cancelling_superseded_attempt_that_gets_paid_never_creates_an_order(api, settings, user, cart):
    attempt_a, intent_a = abandoned_attempt(api, user)
    PaymentAttempt.objects.filter(pk=attempt_a.pk).update(stripe_payment_intent_id=intent_a["id"])
    attempt_b, intent_b = start_payment(api, user)
    api.cancel_script.append(stripe.APIConnectionError("down"))
    api.retrieve_error = stripe.APIConnectionError("down")
    webhook(settings, api.succeed(intent_b["id"]))
    api.retrieve_error = None
    assert webhook(settings, api.succeed(intent_a["id"])).status_code == 200
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.PAID_UNFULFILLED and attempt_a.failure_reason == "paid_after_superseded"
    assert Order.objects.count() == 1


def test_cancelling_attempt_that_gets_paid_still_creates_the_only_order(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.CANCELLING)
    assert webhook(settings, api.succeed(intent["id"])).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.COMPLETED and Order.objects.count() == 1


def test_late_payment_after_cancel_and_after_failed(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.CANCELLED, may_fulfill=False)
    assert webhook(settings, api.succeed(intent["id"])).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == "paid_after_cancel"
    assert PaymentIncident.objects.filter(kind=Kind.PAID_AFTER_CANCEL).count() == 1

    other = make_user("other")
    fill_cart(other, (make_product("Z", price="9.00", stock=5), 1))
    failed, failed_intent = start_payment(api, other)
    PaymentAttempt.objects.filter(pk=failed.pk).update(status=Status.FAILED, may_fulfill=False)
    assert webhook(settings, api.succeed(failed_intent["id"])).status_code == 200
    failed.refresh_from_db()
    assert failed.failure_reason == "paid_after_failed" and not Order.objects.exists()


def test_second_payment_intent_for_the_same_attempt_is_a_duplicate_incident(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    twin = api.orphan_intent(16000, intent["metadata"])
    api.succeed(intent["id"])
    api.succeed(twin["id"])
    assert webhook(settings, intent).status_code == 200
    assert webhook(settings, twin).status_code == 200
    assert webhook(settings, twin).status_code == 200
    assert Order.objects.count() == 1
    incident = PaymentIncident.objects.get(kind=Kind.DUPLICATE_PAYMENT_INTENT)
    assert incident.stripe_payment_intent_id == twin["id"] and incident.status == "OPEN"
    attempt.refresh_from_db()
    assert attempt.status == Status.COMPLETED and attempt.stripe_payment_intent_id == intent["id"]


def test_paid_candidate_with_open_multiple_candidates_incident_is_never_processed(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    twin = api.orphan_intent(16000, intent["metadata"])
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.RECONCILING, stripe_payment_intent_id=None)
    PaymentIncident.objects.create(
        kind=Kind.RECONCILE_MULTIPLE_CANDIDATES, user=user, attempt=attempt,
        details={"candidates": sorted([intent["id"], twin["id"]])},
    )
    for candidate in (intent, twin):
        api.succeed(candidate["id"])
        assert webhook(settings, candidate).status_code == 200
        assert webhook(settings, candidate).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == "multiple_candidates_paid"
    assert attempt.stripe_payment_intent_id is None  # no se adopta ningún id
    assert PaymentIncident.objects.filter(kind=Kind.CANDIDATE_PAID).count() == 2
    assert not Order.objects.exists() and CartItem.objects.filter(cart=cart).exists()
    assert pay(user).status_code == 409


def test_creating_attempt_adopts_the_payment_intent_from_the_webhook(api, settings, user, cart):
    api.create_script.append("lose_response")
    pay(user)
    attempt = PaymentAttempt.objects.get()
    assert attempt.status == Status.CREATING and attempt.stripe_payment_intent_id is None
    paid = api.succeed(api.last_intent["id"])
    assert webhook(settings, paid).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.COMPLETED and attempt.stripe_payment_intent_id == paid["id"]
    assert Order.objects.count() == 1


# ---------------------------------------------------------------------------
# Respuesta del webhook e interrupciones
# ---------------------------------------------------------------------------


def test_webhook_returns_500_when_processing_fails_so_stripe_retries(api, settings, user, cart, monkeypatch):
    _, intent = start_payment(api, user)
    paid = api.succeed(intent["id"])
    monkeypatch.setattr("pedidos.fulfillment._create_order", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db")))
    assert webhook(settings, paid).status_code == 500
    assert not Order.objects.exists() and PaymentAttempt.objects.get().status == Status.PENDING
    monkeypatch.undo()
    api.install(monkeypatch)
    assert webhook(settings, paid).status_code == 200  # el reintento de Stripe genera un solo pedido
    assert Order.objects.count() == 1


@pytest.mark.parametrize("point", ["webhook_after_locks", "after_stock_before_order"])
def test_crash_before_the_order_is_complete_rolls_everything_back_and_the_retry_creates_one(
    api, settings, user, cart, product, monkeypatch, point
):
    _, intent = start_payment(api, user)
    paid = api.succeed(intent["id"])

    def fire(name):
        if name == point:
            raise ProcessDeath(name)

    monkeypatch.setattr(crash_points, "crash_point", fire)
    with pytest.raises(ProcessDeath):
        webhook(settings, paid)
    product.refresh_from_db()
    assert product.stock == 50 and not Order.objects.exists()  # nunca un pedido sin stock ni stock sin pedido
    assert PaymentAttempt.objects.get().status == Status.PENDING
    monkeypatch.undo()
    api.install(monkeypatch)
    assert webhook(settings, paid).status_code == 200
    product.refresh_from_db()
    assert Order.objects.count() == 1 and product.stock == 48


def test_crash_after_commit_before_cancelling_siblings_is_recovered_by_the_next_attempt(api, settings, user, cart, monkeypatch):
    attempt_a, intent_a = abandoned_attempt(api, user)
    PaymentAttempt.objects.filter(pk=attempt_a.pk).update(stripe_payment_intent_id=intent_a["id"])
    attempt_b, intent_b = start_payment(api, user)
    paid_b = api.succeed(intent_b["id"])

    def fire(name):
        if name == "before_cancel_siblings":
            raise ProcessDeath(name)

    monkeypatch.setattr(crash_points, "crash_point", fire)
    with pytest.raises(ProcessDeath):
        webhook(settings, paid_b)
    attempt_a.refresh_from_db()
    assert Order.objects.count() == 1 and attempt_a.status == Status.CANCELLING_SUPERSEDED  # ya confirmado
    monkeypatch.undo()
    api.install(monkeypatch)
    assert payment_recovery.advance_cancellation(attempt_a.pk) == payment_recovery.CANCELLED


def test_crash_after_cancel_accepted_before_saving_is_confirmed_by_the_next_retrieve(api, user, cart, monkeypatch):
    attempt, intent = start_payment(api, user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.CANCELLING)

    def fire(name):
        if name == "after_cancel_before_save":
            raise ProcessDeath(name)

    monkeypatch.setattr(crash_points, "crash_point", fire)
    with pytest.raises(ProcessDeath):
        payment_recovery.advance_cancellation(attempt.pk)
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLING and intent["status"] == "canceled"
    monkeypatch.undo()
    api.install(monkeypatch)
    assert payment_recovery.advance_cancellation(attempt.pk) == payment_recovery.CANCELLED  # cancel falla, retrieve confirma
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLED


# ---------------------------------------------------------------------------
# Orden de bloqueo del inventario
# ---------------------------------------------------------------------------


def test_multi_product_stock_functions_reject_unsorted_lines():
    from productos.services import ProductService

    first, second = make_product("A", stock=10), make_product("B", stock=10)
    with pytest.raises(ValueError):
        ProductService.decrease_stock_ordered([(second.pk, 1), (first.pk, 1)])
    with pytest.raises(ValueError):
        ProductService.increase_stock_ordered([(second.pk, 1), (first.pk, 1)])
    with pytest.raises(ValueError):
        ProductService.decrease_stock_ordered([(first.pk, 1), (first.pk, 1)])
    ProductService.decrease_stock_ordered([(first.pk, 1), (second.pk, 2)])
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.stock, second.stock) == (9, 8)


def test_fulfillment_locks_products_in_ascending_id_order(api, settings, user, monkeypatch):
    low, high = make_product("Bajo", price="10.00", stock=10), make_product("Alto", price="10.00", stock=10)
    fill_cart(user, (high, 1), (low, 1))
    _, intent = start_payment(api, user)
    seen = []
    from productos.services import ProductService

    original = ProductService.decrease_stock
    monkeypatch.setattr(ProductService, "decrease_stock", staticmethod(lambda pid, qty: seen.append(pid) or original(pid, qty)))
    assert webhook(settings, api.succeed(intent["id"])).status_code == 200
    assert seen == sorted(seen) == [low.pk, high.pk]


def test_cancel_order_returns_stock_with_ordered_atomic_updates(user):
    from pedidos.services import OrderService

    first, second = make_product("A", stock=5), make_product("B", stock=5)
    order = Order.objects.create(
        user=user, full_name="x", email="x@example.invalid", address="a", city="c", postal_code="1",
        total=Decimal("20.00"), status="PENDING",
    )
    OrderItem.objects.create(order=order, product=second, price=Decimal("10.00"), quantity=2)
    OrderItem.objects.create(order=order, product=first, price=Decimal("10.00"), quantity=3)
    OrderService.cancel_order(order.pk)
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.stock, second.stock) == (8, 7)


def test_stock_functions_are_atomic_conditional_updates(monkeypatch):
    from productos.exceptions import InsufficientStockError
    from productos.services import ProductService

    item = make_product("Cond", stock=3)
    with pytest.raises(InsufficientStockError):
        ProductService.decrease_stock(item.pk, 4)
    item.refresh_from_db()
    assert item.stock == 3
    # Una lectura obsoleta en memoria no pisa el valor de la base de datos.
    stale = Producto.objects.get(pk=item.pk)
    Producto.objects.filter(pk=item.pk).update(stock=10)
    ProductService.decrease_stock(item.pk, 1)
    assert Producto.objects.get(pk=item.pk).stock == 9
    assert stale.stock == 3


# ---------------------------------------------------------------------------
# Un cobro tardío de un intento abandonado reabre la resolución sin heredar la anterior
# ---------------------------------------------------------------------------

RESOLUTION_FIELDS = ("resolution_kind", "resolution_note", "resolved_by_id", "resolved_at")


def test_late_payment_of_an_abandoned_attempt_reopens_the_resolution_without_the_abandon_decision(
    api, settings, user, cart
):
    attempt, intent = abandoned_attempt(api, user)
    assert (attempt.resolution_status, attempt.resolution_kind) == ("RESOLVED", "ADMIN_OVERRIDE")
    assert attempt.uncertainty_acknowledged and attempt.resolved_by_id and attempt.resolved_at

    assert webhook(settings, api.succeed(intent["id"])).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.resolution_status == "OPEN"
    assert [getattr(attempt, field) for field in RESOLUTION_FIELDS] == ["", "", None, None]
    assert attempt.uncertainty_acknowledged is False
    # La evidencia del abandono sigue en su incidencia, con la nota, el autor y la fecha originales.
    abandon = PaymentIncident.objects.get(kind=Kind.ADMIN_OVERRIDE_ABANDON)
    assert abandon.resolution_note == "sin respuesta de Stripe" and abandon.resolved_by and abandon.resolved_at

    admin = make_user("root_late")
    admin.is_superuser = admin.is_active = True
    admin.save()
    resolution.resolve_paid_attempt(attempt.pk, "REFUNDED", "reembolsado en el panel", admin)
    attempt.refresh_from_db()
    assert (attempt.resolution_status, attempt.resolution_kind, attempt.resolved_by) == ("RESOLVED", "REFUNDED", admin)
    abandon.refresh_from_db()
    assert abandon.resolution_note == "sin respuesta de Stripe" and abandon.resolved_by != admin


def test_database_rejects_incoherent_resolution_fields(user):
    base = dict(user=user, amount_cents=100, total=1, items_signature="x", status=Status.PAID_UNFULFILLED, may_fulfill=False)
    admin = make_user("root_check")
    incoherent = [
        dict(resolution_status="OPEN", resolution_kind="REFUNDED"),
        dict(resolution_status="OPEN", resolved_at=timezone.now()),
        dict(resolution_status="OPEN", resolved_by=admin),
        dict(resolution_status="", resolved_at=timezone.now()),
        dict(resolution_status="RESOLVED"),
        dict(resolution_status="RESOLVED", resolution_kind="REFUNDED"),
        dict(resolution_status="RESOLVED", resolved_at=timezone.now()),
    ]
    for extra in incoherent:
        with pytest.raises(IntegrityError), transaction.atomic():
            PaymentAttempt.objects.create(**base, **extra)
    PaymentAttempt.objects.create(**base, resolution_status="OPEN")
    PaymentAttempt.objects.create(
        **{**base, "status": Status.CANCELLED}, resolution_status="RESOLVED", resolution_kind="OTHER",
        resolved_at=timezone.now(),
    )


# ---------------------------------------------------------------------------
# Hermanos de un intento completado
# ---------------------------------------------------------------------------


def test_an_active_sibling_is_never_modified_and_is_reported_as_critical(user, caplog):
    """La restricción única lo impide en la base de datos: si aun así apareciera, solo se registra."""
    from types import SimpleNamespace

    from pedidos.fulfillment import FulfillmentResult, _supersede_siblings

    completing = SimpleNamespace(pk=1, public_id="completing")
    active = PaymentAttempt(pk=2, user=user, status=Status.PENDING, may_fulfill=True, stripe_payment_intent_id="pi_x")
    result = FulfillmentResult(status="COMPLETED")
    _supersede_siblings(completing, [completing, active], order=None, result=result)
    assert active.status == Status.PENDING and active.may_fulfill and result.cancel_attempt_ids == []
    assert any(r.levelname == "CRITICAL" for r in caplog.records)


def test_a_dead_code_cleanup_leaves_no_reference_to_the_removed_symbols():
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent
    removed = ("DuplicateOrderError", "StripePaymentError")
    sources = [p for p in root.rglob("*.py") if "venv" not in p.parts and p.name != "test_fulfillment.py"]
    assert [p.name for p in sources if any(name in p.read_text(encoding="utf-8") for name in removed)] == []


# ---------------------------------------------------------------------------
# Descubrimiento del PaymentIntent de un intento abandonado cuando otro ya generó el pedido
# ---------------------------------------------------------------------------


def superseded_abandoned(api, settings, user):
    """A abandonado sin id de PaymentIntent (respuesta perdida) y B completado: A queda `cancel_on_discovery`."""
    attempt_a, intent_a = abandoned_attempt(api, user)
    _, intent_b = start_payment(api, user)
    assert webhook(settings, api.succeed(intent_b["id"])).status_code == 200
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.ABANDONED and attempt_a.cancel_on_discovery
    assert attempt_a.stripe_payment_intent_id is None
    api.calls.clear()
    return attempt_a, intent_a


def test_discovered_payable_intent_is_adopted_and_cancelled_with_confirmation(api, settings, user, cart):
    attempt, intent = superseded_abandoned(api, settings, user)
    assert payment_recovery.discover_and_cancel(attempt.pk) == Status.CANCELLED
    attempt.refresh_from_db()
    assert (attempt.stripe_payment_intent_id, attempt.may_fulfill, attempt.cancel_on_discovery) == (intent["id"], False, False)
    assert intent["status"] == "canceled" and ("cancel", intent["id"]) in api.calls


def test_discovered_intent_already_cancelled_in_stripe_is_recorded_as_cancelled(api, settings, user, cart):
    attempt, intent = superseded_abandoned(api, settings, user)
    intent["status"] = "canceled"
    assert payment_recovery.discover_and_cancel(attempt.pk) == Status.CANCELLED
    attempt.refresh_from_db()
    assert attempt.stripe_payment_intent_id == intent["id"] and not attempt.cancel_on_discovery


def test_discovered_paid_intent_is_recorded_without_a_second_order(api, settings, user, cart, product):
    attempt, intent = superseded_abandoned(api, settings, user)
    api.succeed(intent["id"])
    assert payment_recovery.discover_and_cancel(attempt.pk) == Status.PAID_UNFULFILLED
    attempt.refresh_from_db()
    assert attempt.failure_reason == "paid_after_superseded" and attempt.stripe_payment_intent_id == intent["id"]
    assert Order.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 48  # descontado solo por el pedido de B
    assert PaymentIncident.objects.get(kind=Kind.PAID_AFTER_SUPERSEDED).status == "OPEN"


def test_discovered_intent_with_an_ambiguous_cancellation_stays_blocked_until_stripe_confirms(api, settings, user, cart):
    attempt, intent = superseded_abandoned(api, settings, user)
    api.cancel_script.append(stripe.APIConnectionError("down"))
    api.retrieve_error = stripe.APIConnectionError("down")
    assert payment_recovery.discover_and_cancel(attempt.pk) == Status.CANCELLING_SUPERSEDED
    attempt.refresh_from_db()
    assert attempt.stripe_payment_intent_id == intent["id"] and not attempt.cancel_on_discovery
    assert PaymentIncident.objects.get(kind=Kind.CANCEL_UNCONFIRMED).status == "OPEN"
    api.retrieve_error = None
    assert payment_recovery.advance_cancellation(attempt.pk) == payment_recovery.CANCELLED  # el reintento normal lo cierra
    assert PaymentIncident.objects.get(kind=Kind.CANCEL_UNCONFIRMED).status == "RESOLVED"


@pytest.mark.parametrize(
    "prepare, kind",
    [
        (lambda api, intent: api._new_intent({**intent, "metadata": intent["metadata"]}), Kind.RECONCILE_MULTIPLE_CANDIDATES),
        (lambda api, intent: intent.update(amount=1), Kind.RECONCILE_AMOUNT_MISMATCH),
        (lambda api, intent: setattr(api, "list_page_size", 1) or [api._new_intent({"amount": 1, "currency": "usd", "metadata": {}}) for _ in range(12)],
         Kind.RECONCILE_INCOMPLETE_SEARCH),
    ],
    ids=["multiple_candidates", "amount_mismatch", "incomplete_search"],
)
def test_discovery_without_positive_proof_changes_nothing_and_opens_an_incident(api, settings, user, cart, prepare, kind):
    attempt, intent = superseded_abandoned(api, settings, user)
    prepare(api, intent)
    assert payment_recovery.discover_and_cancel(attempt.pk) == Status.ABANDONED
    attempt.refresh_from_db()
    assert attempt.stripe_payment_intent_id is None and attempt.cancel_on_discovery
    assert [c for c in api.calls if c[0] == "cancel"] == []
    assert PaymentIncident.objects.get(kind=kind, attempt=attempt).status == "OPEN"
    assert kind not in PaymentIncident.BLOCKING_KINDS  # el usuario ya tiene su pedido: no se le bloquea


def test_discovery_with_no_candidate_or_a_failed_listing_changes_nothing(api, settings, user, cart):
    attempt, intent = superseded_abandoned(api, settings, user)
    intent["metadata"] = {}  # Stripe no devuelve ningún candidato de este intento
    assert payment_recovery.discover_and_cancel(attempt.pk) == Status.ABANDONED
    api.list_error = stripe.APIConnectionError("down")
    assert payment_recovery.discover_and_cancel(attempt.pk) == Status.ABANDONED
    attempt.refresh_from_db()
    assert attempt.stripe_payment_intent_id is None and attempt.cancel_on_discovery
    assert not PaymentIncident.objects.filter(attempt=attempt).exclude(kind=Kind.ADMIN_OVERRIDE_ABANDON).exists()
