"""Concurrencia real del núcleo de pagos en PostgreSQL.

Solo se ejecuta con la excepción estricta de conftest.py:
    VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 VETSHOP_CONCURRENCY_DB_URL=... \
    pytest --ds=backend.settings.pg_concurrency -m postgres

Cada hilo usa su propia conexión. Solo se sustituye la API de Stripe.
"""

import threading
import time
from datetime import timedelta
from decimal import Decimal

import psycopg2
import pytest
import stripe
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from carrito.models import Cart, CartItem
from carrito.exceptions import CartItemNotFoundError
from carrito.services import CartService
from operaciones.freeze import advisory_lock_holders
from pedidos import crash_points, payment_attempts, payment_locks, payment_recovery
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import ExternalPaymentCall, Order, OrderItem, PaymentAttempt, PaymentIncident
from pedidos.services import OrderService
from pedidos.test_support import FakeStripeAPI, api_client, fill_cart, make_product, make_user

pytestmark = [pytest.mark.postgres, pytest.mark.django_db(transaction=True)]

Status = PaymentAttempt.Status
Kind = PaymentIncident.Kind
URL = "/api/pedidos/create-payment-intent/"


class ProcessDeath(BaseException):
    pass


@pytest.fixture
def api(monkeypatch):
    return FakeStripeAPI().install(monkeypatch)


def pay(user):
    return api_client(user).post(URL, {}, format="json")


def parallel(*calls, stagger=0.0):
    """Ejecuta las llamadas a la vez (con una Barrier) y devuelve sus resultados o excepciones, en orden."""
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)

    def run(index, call):
        try:
            barrier.wait(10)
            if stagger and index:
                time.sleep(stagger * index)
            results[index] = call()
        except BaseException as exc:  # noqa: BLE001 - se inspecciona en el test
            results[index] = exc
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert not any(thread.is_alive() for thread in threads), "hilo bloqueado: posible interbloqueo"
    return results


def no_errors(results):
    errors = [r for r in results if isinstance(r, BaseException)]
    assert not errors, errors


def codes(results):
    return [getattr(r, "status_code", None) for r in results]


def granted_holders():
    return [h for h in (advisory_lock_holders() or []) if h["granted"]]


def paid_attempt(api, user, product, quantity=1):
    """Un intento PENDING con su PaymentIntent ya cobrado en Stripe (el webhook aún no llegó)."""
    fill_cart(user, (product, quantity))
    assert pay(user).status_code == 200
    attempt = PaymentAttempt.objects.filter(user=user).latest("id")
    return attempt, api.succeed(attempt.stripe_payment_intent_id)


def abandoned_with_charge(api, user):
    """Intento A abandonado cuyo PaymentIntent existe en Stripe (respuesta perdida) y que se cobra."""
    api.create_script.append("lose_response")
    assert pay(user).status_code == 503
    attempt = PaymentAttempt.objects.get(user=user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(
        status=Status.ABANDONED, may_fulfill=False, failure_reason="admin_declared_abandoned",
        resolution_status="RESOLVED", resolution_kind="ADMIN_OVERRIDE",
    )
    return attempt, api.last_intent


# ---------------------------------------------------------------------------
# Dos solicitudes de pago del mismo usuario (C1)
# ---------------------------------------------------------------------------


def test_two_simultaneous_payments_for_the_same_cart_make_one_attempt_and_one_create(api):
    user = make_user("c1")
    fill_cart(user, (make_product("P", price="10.00", stock=10), 2))
    api.create_delay = 0.6  # la segunda petición llega con la llamada de la primera en curso
    results = parallel(lambda: pay(user), lambda: pay(user))
    no_errors(results)
    assert codes(results) == [200, 200]
    assert results[0].json()["clientSecret"] == results[1].json()["clientSecret"]
    assert len(api.created_calls()) == 1 and len(api.intents) == 1
    attempt = PaymentAttempt.objects.get()
    assert attempt.status == Status.PENDING and attempt.stripe_calls_started == 1
    assert not granted_holders()


def test_many_simultaneous_payments_never_create_two_active_attempts(api):
    user = make_user("c1b")
    fill_cart(user, (make_product("P", price="10.00", stock=10), 1))
    results = parallel(*[lambda: pay(user) for _ in range(6)])
    no_errors(results)
    assert set(codes(results)) <= {200, 409}
    assert PaymentAttempt.objects.filter(user=user, status__in=PaymentAttempt.ACTIVE_STATUSES).count() == 1
    assert len(api.intents) == 1


def test_cart_change_racing_with_a_payment_never_leaves_two_active_attempts(api):
    user = make_user("c2")
    product = make_product("P", price="10.00", stock=50)
    cart = fill_cart(user, (product, 1))
    item = CartItem.objects.get(cart=cart)
    results = parallel(lambda: pay(user), lambda: CartService.update_cart_item(cart.pk, item.pk, 4))
    no_errors(results)
    assert PaymentAttempt.objects.filter(user=user, status__in=PaymentAttempt.ACTIVE_STATUSES).count() <= 1
    assert pay(user).status_code == 200  # la decisión posterior refleja el carrito final
    attempt = PaymentAttempt.objects.get(user=user, status=Status.PENDING)
    assert attempt.amount_cents == 4000 and attempt.items.get().quantity == 4


def test_cart_writes_wait_for_the_snapshot_and_are_not_included_in_it(api, monkeypatch):
    user = make_user("c3")
    product, other = make_product("P", price="10.00", stock=10), make_product("Otro", price="5.00", stock=10)
    cart = fill_cart(user, (product, 1))
    in_snapshot, release = threading.Event(), threading.Event()
    original = payment_attempts.build_snapshot

    def slow_snapshot(cart_obj):
        snapshot = original(cart_obj)
        in_snapshot.set()
        assert release.wait(15)
        return snapshot

    monkeypatch.setattr(payment_attempts, "build_snapshot", slow_snapshot)
    results = {}

    def pay_in_thread():
        try:
            results["pay"] = pay(user)
        finally:
            connection.close()

    payer = threading.Thread(target=pay_in_thread)
    payer.start()
    assert in_snapshot.wait(10)

    def add_other():
        try:
            results["add"] = CartService.add_product_to_cart(cart.pk, other.pk, 1)
        finally:
            connection.close()

    writer = threading.Thread(target=add_other)
    writer.start()
    time.sleep(0.8)
    assert "add" not in results  # la escritura espera al bloqueo del carrito
    release.set()
    payer.join(20)
    writer.join(20)
    attempt = PaymentAttempt.objects.get()
    assert [i.product_name for i in attempt.items.all()] == ["P"]
    assert CartItem.objects.filter(cart=cart, product=other).exists()


@pytest.mark.parametrize("writer", ["update_quantity", "remove_item", "clear_cart"])
def test_cart_row_writes_wait_for_the_payment_lock_on_the_cart(api, monkeypatch, writer):
    """Las escrituras sobre líneas existentes no tropiezan con la clave foránea: solo las serializa el bloqueo del Cart."""
    user = make_user(f"c3_{writer}")
    cart = fill_cart(user, (make_product("P", price="10.00", stock=10), 1))
    CartItem.objects.filter(cart=cart).update(price=Decimal("10.00"))  # sin precio obsoleto: la instantánea no toca la línea
    item = CartItem.objects.get(cart=cart)
    in_snapshot, release = threading.Event(), threading.Event()
    original = payment_attempts.build_snapshot

    def slow_snapshot(cart_obj):
        snapshot = original(cart_obj)
        in_snapshot.set()
        assert release.wait(15)
        return snapshot

    monkeypatch.setattr(payment_attempts, "build_snapshot", slow_snapshot)
    done = {}

    def pay_in_thread():
        try:
            done["pay"] = pay(user)
        finally:
            connection.close()

    def write():
        try:
            if writer == "update_quantity":
                CartService.update_cart_item(cart.pk, item.pk, 7)
            elif writer == "remove_item":
                CartService.remove_item_from_cart(cart.pk, item.pk)
            else:
                CartService.clear_cart(cart.pk)
            done["write"] = True
        finally:
            connection.close()

    payer = threading.Thread(target=pay_in_thread)
    payer.start()
    assert in_snapshot.wait(10)
    writer_thread = threading.Thread(target=write)
    writer_thread.start()
    time.sleep(0.8)
    assert "write" not in done  # espera al bloqueo del carrito que mantiene la instantánea
    release.set()
    payer.join(20)
    writer_thread.join(20)
    attempt = PaymentAttempt.objects.get()
    assert attempt.items.get().quantity == 1 and attempt.amount_cents == 1000  # la instantánea no vio la escritura
    assert done["write"] is True


def test_simultaneous_first_payments_do_not_fail_and_never_duplicate_the_cart(api):
    user = make_user("g4")
    assert not Cart.objects.filter(user=user).exists()
    results = parallel(*[lambda: pay(user) for _ in range(4)])
    no_errors(results)
    assert set(codes(results)) == {400}  # carrito vacío, nunca un 500
    assert Cart.objects.filter(user=user).count() <= 1  # la transacción rechazada deshace también el carrito creado


def test_simultaneous_cart_creation_under_lock_yields_a_single_row():
    user = make_user("g4b")

    def lock_in_transaction():
        with transaction.atomic():
            return payment_locks.lock_user_cart(user.pk).pk

    results = parallel(*[lock_in_transaction for _ in range(6)])
    no_errors(results)
    assert len(set(results)) == 1 and Cart.objects.filter(user=user).count() == 1


def test_open_paid_unfulfilled_blocks_five_simultaneous_payments_without_stripe_calls(api):
    user = make_user("g1")
    product = make_product("P", price="10.00", stock=10)
    attempt, paid = paid_attempt(api, user, product)
    paid["amount_received"] = 1
    process_payment_succeeded(paid)
    assert PaymentAttempt.objects.get().status == Status.PAID_UNFULFILLED
    api.calls.clear()
    results = parallel(*[lambda: pay(user) for _ in range(5)])
    no_errors(results)
    assert codes(results) == [409] * 5
    assert api.created_calls() == []


def test_create_call_runs_under_the_shared_advisory_lock(api, monkeypatch):
    user = make_user("gate")
    fill_cart(user, (make_product("P", price="10.00", stock=10), 1))
    seen = []
    original = api.create

    def spy(**kwargs):
        seen.append([h["mode"] for h in granted_holders()])
        return original(**kwargs)

    monkeypatch.setattr(stripe.PaymentIntent, "create", spy)
    assert pay(user).status_code == 200
    assert seen == [["ShareLock"]] and not granted_holders()


# ---------------------------------------------------------------------------
# Webhooks (C5, M1, M2)
# ---------------------------------------------------------------------------


def test_two_webhooks_for_the_same_payment_intent_create_one_order(api):
    user = make_user("c5")
    product = make_product("P", price="10.00", stock=10)
    _, paid = paid_attempt(api, user, product, quantity=2)
    results = parallel(lambda: process_payment_succeeded(paid), lambda: process_payment_succeeded(paid))
    no_errors(results)
    assert Order.objects.count() == 1 and OrderItem.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 8
    assert PaymentAttempt.objects.get().status == Status.COMPLETED


@pytest.mark.parametrize("first", ["abandoned", "active"])
def test_late_payment_of_an_abandoned_attempt_and_the_active_payment_arrive_together(api, first):
    user = make_user("m1")
    product = make_product("P", price="10.00", stock=10)
    fill_cart(user, (product, 2))
    attempt_a, intent_a = abandoned_with_charge(api, user)
    assert pay(user).status_code == 200
    attempt_b = PaymentAttempt.objects.get(user=user, status=Status.PENDING)
    paid_a, paid_b = api.succeed(intent_a["id"]), api.succeed(attempt_b.stripe_payment_intent_id)
    calls = [lambda: process_payment_succeeded(paid_a), lambda: process_payment_succeeded(paid_b)]
    if first == "active":
        calls.reverse()
    results = parallel(*calls, stagger=0.05)
    no_errors(results)
    attempt_a.refresh_from_db()
    attempt_b.refresh_from_db()
    assert Order.objects.count() == 1 and attempt_b.status == Status.COMPLETED
    assert attempt_a.status == Status.PAID_UNFULFILLED
    assert attempt_a.failure_reason in ("paid_after_abandon", "paid_after_superseded")
    product.refresh_from_db()
    assert product.stock == 8  # descontado una sola vez
    assert PaymentIncident.objects.filter(kind=Kind.MULTIPLE_ATTEMPTS_PAID, status="OPEN").count() == 1


def test_cancellation_and_payment_of_the_same_intent_race_to_a_single_coherent_outcome(api):
    user = make_user("m2")
    product = make_product("P", price="10.00", stock=10)
    attempt, paid = paid_attempt(api, user, product)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.CANCELLING)
    results = parallel(
        lambda: payment_recovery.advance_cancellation(attempt.pk), lambda: process_payment_succeeded(paid)
    )
    no_errors(results)
    attempt.refresh_from_db()
    assert attempt.status == Status.COMPLETED  # el cobro gana: nunca CANCELLED con un cobro registrado
    assert Order.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 9


def test_two_users_competing_for_the_last_unit(api):
    scarce = make_product("Escaso", price="10.00", stock=1)
    first_user, second_user = make_user("u1"), make_user("u2")
    _, paid_1 = paid_attempt(api, first_user, scarce)
    _, paid_2 = paid_attempt(api, second_user, scarce)
    results = parallel(lambda: process_payment_succeeded(paid_1), lambda: process_payment_succeeded(paid_2))
    no_errors(results)
    scarce.refresh_from_db()
    assert scarce.stock == 0 and Order.objects.count() == 1
    assert sorted(PaymentAttempt.objects.values_list("status", flat=True)) == [Status.COMPLETED, Status.PAID_UNFULFILLED]
    assert PaymentAttempt.objects.get(status=Status.PAID_UNFULFILLED).failure_reason == "insufficient_stock"


def test_webhook_racing_with_a_cart_modification_is_serialized(api):
    user = make_user("cartrace")
    product = make_product("P", price="10.00", stock=50)
    attempt, paid = paid_attempt(api, user, product, quantity=2)
    item = CartItem.objects.get(cart__user=user)
    results = parallel(
        lambda: process_payment_succeeded(paid), lambda: CartService.update_cart_item(item.cart_id, item.pk, 5)
    )
    assert not isinstance(results[0], BaseException), results[0]
    assert Order.objects.get().items.get().quantity == 2  # el pedido siempre lleva lo pagado
    remaining = list(CartItem.objects.filter(cart__user=user).values_list("quantity", flat=True))
    if isinstance(results[1], CartItemNotFoundError):
        assert remaining == []  # el webhook vació la línea antes de la modificación
    else:
        assert not isinstance(results[1], BaseException), results[1]
        assert remaining == [3]  # la modificación fue primero: 5 - 2 pagados


def test_webhook_racing_with_a_new_payment_request_has_a_coherent_final_state(api):
    user = make_user("c4")
    product = make_product("P", price="10.00", stock=10)
    attempt, paid = paid_attempt(api, user, product, quantity=2)
    results = parallel(lambda: process_payment_succeeded(paid), lambda: pay(user))
    assert not isinstance(results[0], BaseException), results[0]
    assert not isinstance(results[1], BaseException), results[1]
    assert results[1].status_code in (400, 409)  # ya pagado o carrito vacío: nunca un segundo pago
    assert Order.objects.count() == 1 and len(api.created_calls()) == 1
    product.refresh_from_db()
    assert product.stock == 8


# ---------------------------------------------------------------------------
# Orden de bloqueos (M10, M11)
# ---------------------------------------------------------------------------


def two_product_buyers(api, first_product, second_product):
    """Dos usuarios con las mismas dos líneas, añadidas en orden opuesto, ya cobrados."""
    users = [make_user("lock_a"), make_user("lock_b")]
    fill_cart(users[0], (first_product, 1), (second_product, 1))
    fill_cart(users[1], (second_product, 1), (first_product, 1))
    paid = []
    for user in users:
        assert pay(user).status_code == 200
        attempt = PaymentAttempt.objects.filter(user=user).latest("id")
        paid.append(api.succeed(attempt.stripe_payment_intent_id))
    return paid


def test_opposite_line_orders_never_deadlock_over_many_runs(api):
    for run in range(15):
        first = make_product(f"A{run}", price="10.00", stock=10)
        second = make_product(f"B{run}", price="10.00", stock=10)
        Order.objects.all().delete()
        PaymentAttempt.objects.all().delete()
        Cart.objects.all().delete()
        from django.contrib.auth import get_user_model

        get_user_model().objects.filter(username__startswith="lock_").delete()
        paid = two_product_buyers(api, first, second)
        results = parallel(*[lambda p=p: process_payment_succeeded(p) for p in paid])
        no_errors(results)
        first.refresh_from_db()
        second.refresh_from_db()
        assert (first.stock, second.stock) == (8, 8) and Order.objects.count() == 2


def test_order_processing_and_cancel_order_on_crossed_products_never_deadlock(api):
    for run in range(15):
        first = make_product(f"C{run}", price="10.00", stock=10)
        second = make_product(f"D{run}", price="10.00", stock=10)
        buyer = make_user(f"m11_{run}")
        fill_cart(buyer, (first, 1), (second, 1))
        assert pay(buyer).status_code == 200
        attempt = PaymentAttempt.objects.filter(user=buyer).latest("id")
        paid = api.succeed(attempt.stripe_payment_intent_id)
        pending = Order.objects.create(
            user=make_user(f"m11p_{run}"), full_name="x", email="x@example.invalid", address="a", city="c",
            postal_code="1", total=Decimal("20.00"), status="PENDING",
        )
        OrderItem.objects.create(order=pending, product=second, price=Decimal("10.00"), quantity=1)
        OrderItem.objects.create(order=pending, product=first, price=Decimal("10.00"), quantity=1)
        results = parallel(lambda: process_payment_succeeded(paid), lambda: OrderService.cancel_order(pending.pk))
        no_errors(results)
        first.refresh_from_db()
        second.refresh_from_db()
        assert (first.stock, second.stock) == (10, 10)  # -1 por el pedido pagado, +1 por la cancelación


# ---------------------------------------------------------------------------
# Esperas de bloqueo, interrupciones y restricciones
# ---------------------------------------------------------------------------


def test_cart_lock_timeout_returns_a_retryable_409_instead_of_hanging(api, monkeypatch):
    user = make_user("timeout")
    cart = fill_cart(user, (make_product("P", price="10.00", stock=10), 1))
    monkeypatch.setattr(payment_locks, "LOCK_TIMEOUT_SECONDS", 0.5)
    holder = psycopg2.connect(**connection.get_connection_params())
    with holder.cursor() as cur:
        cur.execute("SELECT id FROM carrito_cart WHERE id = %s FOR UPDATE", [cart.pk])
    try:
        started = time.monotonic()
        response = pay(user)
        assert response.status_code == 409 and response.json()["code"] == "PAYMENT_BUSY"
        assert time.monotonic() - started < 3
    finally:
        holder.rollback()
        holder.close()
    assert not PaymentAttempt.objects.exists() and api.calls == []
    assert pay(user).status_code == 200  # sin el bloqueo, funciona


def test_process_death_during_the_call_releases_the_advisory_lock_and_is_recovered(api, monkeypatch):
    user = make_user("death")
    fill_cart(user, (make_product("P", price="10.00", stock=10), 1))

    def fire(name):
        if name == "after_call_started":
            raise ProcessDeath(name)

    monkeypatch.setattr(crash_points, "crash_point", fire)
    results = parallel(lambda: pay(user))
    assert isinstance(results[0], ProcessDeath)
    assert not granted_holders()  # el cerrojo de B0 se libera aunque muera la petición
    attempt = PaymentAttempt.objects.get()
    assert attempt.status == Status.CREATING and attempt.unrecorded_stripe_calls == 1
    monkeypatch.undo()
    api.install(monkeypatch)
    ExternalPaymentCall.objects.filter(outcome="in_flight").update(started_at=timezone.now() - timedelta(minutes=1))
    assert pay(user).status_code == 200
    assert len(api.created_calls()) == 1 and not granted_holders()


def test_database_constraints_on_postgres():
    user = make_user("constraints")
    base = dict(user=user, amount_cents=100, total=Decimal("1.00"), items_signature="x")
    PaymentAttempt.objects.create(status=Status.PENDING, may_fulfill=True, **base)
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentAttempt.objects.create(status=Status.RECONCILING, may_fulfill=True, **base)
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentAttempt.objects.create(status=Status.ABANDONED, may_fulfill=True, **base)
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentAttempt.objects.create(status=Status.CANCELLED, may_fulfill=False, **{**base, "amount_cents": 0})
    PaymentAttempt.objects.create(status=Status.CANCELLING_SUPERSEDED, may_fulfill=False, **base)
    PaymentIncident.objects.create(kind=Kind.CANDIDATE_PAID, stripe_payment_intent_id="pi_1")
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentIncident.objects.create(kind=Kind.CANDIDATE_PAID, stripe_payment_intent_id="pi_1")
    PaymentIncident.objects.create(kind=Kind.MULTIPLE_ATTEMPTS_PAID, user=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentIncident.objects.create(kind=Kind.MULTIPLE_ATTEMPTS_PAID, user=user)
    PaymentIncident.objects.filter(kind=Kind.MULTIPLE_ATTEMPTS_PAID).update(status="RESOLVED")
    PaymentIncident.objects.create(kind=Kind.MULTIPLE_ATTEMPTS_PAID, user=user)  # una nueva abierta ya es posible
