import hmac
import os
import time

from django.conf import settings
from django.db.migrations.recorder import MigrationRecorder
from django.db import connection
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from backend.release import RELEASE

from .freeze import advisory_lock_holders, read_state
from .models import OperationsFreeze


def _last_migrations() -> dict:
    latest = {}
    for app, name in MigrationRecorder(connection).migration_qs.order_by("app", "id").values_list("app", "name"):
        latest[app] = name
    return latest


def _external_calls_summary(holders) -> dict:
    from pedidos.models import ExternalPaymentCall

    open_calls = list(
        ExternalPaymentCall.objects.filter(outcome=ExternalPaymentCall.Outcome.IN_FLIGHT)
        .values("id", "kind", "db_backend_pid", "started_at")
        .order_by("started_at")
    )
    orphaned = None
    if holders is not None:
        holding_pids = {h["pid"] for h in holders if h["granted"]}
        orphaned = [c["id"] for c in open_calls if c["db_backend_pid"] not in holding_pids]
    return {
        "open": len(open_calls),
        "open_ids": [c["id"] for c in open_calls][:50],
        "orphaned_ids": orphaned,
    }


class OpsStatusView(APIView):
    permission_classes = [permissions.IsAdminUser]

    @extend_schema(exclude=True)
    def get(self, request):
        holders = advisory_lock_holders()
        freeze = OperationsFreeze.objects.filter(pk=OperationsFreeze.SINGLETON_ID).first()
        data = {
            "release": RELEASE,
            "render_git_commit": os.environ.get("RENDER_GIT_COMMIT"),
            "render_instance_id": os.environ.get("RENDER_INSTANCE_ID"),
            "server_time": timezone.now().isoformat(),
            "database_vendor": connection.vendor,
            "freeze": {
                "state": read_state(),
                "row_present": freeze is not None,
                "changed_at": freeze.changed_at.isoformat() if freeze and freeze.changed_at else None,
                "changed_by_id": freeze.changed_by_id if freeze else None,
                "reason": freeze.reason if freeze else None,
                "drain_started_at": freeze.drain_started_at.isoformat() if freeze and freeze.drain_started_at else None,
                "drained_at": freeze.drained_at.isoformat() if freeze and freeze.drained_at else None,
            },
            "advisory_lock": {
                "supported": holders is not None,
                "holders": holders,
                "granted_shared": None if holders is None else sum(
                    1 for h in holders if h["granted"] and h["mode"] == "ShareLock"
                ),
            },
            "external_payment_calls": _external_calls_summary(holders),
            "migrations": _last_migrations(),
        }
        response = Response(data)
        response["Cache-Control"] = "no-store"
        return response


MIN_TOKEN_LENGTH = 32
# Gunicorn corta la petición a los 30 s: no se empieza trabajo nuevo pasados estos segundos.
MAINTENANCE_TIME_BUDGET = 10


def _maintenance_token_is_valid(request) -> bool:
    expected = settings.MAINTENANCE_TOKEN or ""
    given = request.headers.get("X-Maintenance-Token", "")
    return len(expected) >= MIN_TOKEN_LENGTH and hmac.compare_digest(given.encode(), expected.encode())


class MaintenanceThrottle(ScopedRateThrottle):
    """Limita solo las llamadas con token válido, con un cupo global.

    Si contara también las del resto, cualquiera podría agotar el cupo (detrás del proxy de Render todos comparten
    IP) y bloquear la llamada legítima. Las de token incorrecto no tocan la base de datos, así que no necesitan límite.
    """

    def allow_request(self, request, view):
        if not _maintenance_token_is_valid(request):
            return True
        return super().allow_request(request, view)

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": "global"}


class MaintenanceView(APIView):
    """Disparador del mantenimiento periódico para un programador externo (GitHub Actions).

    Sin JWT: se autentica con su propio token (`MAINTENANCE_TOKEN`), que no da acceso a nada más. Sin token configurado
    (o con uno corto) el endpoint queda desactivado. Responde 404 con un token incorrecto solo para no dar pistas
    sobre la causa; la protección real es el token, no que la ruta no se vea.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [MaintenanceThrottle]
    throttle_scope = "maintenance"

    @extend_schema(exclude=True)
    def post(self, request):
        from pedidos import maintenance

        if not _maintenance_token_is_valid(request):
            return Response(status=404)
        report = maintenance.run(
            min_age=5, limit=3, outbox_limit=2, deadline=time.monotonic() + MAINTENANCE_TIME_BUDGET
        )
        outbox = report.outbox
        data = {
            "steps": report.steps,
            "outbox": None if outbox is None else {"sent": outbox.sent, "retried": outbox.retried, "failed": outbox.failed},
            "errors": report.errors,
            "out_of_time": report.out_of_time,
        }
        response = Response(data, status=500 if report.errors else 200)
        response["Cache-Control"] = "no-store"
        return response
