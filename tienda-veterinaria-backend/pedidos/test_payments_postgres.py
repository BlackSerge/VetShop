"""Concurrencia real del núcleo de pagos en PostgreSQL.

Solo se ejecuta con la excepción estricta de conftest.py:
    VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 VETSHOP_CONCURRENCY_DB_URL=... \
    pytest --ds=backend.settings.pg_concurrency -m postgres

Cada hilo usa su propia conexión. Solo se sustituye la API de Stripe.
"""

import re
import threading
import time
from datetime import timedelta
from decimal import Decimal

import psycopg2
import pytest
import stripe
from django.db import IntegrityError, connection, transaction
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from carrito.models import Cart, CartItem
from carrito.exceptions import CartItemNotFoundError
from carrito import services as carrito_services
from carrito.services import CartService
from operaciones.freeze import advisory_lock_holders
from pedidos import crash_points, payment_attempts, payment_locks, payment_recovery
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import ExternalPaymentCall, Order, OrderItem, PaymentAttempt, PaymentIncident
from pedidos.services import OrderService
from pedidos.test_support import (
    FakeStripeAPI,
    Worker,
    api_client,
    fill_cart,
    make_product,
    make_user,
    pause_after,
    pause_at,
)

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


def wait_until(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def wait_for_lock_waiters(count=1, timeout=10.0):
    """Espera, consultando PostgreSQL, a que `count` sesiones estén bloqueadas esperando un bloqueo.

    Sustituye a las pausas de tiempo: cuando vuelve, la operación posterior ya está detrás del bloqueo.
    """

    def waiting():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND wait_event_type = 'Lock' AND pid <> pg_backend_pid()"
            )
            return cursor.fetchone()[0] >= count

    assert wait_until(waiting, timeout), "ninguna sesión llegó a esperar un bloqueo"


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
        resolution_status="RESOLVED", resolution_kind="ADMIN_OVERRIDE", resolved_at=timezone.now(),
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


def test_many_simultaneous_payments_all_reuse_the_single_payment_intent(api):
    user = make_user("c1b")
    fill_cart(user, (make_product("P", price="10.00", stock=10), 1))
    api.create_delay = 0.3  # las demás esperan a la llamada en curso de la primera
    results = parallel(*[lambda: pay(user) for _ in range(6)])
    no_errors(results)
    assert codes(results) == [200] * 6
    assert len({r.json()["clientSecret"] for r in results}) == 1
    assert PaymentAttempt.objects.filter(user=user, status__in=PaymentAttempt.ACTIVE_STATUSES).count() == 1
    assert len(api.created_calls()) == 1 and len(api.intents) == 1


def test_cart_update_after_the_snapshot_is_cancelled_and_recreated_on_the_next_payment(api, monkeypatch):
    user = make_user("c2a")
    cart = fill_cart(user, (make_product("P", price="10.00", stock=50), 1))
    item = CartItem.objects.get(cart=cart)
    snapshot_taken = pause_after(monkeypatch, payment_attempts, "build_snapshot")
    payer = Worker(lambda: pay(user))
    snapshot_taken.wait_reached()  # el pago tiene el carrito bloqueado con la instantánea ya construida
    writer = Worker(lambda: CartService.update_cart_item(cart.pk, item.pk, 4))
    wait_for_lock_waiters()
    assert not writer.done
    snapshot_taken.release()
    payer.join()
    writer.join()
    assert payer.error is None and writer.error is None and payer.result.status_code == 200
    first = PaymentAttempt.objects.get()
    assert first.status == Status.PENDING and first.amount_cents == 1000  # la instantánea no vio la escritura
    assert pay(user).status_code == 200  # el contenido cambió: se cancela y se vuelve a crear
    first.refresh_from_db()
    second = PaymentAttempt.objects.exclude(pk=first.pk).get()
    assert first.status == Status.CANCELLED and api.intents[first.stripe_payment_intent_id]["status"] == "canceled"
    assert second.status == Status.PENDING and second.amount_cents == 4000
    assert len(api.created_calls()) == 2 and [c[0] for c in api.calls].count("cancel") == 1


def test_cart_update_before_the_snapshot_is_included_in_it(api, monkeypatch):
    user = make_user("c2b")
    cart = fill_cart(user, (make_product("P", price="10.00", stock=50), 1))
    item = CartItem.objects.get(cart=cart)
    lock_taken = pause_after(monkeypatch, carrito_services, "_lock_cart")
    writer = Worker(lambda: CartService.update_cart_item(cart.pk, item.pk, 4))
    lock_taken.wait_reached()  # la escritura tiene el bloqueo del carrito
    payer = Worker(lambda: pay(user))
    wait_for_lock_waiters()
    assert not payer.done
    lock_taken.release()
    writer.join()
    payer.join()
    assert writer.error is None and payer.error is None and payer.result.status_code == 200
    attempt = PaymentAttempt.objects.get()
    assert attempt.amount_cents == 4000 and attempt.items.get().quantity == 4
    assert len(api.created_calls()) == 1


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
    wait_for_lock_waiters()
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
    wait_for_lock_waiters()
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
    assert Cart.objects.filter(user=user).count() == 0  # la transacción rechazada deshace también el carrito creado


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


def test_second_webhook_waits_for_the_first_and_is_a_no_op(api, monkeypatch):
    user = make_user("c5b")
    product = make_product("P", price="10.00", stock=10)
    _, paid = paid_attempt(api, user, product, quantity=2)
    holding_locks = pause_at(monkeypatch, "webhook_after_locks")
    first = Worker(lambda: process_payment_succeeded(paid))
    holding_locks.wait_reached()
    second = Worker(lambda: process_payment_succeeded(paid))
    wait_for_lock_waiters()
    assert not second.done
    holding_locks.release()
    first.join()
    second.join()
    assert first.error is None and second.error is None
    assert first.result.status == second.result.status == Status.COMPLETED
    assert first.result.order_id == second.result.order_id and Order.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 8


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


@pytest.mark.parametrize(
    "first, reason", [("abandoned", "paid_after_abandon"), ("active", "paid_after_superseded")]
)
def test_late_payment_of_an_abandoned_attempt_and_the_active_payment_in_a_forced_order(api, monkeypatch, first, reason):
    user = make_user("m1")
    product = make_product("P", price="10.00", stock=10)
    fill_cart(user, (product, 2))
    attempt_a, intent_a = abandoned_with_charge(api, user)
    assert pay(user).status_code == 200
    attempt_b = PaymentAttempt.objects.get(user=user, status=Status.PENDING)
    paid_a, paid_b = api.succeed(intent_a["id"]), api.succeed(attempt_b.stripe_payment_intent_id)
    ordered = [paid_a, paid_b] if first == "abandoned" else [paid_b, paid_a]
    holding_locks = pause_at(monkeypatch, "webhook_after_locks")
    leader = Worker(lambda: process_payment_succeeded(ordered[0]))
    holding_locks.wait_reached()
    follower = Worker(lambda: process_payment_succeeded(ordered[1]))
    wait_for_lock_waiters()
    assert not follower.done
    holding_locks.release()
    leader.join()
    follower.join()
    assert leader.error is None and follower.error is None
    attempt_a.refresh_from_db()
    attempt_b.refresh_from_db()
    assert Order.objects.count() == 1 and attempt_b.status == Status.COMPLETED
    assert attempt_a.status == Status.PAID_UNFULFILLED and attempt_a.failure_reason == reason
    product.refresh_from_db()
    assert product.stock == 8  # descontado una sola vez
    assert PaymentIncident.objects.filter(kind=Kind.MULTIPLE_ATTEMPTS_PAID, status="OPEN").count() == 1
    assert PaymentIncident.objects.filter(kind=Kind(reason)).count() == 1


def test_cancellation_waits_behind_the_webhook_and_confirms_the_payment(api, monkeypatch):
    user = make_user("m2b")
    product = make_product("P", price="10.00", stock=10)
    attempt, paid = paid_attempt(api, user, product)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.CANCELLING)
    holding_locks = pause_at(monkeypatch, "webhook_after_locks")
    webhook = Worker(lambda: process_payment_succeeded(paid))
    holding_locks.wait_reached()
    cancellation = Worker(lambda: payment_recovery.advance_cancellation(attempt.pk))
    wait_for_lock_waiters()
    assert not cancellation.done
    holding_locks.release()
    webhook.join()
    cancellation.join()
    assert webhook.error is None and cancellation.error is None
    assert webhook.result.status == Status.COMPLETED and cancellation.result == payment_recovery.PAID
    attempt.refresh_from_db()
    assert attempt.status == Status.COMPLETED and Order.objects.count() == 1
    product.refresh_from_db()
    assert product.stock == 9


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


def test_two_users_competing_for_the_last_unit(api, monkeypatch):
    scarce = make_product("Escaso", price="10.00", stock=1)
    first_user, second_user = make_user("u1"), make_user("u2")
    first_attempt, paid_1 = paid_attempt(api, first_user, scarce)
    second_attempt, paid_2 = paid_attempt(api, second_user, scarce)
    holding_row = pause_at(monkeypatch, "after_stock_before_order")
    first = Worker(lambda: process_payment_succeeded(paid_1))
    holding_row.wait_reached()  # el primero descontó la unidad y mantiene la fila del producto
    second = Worker(lambda: process_payment_succeeded(paid_2))
    wait_for_lock_waiters()
    assert not second.done
    holding_row.release()
    first.join()
    second.join()
    assert first.error is None and second.error is None
    first_attempt.refresh_from_db()
    second_attempt.refresh_from_db()
    assert first_attempt.status == Status.COMPLETED
    assert second_attempt.status == Status.PAID_UNFULFILLED and second_attempt.failure_reason == "insufficient_stock"
    scarce.refresh_from_db()
    assert scarce.stock == 0 and Order.objects.count() == 1


def test_cart_update_waits_for_the_webhook_and_finds_the_line_gone(api, monkeypatch):
    user = make_user("cartrace_a")
    product = make_product("P", price="10.00", stock=50)
    attempt, paid = paid_attempt(api, user, product, quantity=2)
    item = CartItem.objects.get(cart__user=user)
    holding_locks = pause_at(monkeypatch, "webhook_after_locks")
    webhook = Worker(lambda: process_payment_succeeded(paid))
    holding_locks.wait_reached()
    writer = Worker(lambda: CartService.update_cart_item(item.cart_id, item.pk, 5))
    wait_for_lock_waiters()
    assert not writer.done
    holding_locks.release()
    webhook.join()
    writer.join()
    assert webhook.error is None and isinstance(writer.error, CartItemNotFoundError)
    assert Order.objects.get().items.get().quantity == 2
    assert not CartItem.objects.filter(cart__user=user).exists()


def test_webhook_waits_for_the_cart_update_and_subtracts_only_what_was_paid(api, monkeypatch):
    user = make_user("cartrace_b")
    product = make_product("P", price="10.00", stock=50)
    attempt, paid = paid_attempt(api, user, product, quantity=2)
    item = CartItem.objects.get(cart__user=user)
    lock_taken = pause_after(monkeypatch, carrito_services, "_lock_cart")
    writer = Worker(lambda: CartService.update_cart_item(item.cart_id, item.pk, 5))
    lock_taken.wait_reached()
    webhook = Worker(lambda: process_payment_succeeded(paid))
    wait_for_lock_waiters()
    assert not webhook.done
    lock_taken.release()
    writer.join()
    webhook.join()
    assert writer.error is None and webhook.error is None
    assert Order.objects.get().items.get().quantity == 2  # el pedido siempre lleva lo pagado
    assert list(CartItem.objects.filter(cart__user=user).values_list("quantity", flat=True)) == [3]  # 5 - 2 pagados


def test_new_payment_request_waits_for_the_webhook_and_finds_an_empty_cart(api, monkeypatch):
    user = make_user("c4a")
    product = make_product("P", price="10.00", stock=10)
    attempt, paid = paid_attempt(api, user, product, quantity=2)
    holding_locks = pause_at(monkeypatch, "webhook_after_locks")
    webhook = Worker(lambda: process_payment_succeeded(paid))
    holding_locks.wait_reached()
    payer = Worker(lambda: pay(user))
    wait_for_lock_waiters()
    assert not payer.done
    holding_locks.release()
    webhook.join()
    payer.join()
    assert webhook.error is None and payer.error is None
    assert payer.result.status_code == 400 and payer.result.json() == {"error": "El carrito está vacío."}
    assert Order.objects.count() == 1 and len(api.created_calls()) == 1
    product.refresh_from_db()
    assert product.stock == 8


def test_webhook_waits_for_a_payment_request_and_the_request_reports_it_completed(api, monkeypatch):
    user = make_user("c4b")
    product = make_product("P", price="10.00", stock=10)
    attempt, paid = paid_attempt(api, user, product, quantity=2)
    snapshot_compared = pause_after(monkeypatch, payment_attempts, "build_snapshot")
    payer = Worker(lambda: pay(user))
    snapshot_compared.wait_reached()  # la petición de pago tiene Cart e intentos bloqueados
    webhook = Worker(lambda: process_payment_succeeded(paid))
    wait_for_lock_waiters()
    assert not webhook.done
    snapshot_compared.release()
    payer.join()
    webhook.join()
    assert webhook.error is None and payer.error is None
    assert payer.result.status_code == 409 and payer.result.json()["code"] == "PAYMENT_ALREADY_COMPLETED"
    assert Order.objects.count() == 1 and len(api.created_calls()) == 1
    product.refresh_from_db()
    assert product.stock == 8


def test_payment_request_with_an_emptied_cart_never_loses_the_paid_order_to_the_webhook(api, monkeypatch):
    """El pago (carrito vaciado) pasa el intento a CANCELLING mientras el webhook del cobro espera el bloqueo."""
    user = make_user("c4c")
    product = make_product("P", price="10.00", stock=10)
    attempt, paid = paid_attempt(api, user, product, quantity=2)
    CartItem.objects.filter(cart__user=user).delete()
    attempts_locked = pause_after(monkeypatch, payment_attempts, "lock_user_attempts")
    payer = Worker(lambda: pay(user))
    attempts_locked.wait_reached()  # la petición de pago tiene Cart e intentos bloqueados
    webhook = Worker(lambda: process_payment_succeeded(paid))
    wait_for_lock_waiters()
    assert not webhook.done
    attempts_locked.release()
    payer.join()
    webhook.join()
    assert webhook.error is None and payer.error is None
    assert payer.result.status_code == 409 and payer.result.json()["code"] == "PAYMENT_ALREADY_COMPLETED"
    attempt.refresh_from_db()
    assert attempt.status == Status.COMPLETED and attempt.cancel_requested_reason == "cart_not_viable"
    assert Order.objects.count() == 1 and Order.objects.get().items.get().quantity == 2  # desde la instantánea
    product.refresh_from_db()
    assert product.stock == 8


# ---------------------------------------------------------------------------
# Orden de bloqueos observado en el SQL (M10, M11)
# ---------------------------------------------------------------------------


def lock_statements(queries):
    """(posición, tabla) de cada SELECT ... FOR UPDATE y de cada UPDATE de productos, en orden de ejecución."""
    found = []
    for index, query in enumerate(queries):
        sql = query["sql"]
        for table in ("carrito_cart", "pedidos_paymentattempt"):
            if f'"{table}"' in sql and "FOR UPDATE" in sql and sql.lstrip().upper().startswith("SELECT"):
                found.append((index, table))
        if sql.lstrip().upper().startswith('UPDATE "PRODUCTOS_PRODUCTO"'):
            found.append((index, "productos_producto"))
    return found


def test_lock_helpers_take_row_locks_cart_first_then_attempts():
    user = make_user("sqlcheck")
    with CaptureQueriesContext(connection) as queries, transaction.atomic():
        payment_locks.lock_user_cart(user.pk)
        payment_locks.lock_user_attempts(user.pk)
    tables = [table for _, table in lock_statements(queries.captured_queries)]
    assert tables == ["carrito_cart", "pedidos_paymentattempt"]


def test_webhook_takes_locks_in_cart_attempts_products_order(api):
    user = make_user("sqlorder")
    low, high = make_product("Bajo", price="10.00", stock=10), make_product("Alto", price="10.00", stock=10)
    fill_cart(user, (high, 1), (low, 1))
    assert pay(user).status_code == 200
    paid = api.succeed(PaymentAttempt.objects.get().stripe_payment_intent_id)
    with CaptureQueriesContext(connection) as queries:
        process_payment_succeeded(paid)
    tables = [table for _, table in lock_statements(queries.captured_queries)]
    assert tables == ["carrito_cart", "pedidos_paymentattempt", "productos_producto", "productos_producto"]
    product_updates = [q["sql"] for q in queries.captured_queries if q["sql"].lstrip().upper().startswith('UPDATE "PRODUCTOS_PRODUCTO"')]
    assert len(product_updates) == 2


def test_payment_plan_takes_locks_in_cart_then_attempts_order(api):
    user = make_user("sqlplan")
    fill_cart(user, (make_product("P", price="10.00", stock=10), 1))
    with CaptureQueriesContext(connection) as queries:
        assert pay(user).status_code == 200
    tables = [table for _, table in lock_statements(queries.captured_queries)]
    assert tables[:2] == ["carrito_cart", "pedidos_paymentattempt"]
    assert tables.index("pedidos_paymentattempt") > tables.index("carrito_cart")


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
    assert not granted_holders()  # el cerrojo de la congelación se libera aunque muera la petición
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


# ---------------------------------------------------------------------------
# Fusión del carrito anónimo al iniciar sesión frente al webhook
# ---------------------------------------------------------------------------


def merge_request(anonymous_cart):
    return RequestFactory().post("/", HTTP_X_CART_SESSION=str(anonymous_cart.session_key))


def merge_world(api, anonymous_is_lower):
    """Usuario con un intento PENDING ya cobrado (P x2 en su carrito) y un carrito anónimo con P x3 y Q x1."""
    from usuarios import views as usuarios_views

    user = make_user("merger")
    product = make_product("P", price="10.00", stock=50)
    other = make_product("Q", price="5.00", stock=50)

    def anonymous():
        cart = Cart.objects.create()
        CartItem.objects.create(cart=cart, product=product, quantity=3, price=Decimal("0.01"))
        CartItem.objects.create(cart=cart, product=other, quantity=1, price=Decimal("0.01"))
        return cart

    anon = anonymous() if anonymous_is_lower else None
    attempt, paid = paid_attempt(api, user, product, quantity=2)
    anon = anon or anonymous()
    assert (anon.pk < Cart.objects.get(user=user).pk) == anonymous_is_lower
    return user, product, other, anon, attempt, paid, usuarios_views


def assert_nothing_committed_yet(user, product, anon, attempt):
    """Mientras una de las dos operaciones espera, la otra no ha confirmado nada."""
    assert Cart.objects.filter(pk=anon.pk).exists() and not Order.objects.exists()
    assert PaymentAttempt.objects.get(pk=attempt.pk).status == Status.PENDING
    assert list(CartItem.objects.filter(cart__user=user).values_list("quantity", flat=True)) == [2]


def assert_final_state(user, product, other, anon, attempt, merge_result):
    """Estado final único, sea cual sea el orden: 2 (propios) + 3 (anónimo) - 2 (pagados) = 3; Q intacto."""
    assert merge_result is not None
    assert {i.product_id: (i.quantity, i.price) for i in CartItem.objects.filter(cart__user=user)} == {
        product.pk: (3, Decimal("10.00")),
        other.pk: (1, Decimal("5.00")),
    }
    assert not Cart.objects.filter(pk=anon.pk).exists() and not CartItem.objects.filter(cart_id=anon.pk).exists()
    order = Order.objects.get()
    line = order.items.get()
    assert (order.user, order.total, line.product, line.quantity, line.price) == (
        user, Decimal("20.00"), product, 2, Decimal("10.00")
    )
    attempt.refresh_from_db()
    assert attempt.status == Status.COMPLETED and attempt.order == order
    product.refresh_from_db()
    other.refresh_from_db()
    assert (product.stock, other.stock) == (48, 50)


@pytest.mark.parametrize("anonymous_is_lower", [True, False], ids=["anon_lower_id", "anon_higher_id"])
def test_webhook_waits_for_the_login_merge_that_holds_both_carts(api, monkeypatch, anonymous_is_lower):
    user, product, other, anon, attempt, paid, views = merge_world(api, anonymous_is_lower)
    carts_locked = pause_after(monkeypatch, carrito_services, "lock_carts")
    merger = Worker(lambda: views._merge_anonymous_cart(merge_request(anon), user))
    carts_locked.wait_reached()  # la fusión tiene los dos carritos bloqueados y no ha escrito nada confirmado
    webhook = Worker(lambda: process_payment_succeeded(paid))
    wait_for_lock_waiters()  # el webhook está realmente bloqueado en PostgreSQL
    assert not webhook.done
    assert_nothing_committed_yet(user, product, anon, attempt)
    carts_locked.release()
    merger.join()
    webhook.join()
    assert merger.error is None and webhook.error is None
    assert_final_state(user, product, other, anon, attempt, merger.result)


@pytest.mark.parametrize("anonymous_is_lower", [True, False], ids=["anon_lower_id", "anon_higher_id"])
def test_login_merge_waits_for_the_webhook_and_loses_no_quantity(api, monkeypatch, anonymous_is_lower):
    user, product, other, anon, attempt, paid, views = merge_world(api, anonymous_is_lower)
    holding_locks = pause_at(monkeypatch, "webhook_after_locks")
    webhook = Worker(lambda: process_payment_succeeded(paid))
    holding_locks.wait_reached()  # el webhook tiene el carrito del usuario bloqueado
    merger = Worker(lambda: views._merge_anonymous_cart(merge_request(anon), user))
    wait_for_lock_waiters()  # la fusión está realmente bloqueada en PostgreSQL
    assert not merger.done
    assert_nothing_committed_yet(user, product, anon, attempt)
    holding_locks.release()
    webhook.join()
    merger.join()
    assert merger.error is None and webhook.error is None
    assert_final_state(user, product, other, anon, attempt, merger.result)


def test_second_simultaneous_merge_of_the_same_anonymous_cart_is_a_no_op(api, monkeypatch):
    from usuarios import views

    user = make_user("doublemerge")
    product = make_product("P", price="10.00", stock=50)
    fill_cart(user, (product, 2))
    anon = Cart.objects.create()
    CartItem.objects.create(cart=anon, product=product, quantity=3, price=Decimal("0.01"))
    carts_locked = pause_after(monkeypatch, carrito_services, "lock_carts")
    first = Worker(lambda: views._merge_anonymous_cart(merge_request(anon), user))
    carts_locked.wait_reached()
    second = Worker(lambda: views._merge_anonymous_cart(merge_request(anon), user))
    wait_for_lock_waiters()
    assert not second.done
    carts_locked.release()
    first.join()
    second.join()
    assert first.error is None and second.error is None
    assert first.result is not None and second.result is None  # el segundo ya no encuentra el carrito anónimo
    assert list(CartItem.objects.filter(cart__user=user).values_list("quantity", flat=True)) == [5]  # no se duplica
    assert not Cart.objects.filter(pk=anon.pk).exists()


@pytest.mark.parametrize("anonymous_is_lower", [True, False], ids=["anon_lower_id", "anon_higher_id"])
def test_login_merge_locks_carts_in_ascending_order_before_the_first_write(api, anonymous_is_lower):
    user, product, other, anon, attempt, paid, views = merge_world(api, anonymous_is_lower)
    user_cart_id = Cart.objects.get(user=user).pk
    with CaptureQueriesContext(connection) as queries:
        assert views._merge_anonymous_cart(merge_request(anon), user) is not None
    statements = [q["sql"] for q in queries.captured_queries]
    lock_positions, locked_ids = [], []
    for index, sql in enumerate(statements):
        if sql.lstrip().upper().startswith("SELECT") and 'FROM "carrito_cart"' in sql and "FOR UPDATE" in sql:
            lock_positions.append(index)
            locked_ids.append(int(re.search(r'"carrito_cart"\."id" = (\d+)', sql).group(1)))
    assert locked_ids == sorted([anon.pk, user_cart_id])
    write = re.compile(r'^(INSERT INTO|UPDATE|DELETE FROM) "carrito_cart(item)?"', re.IGNORECASE)
    first_write = next(i for i, sql in enumerate(statements) if write.match(sql.lstrip()))
    assert max(lock_positions) < first_write  # ninguna línea ni borrado antes de tener los dos bloqueos


# ---------------------------------------------------------------------------
# CREATING con y sin llamadas a Stripe frente a una petición concurrente
# ---------------------------------------------------------------------------


def creating_world(name):
    user = make_user(name)
    cart = fill_cart(user, (make_product("P", price="10.00", stock=50), 1))
    return user, cart, CartItem.objects.get(cart=cart)


def test_uncalled_attempt_discarded_while_its_request_is_paused_is_never_sent(api, monkeypatch):
    """A persiste su intento y se detiene antes de llamar a Stripe; B, con otro contenido, lo descarta."""
    user, cart, item = creating_world("creating_discard")
    persisted = pause_at(monkeypatch, "after_attempt_persisted")
    first = Worker(lambda: pay(user))
    persisted.wait_reached()  # transacción de A confirmada: CREATING con started=0 y sin bloqueos
    old = PaymentAttempt.objects.get()
    CartService.update_cart_item(cart.pk, item.pk, 3)
    second = pay(user)
    assert second.status_code == 200
    persisted.release()
    first.join()
    assert first.error is None and first.result.status_code == 200
    old.refresh_from_db()
    new = PaymentAttempt.objects.exclude(pk=old.pk).get()
    assert (old.status, old.may_fulfill, old.failure_reason) == (Status.FAILED, False, "superseded_before_call")
    assert new.status == Status.PENDING and new.amount_cents == 3000
    assert api.created_calls() == [("create", new.idempotency_key)]  # la clave de A nunca llegó a Stripe
    # A vuelve a decidir y recibe el mismo PaymentIntent que B, con el contenido actual.
    assert first.result.json()["clientSecret"] == second.json()["clientSecret"]


def test_request_past_its_last_check_skips_stripe_when_its_attempt_was_discarded(api, monkeypatch):
    """A ya pasó `_prepare_call`; B descarta el intento; A lo ve bajo bloqueo y no llama a Stripe (409)."""
    user, cart, item = creating_world("creating_skip")
    prepared = pause_after(monkeypatch, payment_attempts, "_prepare_call")
    first = Worker(lambda: pay(user))
    prepared.wait_reached()  # A decidió «go» y no retiene ningún bloqueo
    old = PaymentAttempt.objects.get()
    CartService.update_cart_item(cart.pk, item.pk, 3)
    assert pay(user).status_code == 200
    prepared.release()
    first.join()
    assert first.error is None
    assert first.result.status_code == 409 and first.result.json()["code"] == "PAYMENT_BUSY"
    old.refresh_from_db()
    new = PaymentAttempt.objects.exclude(pk=old.pk).get()
    assert old.status == Status.FAILED and old.stripe_calls_started == 0
    assert api.created_calls() == [("create", new.idempotency_key)]
    assert not ExternalPaymentCall.objects.filter(attempt=old).exists()


def test_called_attempt_is_never_discarded_and_its_stale_secret_is_not_delivered(api, monkeypatch):
    """A confirmó `started=1` y va a llamar a Stripe; B, con otro contenido, retoma el intento con su clave."""
    user, cart, item = creating_world("creating_called")
    started = pause_at(monkeypatch, "after_call_started")
    first = Worker(lambda: pay(user))
    started.wait_reached()  # ticket y contador confirmados; la petición HTTP aún no salió
    old = PaymentAttempt.objects.get()
    assert old.stripe_calls_started == 1
    CartService.update_cart_item(cart.pk, item.pk, 3)

    plans, in_flight_seen = [], []
    original_plan, original_live = payment_attempts._plan, payment_attempts._live_call_in_flight

    def recording_plan(user_id):
        plans.append(original_plan(user_id))
        return plans[-1]

    def recording_live(*args, **kwargs):
        result = original_live(*args, **kwargs)
        in_flight_seen.append(result)
        return result

    monkeypatch.setattr(payment_attempts, "_plan", recording_plan)
    monkeypatch.setattr(payment_attempts, "_live_call_in_flight", recording_live)
    second = Worker(lambda: pay(user))
    assert wait_until(lambda: True in in_flight_seen)  # B retomó el intento de A y espera su llamada en curso
    assert plans[0] == payment_attempts._Plan("create", old.pk, fresh=False)  # nunca se descarta con started=1
    started.release()
    first.join()
    second.join()
    assert first.error is None and second.error is None
    assert first.result.status_code == 200 and second.result.status_code == 200
    old.refresh_from_db()
    new = PaymentAttempt.objects.exclude(pk=old.pk).get()
    # Una sola llamada con la clave de A; su PaymentIntent (precio antiguo) se cancela y B recibe el nuevo.
    assert api.created_calls() == [("create", old.idempotency_key), ("create", new.idempotency_key)]
    assert old.status == Status.CANCELLED and api.intents[old.stripe_payment_intent_id]["status"] == "canceled"
    assert new.status == Status.PENDING and new.amount_cents == 3000
    assert second.result.json()["clientSecret"] == api.intents[new.stripe_payment_intent_id]["client_secret"]


# ---------------------------------------------------------------------------
# Descubrimiento de un intento abandonado frente al webhook de su cobro tardío
# ---------------------------------------------------------------------------


def discoverable_paid(api, name):
    """A abandonado sin id (respuesta perdida) cuyo PaymentIntent se cobra; B ya generó el pedido."""
    user = make_user(name)
    product = make_product("P", price="10.00", stock=10)
    fill_cart(user, (product, 2))
    attempt_a, intent_a = abandoned_with_charge(api, user)
    assert pay(user).status_code == 200
    attempt_b = PaymentAttempt.objects.filter(user=user).exclude(pk=attempt_a.pk).get()
    process_payment_succeeded(api.succeed(attempt_b.stripe_payment_intent_id))
    attempt_a.refresh_from_db()
    assert attempt_a.status == Status.ABANDONED and attempt_a.cancel_on_discovery
    return attempt_a, api.succeed(intent_a["id"]), product


def assert_late_charge_recorded_once(attempt, product):
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.failure_reason == "paid_after_superseded"
    assert Order.objects.count() == 1 and PaymentIncident.objects.filter(kind=Kind.PAID_AFTER_SUPERSEDED).count() == 1
    product.refresh_from_db()
    assert product.stock == 8  # solo el pedido de B descontó


def test_discovery_that_listed_before_the_webhook_changes_nothing_once_the_charge_is_recorded(api, monkeypatch):
    attempt, paid, product = discoverable_paid(api, "disc_a")
    listed = pause_after(monkeypatch, payment_recovery, "_list_candidates")
    discovery = Worker(lambda: payment_recovery.discover_and_cancel(attempt.pk))
    listed.wait_reached()  # ya tiene el candidato, sin transacción ni bloqueos
    process_payment_succeeded(paid)  # el webhook registra el cobro mientras tanto
    listed.release()
    discovery.join()
    assert discovery.error is None and discovery.result == Status.PAID_UNFULFILLED
    assert [c for c in api.calls if c[0] == "cancel" and c[1] == paid["id"]] == []  # revalidó bajo bloqueo
    assert_late_charge_recorded_once(attempt, product)


def test_webhook_waiting_behind_the_discovery_records_the_charge_once(api, monkeypatch):
    attempt, paid, product = discoverable_paid(api, "disc_b")
    locked = pause_after(monkeypatch, payment_recovery, "_lock_one")
    discovery = Worker(lambda: payment_recovery.discover_and_cancel(attempt.pk))
    locked.wait_reached()  # la búsqueda tiene Cart e intentos bloqueados y aún no adoptó el id
    webhook = Worker(lambda: process_payment_succeeded(paid))
    wait_for_lock_waiters()
    assert not webhook.done
    locked.release()
    discovery.join()
    webhook.join()
    assert discovery.error is None and webhook.error is None
    assert discovery.result == Status.PAID_UNFULFILLED
    assert_late_charge_recorded_once(attempt, product)
