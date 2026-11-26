"""A-01: Outbox transaccional de correos de pedido (lógica y restricciones en SQLite).

Las reclamaciones concurrentes y los bloqueos se prueban en PostgreSQL en
pedidos/test_notifications_postgres.py: SQLite no tiene SKIP LOCKED ni bloqueos de fila.
"""

import ast
import itertools
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

import pedidos
from pedidos import crash_points, fulfillment, notifications
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import Order, OrderItem, OrderNotification
from pedidos.notifications import LEASE_DURATION, backoff_delay, claim_batch, process_claim, process_outbox
from pedidos.services import OrderService
from pedidos.test_fulfillment import api, cart, product, start_payment, user, webhook  # noqa: F401
from pedidos.test_support import make_product, make_user

Status = OrderNotification.Status
# Un día por delante del reloj real: los eventos recién creados (next_attempt_at = ahora) ya están vencidos.
NOW = timezone.now().replace(microsecond=0) + timedelta(days=1)
FAILING = "pedidos.test_support.FailingEmailBackend"
SELECTIVE = "pedidos.test_support.SelectiveFailingEmailBackend"
LOCMEM = "django.core.mail.backends.locmem.EmailBackend"
_counter = itertools.count(1)


class ProcessDeath(BaseException):
    """Imita la muerte del proceso: no la captura ningún `except Exception`."""


def die_at(monkeypatch, point):
    def fire(name):
        if name == point:
            raise ProcessDeath(name)

    monkeypatch.setattr(crash_points, "crash_point", fire)


def make_order(email="comprador@example.invalid"):
    n = next(_counter)
    owner = make_user(f"notif{n}")
    item = make_product(f"Prod{n}", sku=f"SKU-N{n}")
    order = Order.objects.create(
        user=owner, full_name="Ana Pérez", email=email, address="Calle 1", city="La Habana",
        postal_code="10400", total=Decimal("20.00"), status="PAID",
    )
    OrderItem.objects.create(order=order, product=item, price=Decimal("10.00"), quantity=2)
    return order


def pending(email="comprador@example.invalid"):
    return notifications.enqueue_order_confirmation(make_order(email))


def reload(notification):
    notification.refresh_from_db()
    return notification


# ---------------------------------------------------------------------------
# Persistencia y atomicidad
# ---------------------------------------------------------------------------


def test_order_and_pending_notification_are_created_together(api, settings, user, cart, monkeypatch):
    monkeypatch.setattr(notifications, "dispatch_for_order", lambda order_id: None)  # solo se observa la creación
    _, intent = start_payment(api, user)
    assert webhook(settings, api.succeed(intent["id"])).status_code == 200
    order = Order.objects.get()
    notification = OrderNotification.objects.get()
    assert notification.order == order and notification.kind == OrderNotification.Kind.ORDER_CONFIRMATION
    assert (notification.status, notification.attempts, notification.sent_at) == (Status.PENDING, 0, None)
    assert notification.lease_token is None and notification.last_error == ""


def test_notification_is_rolled_back_with_the_order(api, settings, user, cart, monkeypatch):
    _, intent = start_payment(api, user)
    paid = api.succeed(intent["id"])

    def boom(*args, **kwargs):
        raise RuntimeError("fallo después de crear el pedido y su evento")

    monkeypatch.setattr(fulfillment, "_subtract_from_cart", boom)
    with pytest.raises(RuntimeError):
        process_payment_succeeded(paid)
    assert not Order.objects.exists() and not OrderNotification.objects.exists()


def test_notification_does_not_exist_if_the_creating_transaction_rolls_back():
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            make_order_with_event = pending()
            assert OrderNotification.objects.filter(pk=make_order_with_event.pk).exists()
            raise RuntimeError("se revierte")
    assert not OrderNotification.objects.exists() and not Order.objects.exists()


def test_database_rejects_a_second_notification_of_the_same_kind_for_an_order():
    notification = pending()
    with pytest.raises(IntegrityError), transaction.atomic():
        notifications.enqueue_order_confirmation(notification.order)
    assert OrderNotification.objects.count() == 1


def test_replayed_webhook_sends_the_confirmation_once(api, settings, user, cart, mailoutbox):
    _, intent = start_payment(api, user)
    paid = api.succeed(intent["id"])
    for _ in range(3):
        assert webhook(settings, paid).status_code == 200
    notification = OrderNotification.objects.get()
    assert (notification.status, notification.attempts) == (Status.SENT, 1)
    assert len(mailoutbox) == 1 and Order.objects.count() == 1


def test_smtp_failure_does_not_affect_the_paid_order(api, settings, user, cart):
    settings.EMAIL_BACKEND = FAILING
    _, intent = start_payment(api, user)
    assert webhook(settings, api.succeed(intent["id"])).status_code == 200
    order = Order.objects.get()
    notification = OrderNotification.objects.get()
    assert order.status == "PAID"
    assert (notification.status, notification.attempts, notification.sent_at) == (Status.PENDING, 1, None)
    assert notification.last_error.startswith("SMTPRecipientsRefused")
    assert "<email>" in notification.last_error
    assert "buyer@example.invalid" not in notification.last_error
    assert settings.EMAIL_HOST_PASSWORD not in notification.last_error


def test_replayed_webhook_respects_the_backoff_and_retries_once_due(api, settings, user, cart, mailoutbox):
    settings.EMAIL_BACKEND = FAILING
    _, intent = start_payment(api, user)
    paid = api.succeed(intent["id"])
    webhook(settings, paid)
    notification = OrderNotification.objects.get()
    assert notification.attempts == 1
    webhook(settings, paid)  # reentrega dentro del backoff: no se vuelve a intentar
    assert reload(notification).attempts == 1 and notification.status == Status.PENDING

    settings.EMAIL_BACKEND = LOCMEM
    OrderNotification.objects.filter(pk=notification.pk).update(next_attempt_at=NOW - timedelta(days=1))
    webhook(settings, paid)  # reentrega con el reintento vencido: se envía por la misma reclamación atómica
    assert (reload(notification).status, notification.attempts) == (Status.SENT, 2)
    assert len(mailoutbox) == 1


def test_dispatch_never_raises_after_the_order_is_confirmed(monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("base de datos no disponible")

    monkeypatch.setattr(notifications, "claim_batch", boom)
    assert notifications.dispatch_for_order(1) is None


# ---------------------------------------------------------------------------
# Procesamiento
# ---------------------------------------------------------------------------


def test_pending_notification_is_sent_with_the_existing_content(mailoutbox):
    notification = pending("ana@example.invalid")
    result = process_outbox(now=NOW)
    assert (result.claimed, result.sent, result.retried, result.failed) == (1, 1, 0, 0)
    reload(notification)
    assert (notification.status, notification.attempts, notification.sent_at) == (Status.SENT, 1, NOW)
    assert notification.lease_token is None and notification.lease_expires_at is None and notification.last_error == ""
    message = mailoutbox[0]
    assert message.subject == f"Confirmación de Pedido #{notification.order_id} - VetShop"
    assert message.to == ["ana@example.invalid"]
    assert message.from_email == notifications.settings.DEFAULT_FROM_EMAIL
    assert "¡Gracias por tu compra!" in message.alternatives[0][0] and message.body


def test_smtp_error_is_recorded_and_a_retry_is_scheduled(settings, mailoutbox):
    settings.EMAIL_BACKEND = FAILING
    notification = pending()
    result = process_outbox(now=NOW)
    assert (result.claimed, result.sent, result.retried) == (1, 0, 1)
    reload(notification)
    assert notification.status == Status.PENDING and notification.sent_at is None and mailoutbox == []
    assert notification.attempts == 1 and notification.last_attempt_at == NOW
    assert notification.next_attempt_at == NOW + timedelta(seconds=60)
    assert notification.lease_token is None and notification.lease_expires_at is None
    assert notification.last_error.startswith("SMTPRecipientsRefused")


def test_backoff_is_respected_and_doubles(settings):
    settings.EMAIL_BACKEND = FAILING
    notification = pending()
    process_outbox(now=NOW)
    assert process_outbox(now=NOW + timedelta(seconds=59)).claimed == 0  # aún en espera
    retry_time = NOW + timedelta(seconds=60)
    assert process_outbox(now=retry_time).retried == 1
    reload(notification)
    assert notification.attempts == 2 and notification.next_attempt_at == retry_time + timedelta(seconds=120)


@pytest.mark.parametrize(
    "attempts, seconds",
    [(1, 60), (2, 120), (3, 240), (8, 7680), (9, 15360), (10, 21600), (30, 21600)],
)
def test_backoff_delay_doubles_up_to_the_cap(attempts, seconds):
    assert backoff_delay(attempts) == timedelta(seconds=seconds)  # tope de 6 horas


def test_exhausted_attempts_end_in_failed_and_can_be_requeued(settings, monkeypatch):
    settings.EMAIL_BACKEND = FAILING
    monkeypatch.setattr(notifications, "MAX_ATTEMPTS", 3)
    notification = pending()
    moment = NOW
    for expected in ("retried", "retried", "failed"):
        result = process_outbox(now=moment)
        assert getattr(result, expected) == 1
        moment += timedelta(days=1)
    reload(notification)
    assert notification.status == Status.FAILED and notification.attempts == 3 and notification.last_error
    assert process_outbox(now=moment).claimed == 0  # una notificación FAILED no se vuelve a reclamar
    assert notifications.requeue_failed(now=moment) == 1
    reload(notification)
    assert (notification.status, notification.attempts, notification.last_error) == (Status.PENDING, 0, "")


def test_batches_are_limited_and_oldest_first():
    created = [pending() for _ in range(5)]
    result = process_outbox(limit=2, now=NOW)
    assert (result.claimed, result.sent) == (2, 2)
    statuses = [reload(n).status for n in created]
    assert statuses == [Status.SENT, Status.SENT, Status.PENDING, Status.PENDING, Status.PENDING]
    assert [n.attempts for n in created] == [1, 1, 0, 0, 0]


def test_one_failing_notification_does_not_block_the_others(settings, mailoutbox):
    settings.EMAIL_BACKEND = SELECTIVE
    good_1, bad, good_2 = pending("ok1@example.invalid"), pending("bad@example.invalid"), pending("ok2@example.invalid")
    result = process_outbox(now=NOW)
    assert (result.claimed, result.sent, result.retried) == (3, 2, 1)
    assert [reload(n).status for n in (good_1, bad, good_2)] == [Status.SENT, Status.PENDING, Status.SENT]
    assert sorted(m.to[0] for m in mailoutbox) == ["ok1@example.invalid", "ok2@example.invalid"]


# ---------------------------------------------------------------------------
# Lease y recuperación
# ---------------------------------------------------------------------------


def test_an_active_lease_is_not_claimable_until_it_expires():
    notification = pending()
    first = claim_batch(now=NOW)
    assert len(first) == 1 and reload(notification).status == Status.SENDING
    assert claim_batch(now=NOW + LEASE_DURATION - timedelta(seconds=1)) == []
    second = claim_batch(now=NOW + LEASE_DURATION)
    assert len(second) == 1 and second[0].attempt == 2 and second[0].token != first[0].token


def test_a_process_that_dies_before_sending_does_not_block_the_notification_forever(monkeypatch, mailoutbox):
    notification = pending()
    die_at(monkeypatch, "outbox_before_send")
    with pytest.raises(ProcessDeath):
        process_outbox(now=NOW)
    monkeypatch.undo()
    reload(notification)
    assert notification.status == Status.SENDING and notification.lease_token and mailoutbox == []
    assert process_outbox(now=NOW + timedelta(minutes=1)).claimed == 0  # el lease sigue vigente
    result = process_outbox(now=NOW + LEASE_DURATION)
    assert (result.claimed, result.sent) == (1, 1)
    assert (reload(notification).status, notification.attempts) == (Status.SENT, 2) and len(mailoutbox) == 1


def test_smtp_accepted_but_sent_not_saved_is_resent_after_the_lease_expires(monkeypatch, mailoutbox):
    """At-least-once: el correo duplicado es la contrapartida de no perder uno que quizá no salió."""
    notification = pending()
    die_at(monkeypatch, "outbox_after_send")
    with pytest.raises(ProcessDeath):
        process_outbox(now=NOW)
    monkeypatch.undo()
    assert reload(notification).status == Status.SENDING and len(mailoutbox) == 1
    assert process_outbox(now=NOW + LEASE_DURATION).sent == 1
    assert reload(notification).status == Status.SENT and len(mailoutbox) == 2
    assert mailoutbox[0].subject == mailoutbox[1].subject and mailoutbox[0].to == mailoutbox[1].to


def test_a_worker_that_lost_its_lease_cannot_overwrite_the_new_owner(mailoutbox):
    notification = pending()
    stale = claim_batch(now=NOW)[0]
    current = claim_batch(now=NOW + LEASE_DURATION)[0]
    assert process_claim(stale, now=NOW + LEASE_DURATION) == "lease_lost"  # el correo salió, pero no pisa el estado
    assert reload(notification).status == Status.SENDING and notification.lease_token == current.token
    assert process_claim(current, now=NOW + LEASE_DURATION) == "sent"
    assert reload(notification).status == Status.SENT and len(mailoutbox) == 2


def test_an_expired_lease_after_exhausting_the_attempts_ends_in_failed(monkeypatch, mailoutbox):
    monkeypatch.setattr(notifications, "MAX_ATTEMPTS", 2)
    notification = pending()
    claim_batch(now=NOW)
    claim_batch(now=NOW + LEASE_DURATION)  # segundo intento, también sin terminar
    assert claim_batch(now=NOW + 2 * LEASE_DURATION) == []
    reload(notification)
    assert notification.status == Status.FAILED and "Lease vencido" in notification.last_error
    assert notification.lease_token is None and mailoutbox == []


@pytest.mark.parametrize(
    "changes",
    [
        {"status": Status.SENDING},  # SENDING sin lease
        {"status": Status.SENT},  # SENT sin fecha de envío
        {"status": Status.PENDING, "lease_expires_at": NOW},  # PENDING con lease
        {"status": Status.PENDING, "sent_at": NOW},  # PENDING con fecha de envío
        {"status": "BOGUS"},
    ],
)
def test_database_enforces_state_coherence(changes):
    notification = pending()
    with pytest.raises(IntegrityError), transaction.atomic():
        OrderNotification.objects.filter(pk=notification.pk).update(**changes)


# ---------------------------------------------------------------------------
# Comando de gestión
# ---------------------------------------------------------------------------


def run_command(*args):
    out = StringIO()
    call_command("process_order_notifications", *args, stdout=out)
    return out.getvalue()


def test_command_processes_a_batch_and_is_repeatable(mailoutbox):
    notifications_ = [pending() for _ in range(3)]
    assert "reclamadas=2 enviadas=2" in run_command("--limit", "2")
    assert "reclamadas=1 enviadas=1" in run_command()
    assert "reclamadas=0 enviadas=0" in run_command()  # repetirlo no cambia nada
    assert all(reload(n).status == Status.SENT and n.attempts == 1 for n in notifications_) and len(mailoutbox) == 3


def test_command_validates_the_limit_and_can_requeue_failed(settings):
    with pytest.raises(CommandError):
        run_command("--limit", "0")
    notification = pending()
    OrderNotification.objects.filter(pk=notification.pk).update(status=Status.FAILED, attempts=10, last_error="x")
    output = run_command("--requeue-failed")
    assert "devueltos a PENDING: 1" in output and "enviadas=1" in output
    assert reload(notification).status == Status.SENT


# ---------------------------------------------------------------------------
# No queda ninguna ruta antigua ni una creación fuera de la transacción del pedido
# ---------------------------------------------------------------------------

_MAIL_CALLS = {"send_mail", "send_mass_mail", "EmailMessage", "EmailMultiAlternatives", "mail_admins", "mail_managers"}


def _called_names(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            names.add(func.id if isinstance(func, ast.Name) else getattr(func, "attr", ""))
    return names


def test_only_the_outbox_sends_order_emails():
    package = Path(pedidos.__file__).parent
    senders = {
        path.name
        for path in package.glob("*.py")
        if not path.name.startswith("test_") and _called_names(ast.parse(path.read_text(encoding="utf-8"))) & _MAIL_CALLS
    }
    assert senders == {"notifications.py"}
    assert not hasattr(OrderService, "send_order_confirmation_email")


def test_the_event_is_created_inside_the_same_transaction_block_as_the_order():
    source = Path(fulfillment.__file__).read_text(encoding="utf-8")
    function = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == "_fulfill")
    blocks = [
        n for n in ast.walk(function)
        if isinstance(n, ast.With)
        and any(isinstance(i.context_expr, ast.Call) and ast.unparse(i.context_expr.func) == "transaction.atomic" for i in n.items)
    ]
    assert len(blocks) == 1
    inside = {ast.unparse(n.func) for n in ast.walk(blocks[0]) if isinstance(n, ast.Call)}
    assert {"_create_order", "notifications.enqueue_order_confirmation"} <= inside
    outside_orders = [
        n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call) and ast.unparse(n.func) == "Order.objects.create"
    ]
    assert len(outside_orders) == 1  # el único punto de creación de pedidos
