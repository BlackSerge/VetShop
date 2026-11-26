"""Outbox transaccional de correos de pedido (entrega at-least-once).

El evento (`OrderNotification`) se crea en la misma transacción que el pedido. El correo se envía
siempre fuera de esa transacción, después de reclamar el evento de forma atómica:

    PENDING --reclamar--> SENDING --SMTP acepta--> SENT
    SENDING --fallo--> PENDING (backoff) | FAILED (intentos agotados)
    SENDING --lease vencido--> se reclama de nuevo (el proceso anterior murió)

Garantía: at-least-once, no exactly-once. Si SMTP acepta el correo y el proceso muere antes de guardar
SENT, el lease vence y el evento se reenvía: puede haber un correo duplicado. A cambio, un correo que
quizá nunca salió no se pierde.

La reclamación usa `SELECT ... FOR UPDATE SKIP LOCKED` (PostgreSQL), así que dos procesos no reclaman el
mismo evento. Solo quien tiene el `lease_token` vigente puede guardar el resultado.
"""

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.mail import get_connection, send_mail
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.html import strip_tags

from . import crash_points, selectors
from .models import OrderNotification

logger = logging.getLogger("pedidos.notifications")

Status = OrderNotification.Status

MAX_ATTEMPTS = 10
BACKOFF_BASE = timedelta(seconds=60)
BACKOFF_MAX = timedelta(hours=6)
# Mayor que el tiempo máximo de una conexión SMTP (SMTP_TIMEOUT_SECONDS), para que un envío en curso
# no pierda el lease.
LEASE_DURATION = timedelta(minutes=2)
SMTP_TIMEOUT_SECONDS = 20
DEFAULT_BATCH_SIZE = 20
MAX_ERROR_LENGTH = 300

_EMAIL_ADDRESS = re.compile(r"[^\s@<>\"',;:()\[\]{}]+@[^\s@<>\"',;:()\[\]{}]+")


class EmailNotAccepted(Exception):
    """El servidor SMTP no aceptó el mensaje."""


@dataclass(frozen=True)
class Claim:
    notification_id: int
    token: uuid.UUID
    order_id: int
    attempt: int


@dataclass
class OutboxResult:
    claimed: int = 0
    sent: int = 0
    retried: int = 0
    failed: int = 0
    lease_lost: int = 0


def enqueue_order_confirmation(order) -> OrderNotification:
    """Debe llamarse dentro de la transacción que crea el pedido. La unicidad la garantiza la base de datos."""
    return OrderNotification.objects.create(order=order, kind=OrderNotification.Kind.ORDER_CONFIRMATION)


def backoff_delay(attempts: int) -> timedelta:
    """Retraso tras el intento número `attempts` (1, 2, 3...): 1, 2, 4... minutos, con tope."""
    return min(BACKOFF_BASE * (2 ** max(attempts - 1, 0)), BACKOFF_MAX)


def sanitize_error(exc: BaseException) -> str:
    """Clase y mensaje de la excepción sin credenciales ni direcciones de correo, acotado y en una línea."""
    text = f"{type(exc).__name__}: {exc}"
    for secret in (getattr(settings, "EMAIL_HOST_PASSWORD", ""), getattr(settings, "EMAIL_HOST_USER", "")):
        if secret:
            text = text.replace(secret, "<REDACTED>")
    text = _EMAIL_ADDRESS.sub("<email>", " ".join(text.split()))
    return text[:MAX_ERROR_LENGTH]


def claim_batch(limit: int = DEFAULT_BATCH_SIZE, now=None, order_id=None) -> list:
    """Reclama de forma atómica hasta `limit` eventos vencidos: PENDING con `next_attempt_at` cumplido o
    SENDING con el lease vencido. Cada intento (también el de un proceso que murió) cuenta: tras
    MAX_ATTEMPTS un lease vencido pasa a FAILED en lugar de reenviarse indefinidamente.
    """
    now = now or timezone.now()
    due = Q(status=Status.PENDING, next_attempt_at__lte=now) | Q(status=Status.SENDING, lease_expires_at__lte=now)
    queryset = OrderNotification.objects.filter(due)
    if order_id is not None:
        queryset = queryset.filter(order_id=order_id)

    claims = []
    with transaction.atomic():
        rows = list(queryset.select_for_update(skip_locked=True).order_by("created_at", "id")[:limit])
        crash_points.crash_point("outbox_after_select")
        for row in rows:
            if row.attempts >= MAX_ATTEMPTS:
                row.status = Status.FAILED
                row.last_error = f"Lease vencido tras {row.attempts} intentos"
                row.lease_token = row.lease_expires_at = None
                row.save(update_fields=["status", "last_error", "lease_token", "lease_expires_at"])
                logger.error("Notificación %s (pedido %s) pasa a FAILED: intentos agotados", row.pk, row.order_id)
                continue
            row.status = Status.SENDING
            row.attempts += 1
            row.last_attempt_at = now
            row.lease_token = uuid.uuid4()
            row.lease_expires_at = now + LEASE_DURATION
            row.save(update_fields=["status", "attempts", "last_attempt_at", "lease_token", "lease_expires_at"])
            claims.append(Claim(row.pk, row.lease_token, row.order_id, row.attempts))
    return claims


def deliver_order_confirmation(order_id: int) -> None:
    """Envía el correo de confirmación. Lanza una excepción si SMTP no lo acepta. Sin transacción abierta."""
    order = selectors.get_order_by_id(order_id)
    html_message = render_to_string("pedidos/email_confirmacion.html", {"order": order, "user": order.user})
    accepted = send_mail(
        f"Confirmación de Pedido #{order.id} - VetShop",
        strip_tags(html_message),
        settings.DEFAULT_FROM_EMAIL,
        [order.email],
        html_message=html_message,
        fail_silently=False,
        connection=get_connection(timeout=SMTP_TIMEOUT_SECONDS),
    )
    if accepted != 1:
        raise EmailNotAccepted("el servidor SMTP no aceptó el mensaje")


def process_claim(claim: Claim, now=None) -> str:
    """Envía fuera de toda transacción y guarda el resultado solo si el lease sigue siendo el de `claim`.

    Devuelve "sent", "retry", "failed" o "lease_lost". Una BaseException (muerte del proceso) deja el
    evento en SENDING: lo recuperará el vencimiento del lease.
    """
    try:
        crash_points.crash_point("outbox_before_send")
        deliver_order_confirmation(claim.order_id)
        crash_points.crash_point("outbox_after_send")
    except Exception as exc:
        return _record_failure(claim, exc, now)
    return _record_success(claim, now)


def _guarded(claim: Claim):
    return OrderNotification.objects.filter(
        pk=claim.notification_id, status=Status.SENDING, lease_token=claim.token
    )


def _record_success(claim: Claim, now) -> str:
    updated = _guarded(claim).update(
        status=Status.SENT, sent_at=now or timezone.now(), last_error="", lease_token=None, lease_expires_at=None
    )
    if not updated:
        # Otro proceso reclamó el evento tras vencer el lease: volverá a enviarlo (at-least-once).
        logger.warning("Notificación %s: el lease ya no era vigente al guardar SENT", claim.notification_id)
        return "lease_lost"
    return "sent"


def _record_failure(claim: Claim, exc: Exception, now) -> str:
    now = now or timezone.now()
    exhausted = claim.attempt >= MAX_ATTEMPTS
    error = sanitize_error(exc)
    updated = _guarded(claim).update(
        status=Status.FAILED if exhausted else Status.PENDING,
        next_attempt_at=now if exhausted else now + backoff_delay(claim.attempt),
        last_error=error,
        lease_token=None,
        lease_expires_at=None,
    )
    if not updated:
        return "lease_lost"
    logger.warning(
        "Notificación %s (pedido %s): intento %s fallido (%s)%s",
        claim.notification_id, claim.order_id, claim.attempt, type(exc).__name__,
        "; intentos agotados" if exhausted else "",
    )
    return "failed" if exhausted else "retry"


def process_outbox(limit: int = DEFAULT_BATCH_SIZE, now=None) -> OutboxResult:
    """Procesa un lote limitado. Un fallo individual no impide procesar el resto. Repetible y concurrente."""
    result = OutboxResult()
    for claim in claim_batch(limit=limit, now=now):
        result.claimed += 1
        outcome = process_claim(claim, now=now)
        if outcome == "sent":
            result.sent += 1
        elif outcome == "retry":
            result.retried += 1
        elif outcome == "failed":
            result.failed += 1
        else:
            result.lease_lost += 1
    return result


def dispatch_for_order(order_id: int) -> None:
    """Intento inmediato tras confirmar el pedido (o al reentregarse su webhook).

    Usa la misma reclamación atómica que el comando: si el evento ya está SENT, en SENDING con lease vigente
    o en espera de backoff, no hace nada. Nunca lanza: el pedido ya está confirmado.
    """
    try:
        for claim in claim_batch(limit=1, order_id=order_id):
            process_claim(claim)
    except Exception:
        logger.exception("No se pudo procesar la notificación del pedido %s", order_id)


def requeue_failed(now=None) -> int:
    """Devuelve a PENDING los eventos FAILED (intervención manual del operador)."""
    return OrderNotification.objects.filter(status=Status.FAILED).update(
        status=Status.PENDING, attempts=0, next_attempt_at=now or timezone.now(), last_error=""
    )
