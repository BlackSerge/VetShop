import os

from django.db.migrations.recorder import MigrationRecorder
from django.db import connection
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import permissions
from rest_framework.response import Response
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
    """Estado operativo para staff: versión, congelación, drenaje y migraciones."""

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
