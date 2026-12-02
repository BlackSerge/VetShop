"""Creación de pagos: IDOR, instantánea, idempotencia, errores de Stripe y recuperación (SQLite)."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest
import stripe
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient
from django.utils import timezone

from carrito.models import Cart, CartItem
from operaciones.freeze import State
from operaciones.models import OperationsFreeze
from pedidos import crash_points, payment_attempts
from pedidos.models import ExternalPaymentCall, Order, PaymentAttempt, PaymentIncident
from pedidos.test_support import FakeStripeAPI, api_client, fill_cart, make_product, make_user

URL = "/api/pedidos/create-payment-intent/"
Status = PaymentAttempt.Status


class ProcessDeath(BaseException):
    """Imita la muerte del proceso: no la captura ningún `except Exception`."""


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


def pay(user, **body):
    return api_client(user).post(URL, body, format="json")


def crash_at(monkeypatch, point):
    def fire(name):
        if name == point:
            raise ProcessDeath(name)

    monkeypatch.setattr(crash_points, "crash_point", fire)


def only_attempt():
    return PaymentAttempt.objects.get()


def age_open_tickets():
    """Pasa el tiempo: el ticket abierto de un proceso muerto deja de parecer una llamada en curso."""
    ExternalPaymentCall.objects.filter(outcome=ExternalPaymentCall.Outcome.IN_FLIGHT).update(
        started_at=timezone.now() - timedelta(minutes=1)
    )


# ---------------------------------------------------------------------------
# Propiedad: el carrito siempre es el del usuario autenticado
# ---------------------------------------------------------------------------


def test_anonymous_cannot_create_payment(api, cart):
    response = APIClient().post(URL, {}, format="json")
    assert response.status_code == 401
    assert api.calls == []


def test_other_users_cart_id_is_404_without_stripe(api, cart, product):
    attacker = make_user("attacker")
    fill_cart(attacker, (product, 1))
    response = pay(attacker, cart_id=cart.id)
    assert response.status_code == 404
    assert api.calls == [] and not PaymentAttempt.objects.exists()
    assert not Order.objects.exists()


@pytest.mark.parametrize("bad", ["abc", "9999999", -1, True, [1], {"id": 1}])
def test_manipulated_cart_id_is_404_without_stripe(api, user, cart, bad):
    response = pay(user, cart_id=bad)
    assert response.status_code == 404
    assert api.calls == []


def test_own_cart_id_and_missing_cart_id_both_work(api, user, cart):
    assert pay(user, cart_id=cart.id).status_code == 200
    # Repetir con el mismo carrito devuelve el mismo PaymentIntent.
    assert pay(user).status_code == 200
    assert len(api.created_calls()) == 1


def test_attacker_cart_is_used_not_the_victims_even_if_empty(api, product, cart):
    attacker = make_user("attacker2")
    response = pay(attacker)  # sin cart_id y sin carrito propio
    assert response.status_code == 400
    assert api.calls == []


def test_amount_and_products_from_frontend_are_ignored(api, user, cart):
    response = pay(user, amount=1, items=[{"product": 999, "price": "0.01"}], total="0.01", currency="eur")
    assert response.status_code == 200
    attempt = only_attempt()
    assert attempt.amount_cents == 16000 and attempt.currency == "usd"
    assert api.last_intent["amount"] == 16000 and api.last_intent["currency"] == "usd"


def test_metadata_sent_to_stripe_identifies_attempt_and_user(api, user, cart):
    pay(user)
    attempt = only_attempt()
    assert api.last_intent["metadata"] == {"payment_attempt": str(attempt.public_id), "user_id": str(user.id)}


def test_frozen_operations_return_503_before_anything(api, user, cart):
    OperationsFreeze.objects.filter(pk=1).update(state=State.FROZEN)
    assert pay(user).status_code == 503
    assert api.calls == [] and not PaymentAttempt.objects.exists()


# ---------------------------------------------------------------------------
# Instantánea
# ---------------------------------------------------------------------------


def test_snapshot_uses_server_prices_with_offer_and_updates_stale_cart_prices(api, user, product, cart):
    regular = make_product("Collar", price="30.00", stock=10)
    CartItem.objects.create(cart=cart, product=regular, quantity=1, price=Decimal("0.01"))
    assert pay(user).status_code == 200
    attempt = only_attempt()
    lines = {line.product_name: line for line in attempt.items.all()}
    assert lines["Pienso"].unit_price == Decimal("80.00") and lines["Pienso"].regular_price == Decimal("100.00")
    assert lines["Collar"].unit_price == Decimal("30.00") and lines["Collar"].regular_price == Decimal("30.00")
    assert attempt.total == Decimal("190.00") and attempt.amount_cents == 19000
    assert {i.price for i in CartItem.objects.filter(cart=cart)} == {Decimal("80.00"), Decimal("30.00")}


def test_amount_cents_has_no_floating_point_errors(api, user):
    product = make_product("Raro", price="0.30", stock=100)
    fill_cart(user, (product, 3))  # 3 * 0.30 = 0.90 (en coma flotante 0.8999999...)
    assert pay(user).status_code == 200
    assert only_attempt().amount_cents == 90


def test_snapshot_copies_name_sku_price_and_quantity(api, user, product, cart):
    pay(user)
    item = only_attempt().items.get()
    assert (item.product_name, item.sku, item.quantity) == ("Pienso", product.sku, 2)
    assert item.product_id_snapshot == product.pk and item.line_total == Decimal("160.00")


def test_snapshot_survives_price_change_and_product_deletion(api, user, product, cart):
    pay(user)
    product_id, sku = product.pk, product.sku
    product.precio_oferta = Decimal("1.00")
    product.nombre = "Renombrado"
    product.save()
    product.delete()
    item = only_attempt().items.get()
    assert item.product is None  # SET_NULL
    assert (item.product_id_snapshot, item.product_name, item.sku) == (product_id, "Pienso", sku)
    assert item.unit_price == Decimal("80.00")


def test_signature_depends_on_snapshot_only_and_detects_tampering(api, user, cart):
    pay(user)
    attempt = only_attempt()
    assert payment_attempts.attempt_signature(attempt) == attempt.items_signature
    attempt.items.update(quantity=3)
    assert payment_attempts.attempt_signature(attempt) != attempt.items_signature


def test_inactive_product_and_insufficient_stock_are_rejected_without_stripe(api, user, product, cart):
    product.stock = 1
    product.save()
    assert pay(user).status_code == 409
    product.stock = 50
    product.is_active = False
    product.save()
    assert pay(user).status_code == 409
    assert api.calls == [] and not PaymentAttempt.objects.exists()


def test_empty_cart_and_amount_below_minimum_are_rejected_without_stripe(api, user):
    Cart.objects.create(user=user)
    assert pay(user).status_code == 400
    cheap = make_product("Barato", price="0.10", stock=10)
    fill_cart(user, (cheap, 1))
    response = pay(user)
    assert response.status_code == 400 and response.json()["code"] == "INVALID_PAYMENT_AMOUNT"
    assert api.calls == [] and not PaymentAttempt.objects.exists()


# ---------------------------------------------------------------------------
# Idempotencia y reutilización
# ---------------------------------------------------------------------------


def test_repeated_request_reuses_the_payment_intent_without_creating_another(api, user, cart):
    first = pay(user).json()["clientSecret"]
    second = pay(user).json()["clientSecret"]
    assert first == second
    assert len(api.created_calls()) == 1 and PaymentAttempt.objects.count() == 1
    assert ("retrieve", api.last_intent["id"]) in api.calls


def test_idempotency_key_is_stable_and_based_on_the_attempt(api, user, cart):
    pay(user)
    attempt = only_attempt()
    assert api.created_calls() == [("create", f"vetshop-attempt-{attempt.public_id}")]


def test_client_secret_is_only_returned_after_the_intent_id_is_stored(api, user, cart, monkeypatch):
    crash_at(monkeypatch, "after_stripe_create")
    with pytest.raises(ProcessDeath):
        pay(user)
    attempt = only_attempt()
    assert attempt.status == Status.CREATING and attempt.stripe_payment_intent_id is None


def test_new_attempt_for_changed_cart_cancels_the_previous_one_first(api, user, product, cart):
    pay(user)
    first = only_attempt()
    first_intent = first.stripe_payment_intent_id
    CartItem.objects.filter(cart=cart).update(quantity=3)
    response = pay(user)
    assert response.status_code == 200
    first.refresh_from_db()
    assert first.status == Status.CANCELLED and not first.may_fulfill
    assert api.intents[first_intent]["status"] == "canceled"
    second = PaymentAttempt.objects.exclude(pk=first.pk).get()
    assert second.status == Status.PENDING and second.amount_cents == 24000
    assert len(api.created_calls()) == 2


def test_changed_cart_with_unconfirmed_cancellation_blocks_and_creates_nothing(api, user, cart):
    pay(user)
    CartItem.objects.filter(cart=cart).update(quantity=3)
    api.cancel_script.append(stripe.APIConnectionError("down"))
    api.retrieve_error = stripe.APIConnectionError("down")
    response = pay(user)
    assert response.status_code == 409
    first = only_attempt()
    assert first.status == Status.CANCELLING and first.may_fulfill
    assert PaymentIncident.objects.get().kind == PaymentIncident.Kind.CANCEL_UNCONFIRMED
    assert len(api.created_calls()) == 1
    # Sigue bloqueado hasta que Stripe confirme la cancelación; entonces avanza y se libera.
    api.retrieve_error = None
    response = pay(user)
    assert response.status_code == 200
    first.refresh_from_db()
    assert first.status == Status.CANCELLED
    assert PaymentIncident.objects.get().status == PaymentIncident.Status.RESOLVED


def test_changed_cart_when_previous_intent_was_already_paid_reports_completed(api, user, product, cart):
    pay(user)
    api.succeed(api.last_intent["id"])  # el webhook todavía no llegó
    CartItem.objects.filter(cart=cart).update(quantity=3)
    response = pay(user)
    assert response.status_code == 409 and response.json()["code"] == "PAYMENT_ALREADY_COMPLETED"
    assert Order.objects.count() == 1 and only_attempt().status == Status.COMPLETED


@pytest.mark.parametrize(
    "make_unviable, status_code, code",
    [
        (lambda cart, product: CartItem.objects.filter(cart=cart).delete(), 400, None),  # la vista no añade `code` a estos dos errores
        (lambda cart, product: product.__class__.objects.filter(pk=product.pk).update(stock=1), 409, None),
        (lambda cart, product: product.__class__.objects.filter(pk=product.pk).update(is_active=False), 409, "PRODUCT_NOT_AVAILABLE"),
    ],
    ids=["empty_cart", "insufficient_stock", "inactive_product"],
)
def test_pending_attempt_with_an_unviable_cart_is_cancelled_in_stripe(
    api, user, product, cart, make_unviable, status_code, code
):
    pay(user)
    pending = only_attempt()
    make_unviable(cart, product)
    response = pay(user)
    assert response.status_code == status_code and response.json().get("code") == code
    pending.refresh_from_db()
    assert (pending.status, pending.may_fulfill, pending.cancel_requested_reason) == (
        Status.CANCELLED, False, "cart_not_viable",
    )
    assert api.intents[pending.stripe_payment_intent_id]["status"] == "canceled"  # su secreto ya no sirve para pagar
    assert PaymentAttempt.objects.count() == 1 and len(api.created_calls()) == 1


def test_pending_attempt_already_paid_when_the_cart_is_emptied_keeps_the_payment(api, user, cart):
    pay(user)
    api.succeed(api.last_intent["id"])  # el webhook todavía no llegó
    CartItem.objects.filter(cart=cart).delete()
    response = pay(user)
    assert response.status_code == 409 and response.json()["code"] == "PAYMENT_ALREADY_COMPLETED"
    order = Order.objects.get()  # el pedido sale de la instantánea pagada, no del carrito vacío
    assert only_attempt().status == Status.COMPLETED and only_attempt().order_id == order.pk


def test_pending_attempt_with_an_unviable_cart_and_unconfirmed_cancellation_stays_blocked(api, user, cart):
    pay(user)
    CartItem.objects.filter(cart=cart).delete()
    api.cancel_script.append(stripe.APIConnectionError("down"))
    api.retrieve_error = stripe.APIConnectionError("down")
    response = pay(user)
    assert response.status_code == 409 and response.json()["code"] == "PAYMENT_BLOCKED"
    attempt = only_attempt()
    assert attempt.status == Status.CANCELLING and attempt.may_fulfill
    assert PaymentIncident.objects.get().kind == PaymentIncident.Kind.CANCEL_UNCONFIRMED


def test_same_cart_when_previous_intent_was_already_paid_processes_it(api, user, cart):
    pay(user)
    api.succeed(api.last_intent["id"])
    response = pay(user)
    assert response.status_code == 409 and response.json()["code"] == "PAYMENT_ALREADY_COMPLETED"
    assert Order.objects.count() == 1


def test_reuse_when_stripe_already_canceled_the_intent_creates_a_new_attempt(api, user, cart):
    pay(user)
    api.last_intent["status"] = "canceled"
    assert pay(user).status_code == 200
    assert PaymentAttempt.objects.filter(status=Status.CANCELLED).count() == 1
    assert len(api.created_calls()) == 2


def test_processing_intent_blocks_a_new_payment(api, user, cart):
    pay(user)
    api.last_intent["status"] = "processing"
    assert pay(user).status_code == 409


def test_unique_constraint_allows_one_fulfillable_attempt_per_user(user, cart):
    base = dict(user=user, amount_cents=100, total=Decimal("1.00"), items_signature="x")
    PaymentAttempt.objects.create(status=Status.PENDING, may_fulfill=True, **base)
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentAttempt.objects.create(status=Status.CREATING, may_fulfill=True, **base)
    PaymentAttempt.objects.create(status=Status.ABANDONED, may_fulfill=False, **base)
    PaymentAttempt.objects.create(status=Status.CANCELLING_SUPERSEDED, may_fulfill=False, **base)


@pytest.mark.parametrize(
    "status, may_fulfill",
    [(Status.ABANDONED, True), (Status.CANCELLING_SUPERSEDED, True), (Status.PENDING, False), (Status.CANCELLING, False)],
)
def test_may_fulfill_must_match_the_status(user, status, may_fulfill):
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentAttempt.objects.create(
            user=user, amount_cents=100, total=Decimal("1.00"), items_signature="x",
            status=status, may_fulfill=may_fulfill,
        )


# ---------------------------------------------------------------------------
# Errores de Stripe en `create` y contadores
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error, http_status, final_status, rejected, indeterminate",
    [
        (stripe.InvalidRequestError("bad", "amount"), 502, Status.FAILED, 1, 0),
        (stripe.AuthenticationError("key"), 503, Status.FAILED, 1, 0),
        (stripe.PermissionError("perm"), 503, Status.FAILED, 1, 0),
        (stripe.RateLimitError("429"), 503, Status.CREATING, 0, 1),
        (stripe.APIConnectionError("timeout"), 503, Status.CREATING, 0, 1),
        (stripe.APIError("500"), 503, Status.CREATING, 0, 1),
        (stripe.IdempotencyError("params"), 409, Status.CREATING, 0, 1),
        (RuntimeError("boom"), 500, Status.CREATING, 0, 1),
    ],
)
def test_stripe_error_table(api, user, cart, error, http_status, final_status, rejected, indeterminate):
    api.create_script.append(error)
    response = pay(user)
    assert response.status_code == http_status
    attempt = only_attempt()
    assert attempt.status == final_status
    assert attempt.stripe_calls_started == 1
    assert attempt.stripe_calls_rejected_pre_execution == rejected
    assert attempt.stripe_calls_indeterminate == indeterminate
    assert attempt.stripe_calls_succeeded == 0
    assert attempt.stripe_payment_intent_id is None


def test_error_response_never_leaks_stripe_text(api, user, cart):
    api.create_script.append(stripe.InvalidRequestError("secret internal detail sk_live_xxx", "amount"))
    body = json.dumps(pay(user).json())
    assert "secret internal detail" not in body and "sk_live" not in body


def test_failed_only_with_certainty_that_no_payment_intent_exists(api, user, cart):
    api.create_script.append(stripe.APIConnectionError("timeout"))
    pay(user)  # indeterminada
    api.create_script.append(stripe.InvalidRequestError("bad", "amount"))
    pay(user)  # rechazada sin ejecutarse, pero hubo una llamada indeterminada antes
    attempt = only_attempt()
    assert attempt.status == Status.CREATING
    assert (attempt.stripe_calls_started, attempt.stripe_calls_rejected_pre_execution) == (2, 1)
    assert not attempt.stripe_outcome_certain_absent


def test_unrecorded_call_counts_as_indeterminate_and_blocks_failed(api, user, cart, monkeypatch):
    crash_at(monkeypatch, "after_call_started")
    with pytest.raises(ProcessDeath):
        pay(user)
    attempt = only_attempt()
    assert attempt.stripe_calls_started == 1 and attempt.unrecorded_stripe_calls == 1
    assert attempt.status == Status.CREATING and api.calls == []
    ticket = ExternalPaymentCall.objects.get()
    assert ticket.outcome == ExternalPaymentCall.Outcome.IN_FLIGHT and ticket.attempt_id == attempt.pk


def test_started_counter_is_committed_before_each_http_call(api, user, cart, monkeypatch):
    seen = {}
    original = api.create

    def spying_create(**kwargs):
        attempt = PaymentAttempt.objects.get()
        seen["started"] = attempt.stripe_calls_started
        seen["first"] = attempt.stripe_first_call_at
        seen["last"] = attempt.stripe_last_call_at
        seen["ticket_in_flight"] = ExternalPaymentCall.objects.filter(
            attempt=attempt, outcome=ExternalPaymentCall.Outcome.IN_FLIGHT
        ).count()
        return original(**kwargs)

    monkeypatch.setattr(stripe.PaymentIntent, "create", spying_create)
    pay(user)
    assert seen["started"] == 1 and seen["first"] is not None and seen["last"] is not None
    assert seen["ticket_in_flight"] == 1
    attempt = only_attempt()
    assert (attempt.stripe_calls_succeeded, attempt.stripe_calls_started) == (1, 1)


# ---------------------------------------------------------------------------
# Recuperación tras una respuesta indeterminada o una caída
# ---------------------------------------------------------------------------


def test_lost_response_is_recovered_with_the_same_key_and_a_single_payment_intent(api, user, cart):
    api.create_script.append("lose_response")  # Stripe crea el PaymentIntent y se pierde la respuesta
    assert pay(user).status_code == 503
    attempt = only_attempt()
    assert attempt.status == Status.CREATING and len(api.intents) == 1
    response = pay(user)  # reintento: misma clave y mismos parámetros
    assert response.status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PENDING and attempt.stripe_payment_intent_id == api.last_intent["id"]
    assert len(api.intents) == 1 and PaymentAttempt.objects.count() == 1
    keys = {key for _, key in api.created_calls()}
    assert keys == {attempt.idempotency_key}
    assert (attempt.stripe_calls_started, attempt.stripe_calls_indeterminate, attempt.stripe_calls_succeeded) == (2, 1, 1)


def test_process_death_after_stripe_create_is_recovered_on_retry(api, user, cart, monkeypatch):
    crash_at(monkeypatch, "after_stripe_create")
    with pytest.raises(ProcessDeath):
        pay(user)
    monkeypatch.undo()
    api.install(monkeypatch)
    age_open_tickets()
    assert pay(user).status_code == 200
    assert len(api.intents) == 1 and only_attempt().status == Status.PENDING


def test_process_death_before_the_http_call_retries_with_the_same_key(api, user, cart, monkeypatch):
    crash_at(monkeypatch, "after_call_started")
    with pytest.raises(ProcessDeath):
        pay(user)
    monkeypatch.undo()
    api.install(monkeypatch)
    age_open_tickets()
    assert pay(user).status_code == 200
    assert len(api.created_calls()) == 1 and only_attempt().stripe_calls_started == 2


def test_a_live_call_in_flight_is_waited_for_instead_of_repeating_create(api, user, cart, monkeypatch):
    crash_at(monkeypatch, "after_call_started")
    with pytest.raises(ProcessDeath):
        pay(user)
    monkeypatch.undo()
    api.install(monkeypatch)
    monkeypatch.setattr(payment_attempts, "IN_FLIGHT_WAIT_SECONDS", 0.3)
    monkeypatch.setattr(payment_attempts, "IN_FLIGHT_POLL_SECONDS", 0.05)
    response = pay(user)  # el ticket es reciente: parece una llamada de otra petición
    assert response.status_code == 409 and response.json()["code"] == "PAYMENT_BUSY"
    assert api.calls == [] and only_attempt().stripe_calls_started == 1


def test_process_death_after_saving_the_id_reuses_the_attempt(api, user, cart, monkeypatch):
    crash_at(monkeypatch, "after_payment_intent_saved")
    with pytest.raises(ProcessDeath):
        pay(user)
    attempt = only_attempt()
    assert attempt.status == Status.PENDING and attempt.stripe_payment_intent_id
    monkeypatch.undo()
    api.install(monkeypatch)
    assert pay(user).status_code == 200
    assert len(api.created_calls()) == 1 and ("retrieve", attempt.stripe_payment_intent_id) in api.calls


def die_before_the_first_call(monkeypatch, api, user):
    """El proceso muere tras persistir el intento y antes de llamar a Stripe: queda CREATING con started=0."""
    crash_at(monkeypatch, "after_attempt_persisted")
    with pytest.raises(ProcessDeath):
        pay(user)
    attempt = only_attempt()
    assert attempt.status == Status.CREATING and attempt.stripe_calls_started == 0 and api.calls == []
    monkeypatch.undo()
    api.install(monkeypatch)
    return attempt


def assert_discarded_before_call(attempt, api):
    attempt.refresh_from_db()
    assert (attempt.status, attempt.may_fulfill, attempt.failure_reason) == (
        Status.FAILED, False, "superseded_before_call",
    )
    assert ("create", attempt.idempotency_key) not in api.calls  # su clave nunca llegó a Stripe


def test_uncalled_attempt_with_the_same_content_is_resumed_whatever_its_age(api, user, cart, monkeypatch):
    stale = die_before_the_first_call(monkeypatch, api, user)
    PaymentAttempt.objects.filter(pk=stale.pk).update(created_at=timezone.now() - timedelta(days=30))
    response = pay(user)
    assert response.status_code == 200
    attempt = only_attempt()
    assert attempt.pk == stale.pk and attempt.status == Status.PENDING and attempt.amount_cents == 16000
    assert api.created_calls() == [("create", stale.idempotency_key)]
    assert response.json()["clientSecret"] == api.intents[attempt.stripe_payment_intent_id]["client_secret"]


def test_uncalled_attempt_with_a_changed_quantity_is_discarded_and_recreated(api, user, cart, monkeypatch):
    stale = die_before_the_first_call(monkeypatch, api, user)
    CartItem.objects.filter(cart=cart).update(quantity=5)
    assert pay(user).status_code == 200
    assert_discarded_before_call(stale, api)
    fresh = PaymentAttempt.objects.exclude(pk=stale.pk).get()
    assert fresh.status == Status.PENDING and fresh.amount_cents == 40000 and api.last_intent["amount"] == 40000
    assert api.created_calls() == [("create", fresh.idempotency_key)]


def test_uncalled_attempt_after_a_price_rise_never_charges_the_old_price(api, user, cart, product, monkeypatch):
    stale = die_before_the_first_call(monkeypatch, api, user)
    product.precio_oferta = Decimal("200.00")  # 80 → 200, el escenario de la auditoría
    product.save()
    assert pay(user).status_code == 200
    assert_discarded_before_call(stale, api)
    fresh = PaymentAttempt.objects.exclude(pk=stale.pk).get()
    assert fresh.amount_cents == 40000 and api.last_intent["amount"] == 40000
    assert [c[0] for c in api.calls] == ["create"]


@pytest.mark.parametrize(
    "make_unviable, status_code, code",
    [
        (lambda cart, product: CartItem.objects.filter(cart=cart).delete(), 400, None),  # la vista no añade `code` a estos dos errores
        (lambda cart, product: product.__class__.objects.filter(pk=product.pk).update(stock=1), 409, None),
        (lambda cart, product: product.__class__.objects.filter(pk=product.pk).update(is_active=False), 409, "PRODUCT_NOT_AVAILABLE"),
    ],
    ids=["empty_cart", "insufficient_stock", "inactive_product"],
)
def test_uncalled_attempt_with_an_unviable_cart_is_discarded_and_the_error_returned(
    api, user, cart, product, monkeypatch, make_unviable, status_code, code
):
    stale = die_before_the_first_call(monkeypatch, api, user)
    make_unviable(cart, product)
    response = pay(user)
    assert response.status_code == status_code and response.json().get("code") == code
    assert_discarded_before_call(stale, api)
    assert PaymentAttempt.objects.count() == 1 and api.calls == []


def test_called_attempt_is_resumed_with_its_key_but_its_old_price_is_never_delivered(api, user, cart, product, monkeypatch):
    crash_at(monkeypatch, "after_call_started")  # started=1: Stripe pudo recibir la llamada
    with pytest.raises(ProcessDeath):
        pay(user)
    old = only_attempt()
    assert old.stripe_calls_started == 1 and api.calls == []
    monkeypatch.undo()
    api.install(monkeypatch)
    age_open_tickets()
    product.precio_oferta = Decimal("200.00")
    product.save()

    response = pay(user)

    assert response.status_code == 200
    old.refresh_from_db()
    new = PaymentAttempt.objects.exclude(pk=old.pk).get()
    # La clave del intento antiguo se reutiliza una sola vez (nunca otro PaymentIntent para ella); su
    # PaymentIntent, con el precio antiguo, se cancela en Stripe y el secreto entregado es el del nuevo.
    assert api.created_calls() == [("create", old.idempotency_key), ("create", new.idempotency_key)]
    assert old.status == Status.CANCELLED and api.intents[old.stripe_payment_intent_id]["status"] == "canceled"
    assert new.status == Status.PENDING and new.amount_cents == 40000
    assert response.json()["clientSecret"] == api.intents[new.stripe_payment_intent_id]["client_secret"]


def test_called_attempt_with_the_same_content_is_reused_after_a_retrieve(api, user, cart, monkeypatch):
    crash_at(monkeypatch, "after_call_started")
    with pytest.raises(ProcessDeath):
        pay(user)
    monkeypatch.undo()
    api.install(monkeypatch)
    age_open_tickets()
    response = pay(user)
    attempt = only_attempt()
    assert response.status_code == 200 and attempt.status == Status.PENDING
    assert response.json()["clientSecret"] == api.intents[attempt.stripe_payment_intent_id]["client_secret"]
    # Retomado sin comparar con el carrito: se vuelve a decidir (retrieve) antes de entregar el secreto.
    assert [c[0] for c in api.calls] == ["create", "retrieve"]


def test_idempotency_window_exceeded_goes_to_reconciling_without_calling_create(api, user, cart):
    api.create_script.append(stripe.APIConnectionError("down"))
    pay(user)
    attempt = only_attempt()
    PaymentAttempt.objects.filter(pk=attempt.pk).update(stripe_first_call_at=timezone.now() - timedelta(hours=23, minutes=1))
    api.calls.clear()
    response = pay(user)
    assert response.status_code == 409
    attempt.refresh_from_db()
    assert attempt.status == Status.RECONCILING and attempt.reconciling_since is not None
    assert api.created_calls() == []  # nunca una llamada `create` pasada la ventana
    assert any(call[0] == "list" for call in api.calls)  # la recuperación es por consulta
    assert attempt.stripe_calls_started == 1


def test_stored_500_goes_to_reconciling_on_the_second_observation(api, user, cart):
    api.create_script.append("error_500")
    assert pay(user).status_code == 503  # primera observación: sigue en CREATING
    attempt = only_attempt()
    assert attempt.status == Status.CREATING and attempt.stripe_calls_started == 1
    assert pay(user).status_code == 503  # Stripe devuelve el mismo 500 guardado: segunda observación
    attempt = only_attempt()
    assert attempt.status == Status.RECONCILING and attempt.stripe_calls_started == 2
    assert attempt.stripe_calls_indeterminate == 2 and attempt.stripe_payment_intent_id is None
    api.calls.clear()
    blocked = pay(user)  # la tercera petición reconcilia (sin pruebas positivas) y se bloquea
    assert blocked.status_code == 409 and blocked.json()["code"] == "PAYMENT_BLOCKED"
    assert [call[0] for call in api.calls] == ["list"] and only_attempt().status == Status.RECONCILING


def test_closing_the_ticket_failure_leaves_it_in_flight_but_keeps_the_stripe_id(api, user, cart, monkeypatch):
    def failing_close(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr("pedidos.external_calls._close", failing_close)
    pay(user)
    attempt = only_attempt()
    assert attempt.status == Status.PENDING  # el id ya se guardó en el intento
    assert ExternalPaymentCall.objects.get().outcome == ExternalPaymentCall.Outcome.IN_FLIGHT


# ---------------------------------------------------------------------------
# Reconciliación (solo pruebas positivas)
# ---------------------------------------------------------------------------


@pytest.fixture
def reconciling(api, user, cart):
    """Un intento en RECONCILING cuyo PaymentIntent existe en Stripe (se perdió la respuesta)."""
    api.create_script.append("lose_response")
    pay(user)
    attempt = only_attempt()
    PaymentAttempt.objects.filter(pk=attempt.pk).update(
        status=Status.RECONCILING, reconciling_since=timezone.now() - timedelta(hours=1)
    )
    attempt.refresh_from_db()
    return attempt


def test_reconcile_adopts_a_single_matching_candidate(api, reconciling):
    from pedidos import payment_recovery

    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.PENDING
    reconciling.refresh_from_db()
    assert reconciling.stripe_payment_intent_id == api.last_intent["id"] and reconciling.reconciling_since is None


def test_reconcile_with_no_result_stays_reconciling_without_incident(api, user, cart):
    from pedidos import payment_recovery

    api.create_script.append(stripe.APIConnectionError("down"))
    pay(user)
    attempt = only_attempt()
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.RECONCILING)
    assert payment_recovery.reconcile_attempt(attempt.pk) == Status.RECONCILING
    assert not PaymentIncident.objects.exists()


def test_reconcile_amount_mismatch_opens_incident_and_stays(api, reconciling):
    from pedidos import payment_recovery

    api.last_intent["amount"] = 1
    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.RECONCILING
    incident = PaymentIncident.objects.get()
    assert incident.kind == PaymentIncident.Kind.RECONCILE_AMOUNT_MISMATCH and incident.status == "OPEN"
    payment_recovery.reconcile_attempt(reconciling.pk)
    assert PaymentIncident.objects.count() == 1  # no se duplica


def test_reconcile_multiple_candidates_opens_incident_without_choosing(api, reconciling):
    from pedidos import payment_recovery

    api.orphan_intent(16000, {"payment_attempt": str(reconciling.public_id), "user_id": str(reconciling.user_id)})
    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.RECONCILING
    incident = PaymentIncident.objects.get()
    assert incident.kind == PaymentIncident.Kind.RECONCILE_MULTIPLE_CANDIDATES
    assert len(incident.details["candidates"]) == 2
    reconciling.refresh_from_db()
    assert reconciling.stripe_payment_intent_id is None
    assert not any(call[0] == "cancel" for call in api.calls)


def test_reconcile_incomplete_search_after_two_pages(api, reconciling):
    from pedidos import payment_recovery

    api.list_page_size = 1
    for _ in range(12):
        api.orphan_intent(5, {"other": "x"})
    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.RECONCILING
    assert PaymentIncident.objects.get().kind == PaymentIncident.Kind.RECONCILE_INCOMPLETE_SEARCH
    assert len([c for c in api.calls if c[0] == "list"]) == 2


def test_reconcile_finds_a_candidate_on_the_second_page(api, reconciling):
    from pedidos import payment_recovery

    api.list_page_size = 1
    api.orphan_intent(5, {"other": "x"})  # más reciente: ocupa la primera página
    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.PENDING
    assert len([c for c in api.calls if c[0] == "list"]) == 2


def test_worst_case_reconciliation_fits_in_the_gunicorn_timeout():
    from pedidos import payment_recovery, stripe_gateway

    # Gunicorn mata el worker a los 30 s; las llamadas `list` son secuenciales y cada una espera como mucho el timeout.
    assert payment_recovery.RECONCILE_MAX_PAGES * stripe_gateway.STRIPE_TIMEOUT_SECONDS <= 20


def test_reconcile_list_failure_changes_nothing(api, reconciling):
    from pedidos import payment_recovery

    api.list_error = stripe.APIConnectionError("down")
    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.RECONCILING
    assert not PaymentIncident.objects.exists()


@pytest.mark.parametrize(
    "remote_status, expected",
    [("canceled", Status.CANCELLED), ("requires_action", Status.PENDING), ("processing", Status.PENDING)],
)
def test_reconcile_applies_the_remote_status_table(api, reconciling, remote_status, expected):
    from pedidos import payment_recovery

    api.last_intent["status"] = remote_status
    assert payment_recovery.reconcile_attempt(reconciling.pk) == expected


def test_reconcile_found_paid_candidate_creates_the_order(api, reconciling, product):
    from pedidos import payment_recovery

    api.succeed(api.last_intent["id"])
    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.COMPLETED
    assert Order.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 48


def test_reconcile_unexpected_remote_status_opens_incident(api, reconciling):
    from pedidos import payment_recovery

    api.last_intent["status"] = "requires_capture"
    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.RECONCILING
    assert PaymentIncident.objects.get().kind == PaymentIncident.Kind.UNEXPECTED_PI_STATUS


def test_crash_during_reconciliation_leaves_a_consistent_state_and_can_be_repeated(api, reconciling, monkeypatch):
    from pedidos import payment_recovery

    crash_at(monkeypatch, "reconcile_after_list")
    with pytest.raises(ProcessDeath):
        payment_recovery.reconcile_attempt(reconciling.pk)
    reconciling.refresh_from_db()
    assert reconciling.status == Status.RECONCILING and reconciling.stripe_payment_intent_id is None
    monkeypatch.undo()
    api.install(monkeypatch)
    assert payment_recovery.reconcile_attempt(reconciling.pk) == Status.PENDING


def test_reconciling_attempt_is_adopted_by_the_next_payment_request(api, reconciling):
    response = pay(reconciling.user)
    assert response.status_code == 200  # la reconciliación del propio intento lo adopta y devuelve su secreto
    assert only_attempt().status == Status.PENDING
    assert len(api.created_calls()) == 1


def test_reconciling_attempt_without_evidence_blocks_new_payments(api, user, cart):
    api.create_script.append(stripe.APIConnectionError("down"))  # Stripe nunca creó nada
    pay(user)
    PaymentAttempt.objects.update(status=Status.RECONCILING, reconciling_since=timezone.now())
    api.calls.clear()
    response = pay(user)
    assert response.status_code == 409 and response.json()["code"] == "PAYMENT_BLOCKED"
    assert only_attempt().status == Status.RECONCILING
    assert api.created_calls() == [] and [call[0] for call in api.calls] == ["list"]
