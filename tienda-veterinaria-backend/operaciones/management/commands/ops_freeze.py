import json

from django.core.management.base import BaseCommand, CommandError

from operaciones.exceptions import InvalidFreezeTransition
from operaciones.freeze import FreezeService, advisory_lock_holders, read_state


class Command(BaseCommand):
    help = "Consulta o cambia la congelación de operaciones: status | begin | complete | off"

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["status", "begin", "complete", "off"])
        parser.add_argument("--reason", default="", help="Motivo (begin/off)")
        parser.add_argument("--timeout", type=float, default=120.0, help="Segundos de espera del drenaje (complete)")

    def handle(self, *args, action, reason, timeout, **options):
        if action == "status":
            self.stdout.write(json.dumps({"state": read_state(), "holders": advisory_lock_holders()}, default=str))
            return
        if action == "begin":
            obj = FreezeService.begin(reason=reason or "ops_freeze begin")
            self.stdout.write(f"Estado: {obj.state}")
            return
        if action == "off":
            obj = FreezeService.unfreeze(reason=reason or "ops_freeze off")
            self.stdout.write(f"Estado: {obj.state}")
            return
        try:
            result = FreezeService.complete(timeout=timeout)
        except InvalidFreezeTransition as exc:
            raise CommandError(str(exc))
        if not result.frozen:
            raise CommandError(f"Sigue en {result.state}: {result.message}. Cerrojo en poder de: {result.holders}")
        self.stdout.write(f"Estado: {result.state} ({result.message})")
