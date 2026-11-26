import json

from django.core.management.base import BaseCommand, CommandError

from operaciones.exceptions import FreezeLockTimeout, FreezeRowMissing, InvalidFreezeTransition
from operaciones.freeze import ROW_LOCK_TIMEOUT, FreezeService, advisory_lock_holders, read_state
from operaciones.models import OperationsFreeze


class Command(BaseCommand):
    help = "Consulta o cambia la congelación de operaciones: status | begin | complete | off | repair"

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["status", "begin", "complete", "off", "repair"])
        parser.add_argument("--reason", default="", help="Motivo (begin/off/repair)")
        parser.add_argument(
            "--timeout", type=float, default=120.0, help="Segundos de espera del drenaje (complete/repair)"
        )
        parser.add_argument(
            "--lock-timeout", type=float, default=ROW_LOCK_TIMEOUT,
            help="Segundos de espera por la fila de congelación (begin/off)",
        )

    def handle(self, *args, action, reason, timeout, lock_timeout, **options):
        if action == "status":
            row_present = OperationsFreeze.objects.filter(pk=OperationsFreeze.SINGLETON_ID).exists()
            self.stdout.write(json.dumps(
                {"state": read_state(), "row_present": row_present, "holders": advisory_lock_holders()}, default=str
            ))
            return
        try:
            if action == "begin":
                obj = FreezeService.begin(reason=reason or "ops_freeze begin", lock_timeout=lock_timeout)
                self.stdout.write(f"Estado: {obj.state}")
            elif action == "off":
                obj = FreezeService.unfreeze(reason=reason or "ops_freeze off", lock_timeout=lock_timeout)
                self.stdout.write(f"Estado: {obj.state}")
            elif action == "complete":
                result = FreezeService.complete(timeout=timeout)
                if not result.frozen:
                    raise CommandError(
                        f"Sigue en {result.state}: {result.message}. Cerrojo en poder de: {result.holders}"
                    )
                self.stdout.write(f"Estado: {result.state} ({result.message})")
            else:
                self._repair(reason, timeout)
        except (InvalidFreezeTransition, FreezeLockTimeout, FreezeRowMissing) as exc:
            raise CommandError(str(exc))

    def _repair(self, reason, timeout):
        result = FreezeService.repair(reason=reason or "ops_freeze repair", timeout=timeout)
        if result.created:
            self.stdout.write(
                f"Fila de congelación recreada en {result.state}. Para reanudar: `ops_freeze off`."
            )
        elif result.state is not None:
            self.stdout.write(f"La fila de congelación existe (estado {result.state}): no se modifica.")
        else:
            raise CommandError(
                f"{result.message}. Cerrojo en poder de: {result.holders}. Repite `ops_freeze repair`."
            )
