from django.core.management.base import BaseCommand, CommandError

from pedidos import notifications


class Command(BaseCommand):
    help = (
        "Procesa un lote de la Outbox de correos de pedido: recupera leases vencidos, reclama los eventos "
        "pendientes de forma atómica y los envía. Es repetible y seguro si varios procesos lo ejecutan a la "
        "vez. Necesita una ejecución periódica externa para garantizar los reintentos."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit", type=int, default=notifications.DEFAULT_BATCH_SIZE,
            help="Máximo de eventos por ejecución (por defecto %(default)s)",
        )
        parser.add_argument(
            "--requeue-failed", action="store_true",
            help="Antes de procesar, devuelve a PENDING los eventos FAILED (intentos agotados)",
        )

    def handle(self, *args, limit, requeue_failed, **options):
        if limit < 1:
            raise CommandError("--limit debe ser al menos 1")
        if requeue_failed:
            self.stdout.write(f"Eventos FAILED devueltos a PENDING: {notifications.requeue_failed()}")
        result = notifications.process_outbox(limit=limit)
        self.stdout.write(
            f"Outbox: reclamadas={result.claimed} enviadas={result.sent} "
            f"reintentos={result.retried} fallidas={result.failed} lease_perdido={result.lease_lost}"
        )
