from django.core.management.base import BaseCommand, CommandError

from pedidos import maintenance

LABELS = {"cancelaciones": "Cancelaciones", "reconciliaciones": "Reconciliaciones", "abandonados": "Búsquedas de abandonados"}


class Command(BaseCommand):
    help = (
        "Mantenimiento periódico: confirma con Stripe las cancelaciones pendientes, reconcilia los intentos sin "
        "PaymentIntent conocido, busca los abandonados cuyo pedido ya se generó por otro intento, procesa la Outbox de "
        "correos y borra los tokens JWT caducados. Es repetible y seguro si coincide con peticiones de usuarios u otra "
        "ejecución: cada intento se bloquea y revalida antes de cambiar."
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
        report = maintenance.run(min_age=min_age, limit=limit)
        for name, outcomes in report.steps.items():
            summary = ", ".join(f"{k}={v}" for k, v in sorted(outcomes.items())) or "ninguno"
            self.stdout.write(f"{LABELS[name]}: {summary}")
        o = report.outbox
        self.stdout.write(
            f"Outbox: reclamadas={o.claimed} enviadas={o.sent} reintentos={o.retried} "
            f"fallidas={o.failed} lease_perdido={o.lease_lost}"
        )
        if report.errors:
            # Código de salida distinto de 0 para que el programador lo muestre como fallo.
            raise CommandError(f"{report.errors} intento(s) con error inesperado; ver el log")
