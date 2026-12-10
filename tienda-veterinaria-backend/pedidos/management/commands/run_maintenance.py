import logging
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from pedidos import notifications, payment_recovery
from pedidos.models import PaymentAttempt

Status = PaymentAttempt.Status
logger = logging.getLogger("pedidos.payments")


class Command(BaseCommand):
    help = (
        "Mantenimiento periódico: confirma con Stripe las cancelaciones pendientes, reconcilia los intentos sin "
        "PaymentIntent conocido, busca los abandonados cuyo pedido ya se generó por otro intento, procesa la Outbox de "
        "correos y borra los tokens JWT caducados. Es repetible y seguro si coincide con peticiones de usuarios u otra "
        "ejecución: cada intento se bloquea y revalida antes de cambiar. Pensado para ejecutarse cada pocos minutos."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--min-age", type=int, default=5,
            help="Minutos sin cambios antes de tocar un intento (por defecto %(default)s): no compite con peticiones en curso",
        )
        parser.add_argument(
            "--limit", type=int, default=20, help="Máximo de intentos por tipo en cada ejecución (por defecto %(default)s)",
        )

    def handle(self, *args, min_age, limit, **options):
        if min_age < 0 or limit < 1:
            raise CommandError("--min-age no puede ser negativo y --limit debe ser al menos 1")
        cutoff = timezone.now() - timedelta(minutes=min_age)
        self.errors = 0

        stuck = PaymentAttempt.objects.order_by("id")
        self._run(
            "Cancelaciones", payment_recovery.advance_cancellation,
            stuck.filter(status__in=(Status.CANCELLING, Status.CANCELLING_SUPERSEDED), updated_at__lte=cutoff), limit,
        )
        self._run(
            "Reconciliaciones", payment_recovery.reconcile_attempt,
            stuck.filter(status=Status.RECONCILING, reconciling_since__lte=cutoff), limit,
        )
        self._run(
            "Búsquedas de abandonados", payment_recovery.discover_and_cancel,
            stuck.filter(status=Status.ABANDONED, cancel_on_discovery=True, updated_at__lte=cutoff), limit,
        )

        result = notifications.process_outbox(limit=notifications.DEFAULT_BATCH_SIZE)
        self.stdout.write(
            f"Outbox: reclamadas={result.claimed} enviadas={result.sent} reintentos={result.retried} "
            f"fallidas={result.failed} lease_perdido={result.lease_lost}"
        )
        call_command("flushexpiredtokens", stdout=self.stdout)

        if self.errors:
            # Código de salida distinto de 0 para que el programador lo muestre como fallo.
            raise CommandError(f"{self.errors} intento(s) con error inesperado; ver el log")

    def _run(self, label, action, queryset, limit):
        outcomes = {}
        for attempt_id in queryset.values_list("id", flat=True)[:limit]:
            try:
                outcome = action(attempt_id)
            except Exception:
                self.errors += 1
                outcome = "error"
                self.stderr.write(f"{label}: error inesperado en el intento {attempt_id}")
                logger.exception("Mantenimiento: %s del intento %s", label, attempt_id)
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
        summary = ", ".join(f"{k}={v}" for k, v in sorted(outcomes.items())) or "ninguno"
        self.stdout.write(f"{label}: {summary}")
