"""Mantenimiento periódico: avanza los intentos de pago atascados, procesa la Outbox y borra tokens caducados.

Lo usan el comando `run_maintenance` y el endpoint protegido de operaciones. Cada paso reutiliza servicios que
bloquean y revalidan el intento antes de cambiarlo, así que es seguro repetirlo o que coincida con peticiones.
"""

import logging
import time
from dataclasses import dataclass, field
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from . import notifications, payment_recovery
from .models import PaymentAttempt

# Segundos que deben quedar antes del plazo para empezar la Outbox: un SMTP lento puede tardar varios.
OUTBOX_RESERVE = 5

logger = logging.getLogger("pedidos.payments")
Status = PaymentAttempt.Status


@dataclass
class MaintenanceReport:
    steps: dict = field(default_factory=dict)
    outbox: notifications.OutboxResult = None
    errors: int = 0
    out_of_time: bool = False


def run(min_age: int = 5, limit: int = 20, outbox_limit: int = notifications.DEFAULT_BATCH_SIZE,
        deadline: float = None) -> MaintenanceReport:
    """`deadline` (time.monotonic) evita empezar trabajo nuevo cuando ya no cabe: lo usa la petición web."""
    report = MaintenanceReport()
    cutoff = timezone.now() - timedelta(minutes=min_age)
    stuck = PaymentAttempt.objects.order_by("id")
    steps = (
        ("cancelaciones", payment_recovery.advance_cancellation,
         stuck.filter(status__in=(Status.CANCELLING, Status.CANCELLING_SUPERSEDED), updated_at__lte=cutoff)),
        ("reconciliaciones", payment_recovery.reconcile_attempt,
         stuck.filter(status=Status.RECONCILING, reconciling_since__lte=cutoff)),
        ("abandonados", payment_recovery.discover_and_cancel,
         stuck.filter(status=Status.ABANDONED, cancel_on_discovery=True, updated_at__lte=cutoff)),
    )
    for name, action, queryset in steps:
        outcomes = report.steps.setdefault(name, {})
        for attempt_id in queryset.values_list("id", flat=True)[:limit]:
            if _expired(deadline):
                report.out_of_time = True
                break
            try:
                outcome = action(attempt_id)
            except Exception:
                report.errors += 1
                outcome = "error"
                logger.exception("Mantenimiento: %s del intento %s", name, attempt_id)
            outcomes[outcome] = outcomes.get(outcome, 0) + 1

    if _expired(deadline, reserve=OUTBOX_RESERVE):
        report.out_of_time = True
    else:
        report.outbox = notifications.process_outbox(limit=outbox_limit)
    call_command("flushexpiredtokens", stdout=StringIO())
    return report


def _expired(deadline, reserve: float = 0) -> bool:
    return deadline is not None and time.monotonic() >= deadline - reserve
