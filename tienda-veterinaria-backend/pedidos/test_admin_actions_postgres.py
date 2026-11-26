"""A-02: acciones administrativas de pagos en PostgreSQL real.

Solo se ejecuta con la excepción estricta de conftest.py:
    VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 VETSHOP_CONCURRENCY_DB_URL=... \
    pytest --ds=backend.settings.pg_concurrency -m postgres

Comprueba lo que SQLite no puede: que las llamadas a Stripe de las acciones del admin ocurren sin ninguna
transacción abierta (ni bloqueos de fila retenidos) y que dos administradores a la vez no se pisan.
"""

from datetime import timedelta

import pytest
import stripe
from django.db import connection, transaction
from django.test import Client
from django.utils import timezone

from pedidos import payment_recovery, resolution
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import Order, PaymentAttempt, PaymentIncident
from pedidos.test_payments_postgres import api, paid_attempt, wait_for_lock_waiters  # noqa: F401
from pedidos.test_support import Worker, api_client, fill_cart, make_product, make_user, pause_after, pause_at

pytestmark = [pytest.mark.postgres, pytest.mark.django_db(transaction=True)]

Status = PaymentAttempt.Status


def superuser(name):
    account = make_user(name)
    account.is_superuser = account.is_staff = True
    account.save()
    return account


def attempt_url(attempt, action):
    return f"/admin/pedidos/paymentattempt/{attempt.pk}/accion/{action}/"


def post_as(account, url, data=None):
    client = Client()
    client.force_login(account)
    return client.post(url, data or {}, follow=True)


def lock_waiters() -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
            "AND wait_event_type = 'Lock' AND pid <> pg_backend_pid()"
        )
        return cursor.fetchone()[0]


def watch_stripe(api, monkeypatch):
    """Anota, en cada llamada a Stripe, si hay una transacción abierta o un XID asignado a esta sesión."""
    seen = []

    def probe(label, original):
        def wrapper(*args, **kwargs):
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM pg_locks WHERE pid = pg_backend_pid() AND locktype = 'transactionid'"
                )
                seen.append((label, connection.in_atomic_block, cursor.fetchone()[0]))
            return original(*args, **kwargs)

        return wrapper

    for name in ("cancel", "retrieve", "list"):
        monkeypatch.setattr(stripe.PaymentIntent, name, probe(name, getattr(api, name)))
    return seen


def cancelling_attempt(api, user):
    attempt, paid = paid_attempt(api, user, make_product("P", price="10.00", stock=10), quantity=2)
    api.intents[attempt.stripe_payment_intent_id]["status"] = "requires_payment_method"  # sigue cancelable
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.CANCELLING)
    attempt.refresh_from_db()
    return attempt


def adoptable_attempt(api, user):
    fill_cart(user, (make_product("P", price="10.00", stock=10), 2))
    api.create_script.append("lose_response")
    api_client(user).post("/api/pedidos/create-payment-intent/", {}, format="json")
    attempt = PaymentAttempt.objects.get(user=user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.RECONCILING, reconciling_since=timezone.now())
    attempt.refresh_from_db()
    return attempt


# ---------------------------------------------------------------------------
# Stripe sin transacción abierta ni bloqueos retenidos
# ---------------------------------------------------------------------------


def test_retry_cancellation_calls_stripe_with_no_open_transaction(api, monkeypatch):
    attempt = cancelling_attempt(api, make_user("pgcancel"))
    seen = watch_stripe(api, monkeypatch)
    response = post_as(superuser("pgroot1"), attempt_url(attempt, "retry_cancel"))
    assert "Stripe confirmó la cancelación" in response.content.decode()
    assert seen == [("cancel", False, 0)]  # sin transacción en curso y sin XID: no retiene ningún bloqueo
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLED


def test_reconciliation_calls_stripe_with_no_open_transaction(api, monkeypatch):
    attempt = adoptable_attempt(api, make_user("pgreconcile"))
    seen = watch_stripe(api, monkeypatch)
    post_as(superuser("pgroot2"), attempt_url(attempt, "reconcile"))
    assert seen and all(entry[1:] == (False, 0) for entry in seen)
    assert [entry[0] for entry in seen] == ["list"]
    attempt.refresh_from_db()
    assert attempt.status == Status.PENDING


def test_reconciliation_that_finds_a_paid_intent_also_calls_stripe_outside_any_transaction(api, monkeypatch):
    attempt = adoptable_attempt(api, make_user("pgreconcilepaid"))
    api.succeed(api.last_intent["id"])
    seen = watch_stripe(api, monkeypatch)
    post_as(superuser("pgroot3"), attempt_url(attempt, "reconcile"))
    assert seen and all(entry[1:] == (False, 0) for entry in seen)
    attempt.refresh_from_db()
    assert attempt.status == Status.COMPLETED and Order.objects.count() == 1


def test_no_locks_are_held_while_stripe_is_called_so_a_second_admin_is_not_blocked(api, monkeypatch):
    attempt = cancelling_attempt(api, make_user("pgnolocks"))
    first_admin, second_admin = superuser("pgroot4"), superuser("pgroot5")
    cancel_accepted = pause_at(monkeypatch, "after_cancel_before_save")
    first = Worker(lambda: post_as(first_admin, attempt_url(attempt, "retry_cancel")))
    cancel_accepted.wait_reached()  # Stripe ya aceptó la cancelación y el primer administrador sigue en su petición
    second = Worker(lambda: post_as(second_admin, attempt_url(attempt, "retry_cancel")))
    second.join(15)  # no espera: el primero no retiene ni transacción ni bloqueos mientras tanto
    assert second.done and second.error is None and lock_waiters() == 0
    assert api.intents[attempt.stripe_payment_intent_id]["status"] == "canceled"
    cancel_accepted.release()
    first.join()
    assert first.error is None
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLED and not PaymentIncident.objects.exists()  # sin `cancel_unconfirmed`


@pytest.mark.parametrize(
    "call",
    [
        lambda attempt, paid: payment_recovery.advance_cancellation(attempt.pk),
        lambda attempt, paid: payment_recovery.reconcile_attempt(attempt.pk),
        lambda attempt, paid: payment_recovery.discover_and_cancel(attempt.pk),
        lambda attempt, paid: process_payment_succeeded(paid),
    ],
    ids=["advance_cancellation", "reconcile_attempt", "discover_and_cancel", "process_payment_succeeded"],
)
def test_stripe_services_refuse_to_run_inside_a_real_postgres_transaction(api, call):
    attempt = cancelling_attempt(api, make_user("pgguard"))
    paid = api.succeed(attempt.stripe_payment_intent_id)
    calls_before = list(api.calls)
    with transaction.atomic():  # en esta configuración VETSHOP_ALLOW_GATE_IN_ATOMIC es False
        with pytest.raises(RuntimeError, match="no puede ejecutarse dentro de una transacción"):
            call(attempt, paid)
    assert api.calls == calls_before and not Order.objects.exists()
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLING


# ---------------------------------------------------------------------------
# Dos administradores a la vez
# ---------------------------------------------------------------------------


def paid_unfulfilled_attempt(api, user):
    attempt, paid = paid_attempt(api, user, make_product("P", price="10.00", stock=10), quantity=2)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(
        status=Status.PAID_UNFULFILLED, may_fulfill=False, resolution_status="OPEN", failure_reason="amount_mismatch",
    )
    attempt.refresh_from_db()
    return attempt


def test_two_admins_resolving_the_same_payment_record_exactly_one_decision(api, monkeypatch):
    attempt = paid_unfulfilled_attempt(api, make_user("pgresolve"))
    admin_one, admin_two = superuser("pgadmin1"), superuser("pgadmin2")
    holding = pause_after(monkeypatch, resolution, "_lock_attempt")
    first = Worker(lambda: post_as(admin_one, attempt_url(attempt, "resolve"), {"resolution_kind": "REFUNDED", "note": "primera"}))
    holding.wait_reached()  # el primero tiene bloqueados Cart e intento y todavía no ha escrito
    second = Worker(lambda: post_as(admin_two, attempt_url(attempt, "resolve"), {"resolution_kind": "OTHER", "note": "segunda"}))
    wait_for_lock_waiters()  # el segundo está realmente bloqueado en PostgreSQL
    assert not second.done
    holding.release()
    first.join()
    second.join()
    assert first.error is None and second.error is None
    assert "Resolución del cobro registrada." in first.result.content.decode()
    assert "resolución abierta" in second.result.content.decode()  # revalidó el estado bajo bloqueo
    attempt.refresh_from_db()
    assert (attempt.resolution_kind, attempt.resolution_note, attempt.resolved_by) == ("REFUNDED", "primera", admin_one)


def test_two_admins_abandoning_the_same_attempt_create_a_single_override_incident(api, monkeypatch):
    attempt = adoptable_attempt(api, make_user("pgabandon"))
    PaymentAttempt.objects.filter(pk=attempt.pk).update(
        stripe_calls_succeeded=0, reconciling_since=timezone.now() - timedelta(hours=25), stripe_payment_intent_id=None,
    )
    admin_one, admin_two = superuser("pgadmin3"), superuser("pgadmin4")
    data = {"note": "motivo", "confirm_uncertainty": "on"}
    holding = pause_after(monkeypatch, resolution, "_lock_attempt")
    first = Worker(lambda: post_as(admin_one, attempt_url(attempt, "abandon"), data))
    holding.wait_reached()
    second = Worker(lambda: post_as(admin_two, attempt_url(attempt, "abandon"), data))
    wait_for_lock_waiters()
    assert not second.done
    holding.release()
    first.join()
    second.join()
    assert first.error is None and second.error is None
    assert "decisión administrativa" in first.result.content.decode()
    assert "Solo se puede abandonar un intento en RECONCILING." in second.result.content.decode()
    attempt.refresh_from_db()
    assert attempt.status == Status.ABANDONED and attempt.resolved_by == admin_one
    assert PaymentIncident.objects.filter(kind=PaymentIncident.Kind.ADMIN_OVERRIDE_ABANDON).count() == 1


def test_resolution_racing_with_a_new_payment_request_keeps_the_user_blocked_until_it_commits(api, monkeypatch):
    user = make_user("pgblocked")
    attempt = paid_unfulfilled_attempt(api, user)
    holding = pause_after(monkeypatch, resolution, "_lock_attempt")
    admin_worker = Worker(
        lambda: post_as(superuser("pgadmin5"), attempt_url(attempt, "resolve"), {"resolution_kind": "REFUNDED", "note": "ok"})
    )
    holding.wait_reached()
    payer = Worker(lambda: api_client(user).post("/api/pedidos/create-payment-intent/", {}, format="json"))
    wait_for_lock_waiters()  # el pago espera al bloqueo del Cart que tiene la resolución
    assert not payer.done
    holding.release()
    admin_worker.join()
    payer.join()
    assert admin_worker.error is None and payer.error is None
    attempt.refresh_from_db()
    assert attempt.resolution_status == "RESOLVED"
    # El pago se decidió después de la resolución: ya no está bloqueado por ella y crea un intento nuevo.
    assert payer.result.status_code == 200
    new_attempt = PaymentAttempt.objects.exclude(pk=attempt.pk).get(user=user)
    assert new_attempt.status == Status.PENDING and new_attempt.created_at >= attempt.resolved_at
