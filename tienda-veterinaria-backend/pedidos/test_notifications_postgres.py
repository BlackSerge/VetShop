"""A-01: reclamación, leases y concurrencia de la Outbox en PostgreSQL real.

Solo se ejecuta con la excepción estricta de conftest.py:
    VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 VETSHOP_CONCURRENCY_DB_URL=... \
    pytest --ds=backend.settings.pg_concurrency -m postgres

Usa la infraestructura determinista de A-09: pause_at, Worker y la espera real a bloqueos.
"""

from datetime import timedelta
from io import StringIO

import pytest
from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from pedidos import notifications
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import Order, OrderNotification
from pedidos.notifications import LEASE_DURATION, claim_batch
from pedidos.test_notifications import pending
from pedidos.test_payments_postgres import api, no_errors, paid_attempt, parallel  # noqa: F401
from pedidos.test_support import InspectingEmailBackend, Worker, make_product, make_user, pause_at

pytestmark = [pytest.mark.postgres, pytest.mark.django_db(transaction=True)]

Status = OrderNotification.Status


def lock_waiters() -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
            "AND wait_event_type = 'Lock' AND pid <> pg_backend_pid()"
        )
        return cursor.fetchone()[0]


def claimed_ids(claims):
    return {claim.notification_id for claim in claims}


# ---------------------------------------------------------------------------
# Reclamación atómica: SKIP LOCKED
# ---------------------------------------------------------------------------


def test_claim_uses_for_update_skip_locked():
    pending()
    with CaptureQueriesContext(connection) as queries:
        claim_batch(limit=1)
    selects = [q["sql"] for q in queries.captured_queries if "ordernotification" in q["sql"] and q["sql"].lstrip().upper().startswith("SELECT")]
    assert any("FOR UPDATE SKIP LOCKED" in sql for sql in selects)


def test_a_concurrent_worker_skips_locked_rows_instead_of_waiting(monkeypatch):
    created = [pending() for _ in range(3)]
    holding_rows = pause_at(monkeypatch, "outbox_after_select")
    first = Worker(lambda: claim_batch(limit=2))
    holding_rows.wait_reached()  # el primero ya seleccionó y bloqueó 2 filas y tiene su transacción abierta
    second = Worker(lambda: claim_batch(limit=5))
    second.join(10)  # no debe esperar al primero
    assert second.done and second.error is None and lock_waiters() == 0
    assert len(second.result) == 1  # solo la fila que el primero no tiene bloqueada
    holding_rows.release()
    first.join()
    assert first.error is None
    assert len(first.result) == 2 and not claimed_ids(first.result) & claimed_ids(second.result)
    assert claimed_ids(first.result) | claimed_ids(second.result) == {n.pk for n in created}
    assert set(OrderNotification.objects.values_list("status", "attempts")) == {(Status.SENDING, 1)}


def test_two_workers_never_claim_the_same_event_in_ordinary_operation(monkeypatch):
    notification = pending()
    holding_rows = pause_at(monkeypatch, "outbox_after_select")
    first = Worker(lambda: claim_batch(limit=1))
    holding_rows.wait_reached()
    second = Worker(lambda: claim_batch(limit=1))
    second.join(10)
    assert second.done and second.result == []
    holding_rows.release()
    first.join()
    assert claimed_ids(first.result) == {notification.pk}
    assert claim_batch(limit=1) == []  # ya está SENDING con lease vigente


def test_parallel_workers_claim_every_event_exactly_once():
    created = {pending().pk for _ in range(40)}
    seen = []
    for _ in range(10):  # SKIP LOCKED puede dejar filas para la siguiente ronda; ninguna se reclama dos veces
        rounds = parallel(*[lambda: claim_batch(limit=10) for _ in range(4)])
        no_errors(rounds)
        seen += [claim.notification_id for claims in rounds for claim in claims]
        if len(seen) >= 40:
            break
    assert sorted(seen) == sorted(created)
    assert set(OrderNotification.objects.values_list("attempts", flat=True)) == {1}


# ---------------------------------------------------------------------------
# Lease
# ---------------------------------------------------------------------------


def test_expired_lease_is_recovered_by_a_later_process():
    notification = pending()
    now = timezone.now()
    first = claim_batch(now=now)
    assert claimed_ids(first) == {notification.pk}
    assert claim_batch(now=now + LEASE_DURATION - timedelta(seconds=1)) == []  # lease vigente
    second = claim_batch(now=now + LEASE_DURATION)  # el proceso anterior murió: se recupera
    assert claimed_ids(second) == {notification.pk} and second[0].attempt == 2 and second[0].token != first[0].token


def test_a_process_death_during_sending_leaves_a_recoverable_lease(monkeypatch):
    from pedidos import crash_points

    class ProcessDeath(BaseException):
        pass

    notification = pending()

    def fire(name):
        if name == "outbox_before_send":
            raise ProcessDeath(name)

    monkeypatch.setattr(crash_points, "crash_point", fire)
    worker = Worker(lambda: notifications.process_outbox())
    worker.join()
    assert isinstance(worker.error, ProcessDeath)
    monkeypatch.undo()
    notification.refresh_from_db()
    assert notification.status == Status.SENDING and notification.lease_token and mail.outbox == []
    result = notifications.process_outbox(now=timezone.now() + LEASE_DURATION)
    assert result.sent == 1
    notification.refresh_from_db()
    assert (notification.status, notification.attempts) == (Status.SENT, 2) and len(mail.outbox) == 1


# ---------------------------------------------------------------------------
# Integración con el webhook
# ---------------------------------------------------------------------------


def test_a_replayed_webhook_while_the_email_is_being_sent_does_not_send_again(api, monkeypatch):
    user = make_user("outbox_replay")
    attempt, paid = paid_attempt(api, user, make_product("P", price="10.00", stock=10), quantity=2)
    sending = pause_at(monkeypatch, "outbox_before_send")
    first = Worker(lambda: process_payment_succeeded(paid))
    sending.wait_reached()  # reclamado (SENDING con lease), sin transacción abierta y antes de enviar
    notification = OrderNotification.objects.get()
    assert notification.status == Status.SENDING and Order.objects.count() == 1
    second = Worker(lambda: process_payment_succeeded(paid))
    second.join(10)  # la reentrega no espera ni envía
    assert second.done and second.error is None and lock_waiters() == 0
    assert mail.outbox == [] and OrderNotification.objects.count() == 1
    sending.release()
    first.join()
    assert first.error is None
    notification.refresh_from_db()
    assert (notification.status, notification.attempts) == (Status.SENT, 1) and len(mail.outbox) == 1


def test_two_simultaneous_webhooks_create_one_event_and_send_one_email(api):
    user = make_user("outbox_parallel")
    attempt, paid = paid_attempt(api, user, make_product("P", price="10.00", stock=10), quantity=2)
    results = parallel(lambda: process_payment_succeeded(paid), lambda: process_payment_succeeded(paid))
    no_errors(results)
    notification = OrderNotification.objects.get()
    assert Order.objects.count() == 1 and (notification.status, notification.attempts) == (Status.SENT, 1)
    assert len(mail.outbox) == 1


def test_smtp_is_called_outside_any_transaction(api, settings):
    settings.EMAIL_BACKEND = "pedidos.test_support.InspectingEmailBackend"
    InspectingEmailBackend.inspections = []
    user = make_user("outbox_tx")
    attempt, paid = paid_attempt(api, user, make_product("P", price="10.00", stock=10), quantity=2)
    process_payment_succeeded(paid)
    assert InspectingEmailBackend.inspections == [{"in_atomic": False, "xid_locks": 0}]  # sin transacción con XID abierta


def test_the_command_also_sends_outside_any_transaction(settings):
    settings.EMAIL_BACKEND = "pedidos.test_support.InspectingEmailBackend"
    InspectingEmailBackend.inspections = []
    pending()
    call_command("process_order_notifications", stdout=StringIO())
    assert InspectingEmailBackend.inspections == [{"in_atomic": False, "xid_locks": 0}]


def test_the_command_run_by_two_processes_at_once_sends_each_email_once():
    created = [pending(f"dest{i}@example.invalid") for i in range(6)]

    def run():
        call_command("process_order_notifications", "--limit", "6", stdout=StringIO())

    no_errors(parallel(run, run))
    assert set(OrderNotification.objects.values_list("status", "attempts")) == {(Status.SENT, 1)}
    assert sorted(m.to[0] for m in mail.outbox) == sorted(f"dest{i}@example.invalid" for i in range(6))
    assert len(created) == 6


# ---------------------------------------------------------------------------
# Restricciones en PostgreSQL
# ---------------------------------------------------------------------------


def test_database_constraints_on_postgres():
    notification = pending()
    with pytest.raises(IntegrityError), transaction.atomic():
        notifications.enqueue_order_confirmation(notification.order)
    for changes in (
        {"status": Status.SENDING},
        {"status": Status.SENT},
        {"status": Status.PENDING, "lease_expires_at": timezone.now()},
        {"status": "BOGUS"},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            OrderNotification.objects.filter(pk=notification.pk).update(**changes)
