"""Reembolso desde el admin en PostgreSQL real: Stripe sin transacción abierta y dos administradores a la vez.

Solo se ejecuta con la excepción estricta de conftest.py:
    VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 VETSHOP_CONCURRENCY_DB_URL=... \
    pytest --ds=backend.settings.pg_concurrency -m postgres
"""

import pytest
import stripe
from django.db import connection

from pedidos import resolution, stripe_gateway
from pedidos.exceptions import AdminActionError
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import PaymentAttempt
from pedidos.test_admin_actions_postgres import attempt_url, lock_waiters, post_as, superuser
from pedidos.test_payments_postgres import api, paid_attempt  # noqa: F401
from pedidos.test_support import Worker, make_product, make_user, pause_after

pytestmark = [pytest.mark.postgres, pytest.mark.django_db(transaction=True)]

Status = PaymentAttempt.Status
REFUNDED = PaymentAttempt.ResolutionKind.REFUNDED


def unfulfilled_attempt(api, name):
    """Cobro sin pedido: Stripe cobró un importe distinto del del intento."""
    attempt, _ = paid_attempt(api, make_user(name), make_product("P", price="10.00", stock=10), quantity=2)
    intent = api.succeed(attempt.stripe_payment_intent_id, amount_received=1)
    process_payment_succeeded(intent)
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED and attempt.resolution_status == "OPEN"
    return attempt


def test_the_refund_calls_stripe_with_no_open_transaction(api, monkeypatch):
    attempt = unfulfilled_attempt(api, "pgrefund1")
    seen = []

    def probe(**kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_locks WHERE pid = pg_backend_pid() AND locktype = 'transactionid'")
            seen.append((connection.in_atomic_block, cursor.fetchone()[0]))
        return api.create_refund(**kwargs)

    monkeypatch.setattr(stripe.Refund, "create", probe)
    response = post_as(superuser("pgrefroot1"), attempt_url(attempt, "refund"), {"note": "n", "confirm_refund": "on"})
    assert "confirmado por Stripe" in response.content.decode()
    assert seen == [(False, 0)]  # sin transacción ni XID: no retiene bloqueos durante la llamada


def test_two_admins_refunding_at_once_refund_once_and_both_finish(api, monkeypatch):
    attempt = unfulfilled_attempt(api, "pgrefund2")
    first_admin, second_admin = superuser("pgrefroot2"), superuser("pgrefroot3")
    refunded = pause_after(monkeypatch, stripe_gateway, "create_refund")
    first = Worker(lambda: resolution.refund_paid_attempt(attempt.pk, "primero", True, first_admin))
    refunded.wait_reached()  # Stripe ya reembolsó y el primero aún no ha registrado nada
    second = Worker(lambda: resolution.refund_paid_attempt(attempt.pk, "segundo", True, second_admin))
    second.join(15)  # no espera al primero: este no retiene bloqueos
    assert second.error is None and lock_waiters() == 0
    refunded.release()
    first.join()

    assert first.error is None and first.result == second.result
    assert len(api.refunds[attempt.stripe_payment_intent_id]) == 1
    attempt.refresh_from_db()
    assert attempt.resolution_kind == REFUNDED and attempt.resolved_by == second_admin


def test_a_manual_resolution_during_the_refund_wins_and_the_refund_is_reported(api, monkeypatch):
    attempt = unfulfilled_attempt(api, "pgrefund3")
    refunder, other = superuser("pgrefroot4"), superuser("pgrefroot5")
    refunded = pause_after(monkeypatch, stripe_gateway, "create_refund")
    first = Worker(lambda: resolution.refund_paid_attempt(attempt.pk, "reembolso", True, refunder))
    refunded.wait_reached()
    resolution.resolve_paid_attempt(attempt.pk, PaymentAttempt.ResolutionKind.OTHER, "otra decisión", other)
    refunded.release()
    first.join()

    refund_id = api.refunds[attempt.stripe_payment_intent_id][0]["id"]
    assert isinstance(first.error, AdminActionError) and refund_id in str(first.error)
    attempt.refresh_from_db()
    assert attempt.resolution_kind == PaymentAttempt.ResolutionKind.OTHER and attempt.resolved_by == other
