"""Acciones administrativas sobre pagos: registran decisiones, nunca ejecutan reembolsos ni crean pedidos.

Mismo orden de bloqueos que el resto del flujo (Cart -> PaymentAttempt). Solo superusuarios.
"""

import logging
from datetime import timedelta

from django.utils import timezone

from . import payment_recovery
from .exceptions import AdminActionError
from .models import PaymentAttempt, PaymentIncident
from .payment_incidents import resolve_incident
from .payment_locks import lock_user_attempts, lock_user_cart, payment_transaction

logger = logging.getLogger("pedidos.payments")

ABANDON_AFTER = timedelta(hours=24)
RESOLUTION_KINDS = (
    PaymentAttempt.ResolutionKind.REFUNDED,
    PaymentAttempt.ResolutionKind.FULFILLED_MANUALLY,
    PaymentAttempt.ResolutionKind.OTHER,
)
_PAYMENT_INCIDENT_KINDS = (
    PaymentIncident.Kind.PAID_AFTER_ABANDON,
    PaymentIncident.Kind.PAID_AFTER_CANCEL,
    PaymentIncident.Kind.PAID_AFTER_SUPERSEDED,
    PaymentIncident.Kind.PAID_AFTER_FAILED,
    PaymentIncident.Kind.CANDIDATE_PAID,
    PaymentIncident.Kind.DUPLICATE_PAYMENT_INTENT,
)


def _require_superuser(actor) -> None:
    if actor is None or not (actor.is_active and actor.is_superuser):
        raise AdminActionError("Solo un superusuario puede realizar esta acción.")


def _require_note(note: str) -> str:
    note = (note or "").strip()
    if not note:
        raise AdminActionError("La nota es obligatoria.")
    return note


def _lock_attempt(attempt_id: int) -> PaymentAttempt:
    user_id = PaymentAttempt.objects.values_list("user_id", flat=True).get(pk=attempt_id)
    lock_user_cart(user_id)
    attempts = lock_user_attempts(user_id, extra_ids=[attempt_id])
    return next(a for a in attempts if a.pk == attempt_id)


def _close_group_incident_if_done(user_id: int, note: str, actor) -> None:
    pending = PaymentAttempt.objects.filter(
        user_id=user_id,
        status=PaymentAttempt.Status.PAID_UNFULFILLED,
        resolution_status=PaymentAttempt.ResolutionStatus.OPEN,
    ).exists()
    if pending:
        return
    for group in PaymentIncident.objects.filter(
        user_id=user_id, kind=PaymentIncident.Kind.MULTIPLE_ATTEMPTS_PAID, status=PaymentIncident.Status.OPEN
    ):
        resolve_incident(group, "Todos los cobros del grupo están resueltos.", actor)


def resolve_paid_attempt(attempt_id: int, kind: str, note: str, actor) -> PaymentAttempt:
    """Registra la resolución de un cobro sin pedido ya gestionada fuera (reembolso, pedido manual u otra)."""
    _require_superuser(actor)
    if kind not in RESOLUTION_KINDS:
        raise AdminActionError("Tipo de resolución no válido.")
    note = _require_note(note)
    with payment_transaction():
        attempt = _lock_attempt(attempt_id)
        if (
            attempt.status != PaymentAttempt.Status.PAID_UNFULFILLED
            or attempt.resolution_status != PaymentAttempt.ResolutionStatus.OPEN
        ):
            raise AdminActionError("El intento no es un cobro sin pedido con la resolución abierta.")
        attempt.resolution_status = PaymentAttempt.ResolutionStatus.RESOLVED
        attempt.resolution_kind = kind
        attempt.resolution_note = note
        attempt.resolved_by = actor
        attempt.resolved_at = timezone.now()
        attempt.save()
        for incident in PaymentIncident.objects.filter(
            attempt=attempt, kind__in=_PAYMENT_INCIDENT_KINDS, status=PaymentIncident.Status.OPEN
        ):
            resolve_incident(incident, note, actor)
        _close_group_incident_if_done(attempt.user_id, note, actor)
    return attempt


def declare_abandoned(attempt_id: int, note: str, acknowledged: bool, actor) -> PaymentAttempt:
    """Decisión administrativa excepcional con incertidumbre residual: no es una prueba técnica de que no exista cobro.

    Solo desde RECONCILING, más de 24 h después, y nunca si se conoce un PaymentIntent o ya hubo una
    llamada correcta: entonces el `client_secret` pudo llegar al navegador y hay que cancelar o resolver el cobro.
    """
    _require_superuser(actor)
    note = _require_note(note)
    if not acknowledged:
        raise AdminActionError("Debes confirmar que no está demostrado que el PaymentIntent no exista.")
    with payment_transaction():
        attempt = _lock_attempt(attempt_id)
        if attempt.status != PaymentAttempt.Status.RECONCILING:
            raise AdminActionError("Solo se puede abandonar un intento en RECONCILING.")
        if attempt.stripe_payment_intent_id or attempt.stripe_calls_succeeded:
            raise AdminActionError(
                "El intento tiene un PaymentIntent conocido: pudo entregarse su client_secret. "
                "Cancélalo o registra el cobro; no se puede abandonar."
            )
        if PaymentIncident.objects.filter(
            attempt=attempt, kind=PaymentIncident.Kind.RECONCILE_MULTIPLE_CANDIDATES,
            status=PaymentIncident.Status.OPEN,
        ).exists():
            raise AdminActionError("Hay candidatos sin resolver: resuelve primero esa incidencia.")
        since = attempt.reconciling_since
        if since is None or timezone.now() - since < ABANDON_AFTER:
            raise AdminActionError("El intento debe llevar más de 24 h en RECONCILING.")
        now = timezone.now()
        attempt.status = PaymentAttempt.Status.ABANDONED
        attempt.may_fulfill = False
        attempt.failure_reason = "admin_declared_abandoned"
        attempt.resolution_status = PaymentAttempt.ResolutionStatus.RESOLVED
        attempt.resolution_kind = PaymentAttempt.ResolutionKind.ADMIN_OVERRIDE
        attempt.resolution_note = note
        attempt.uncertainty_acknowledged = True
        attempt.resolved_by = actor
        attempt.resolved_at = now
        attempt.save()
        PaymentIncident.objects.create(
            kind=PaymentIncident.Kind.ADMIN_OVERRIDE_ABANDON,
            user_id=attempt.user_id,
            attempt=attempt,
            status=PaymentIncident.Status.RESOLVED,
            resolution_note=note,
            resolved_by=actor,
            resolved_at=now,
            details={"reconciling_since": since.isoformat(), "uncertainty_acknowledged": True},
        )
        logger.warning("Intento %s declarado abandonado por decisión administrativa (usuario %s)", attempt.public_id, actor.pk)
    return attempt


def resolve_incident_manually(incident_id: int, note: str, actor) -> PaymentIncident:
    _require_superuser(actor)
    note = _require_note(note)
    incident = PaymentIncident.objects.get(pk=incident_id)
    if incident.kind == PaymentIncident.Kind.MULTIPLE_ATTEMPTS_PAID:
        raise AdminActionError("La incidencia de grupo se cierra al resolver todos los cobros.")
    if incident.attempt_id and incident.kind in _PAYMENT_INCIDENT_KINDS and incident.attempt.status == (
        PaymentAttempt.Status.PAID_UNFULFILLED
    ) and incident.attempt.resolution_status == PaymentAttempt.ResolutionStatus.OPEN:
        raise AdminActionError("Resuelve el cobro desde el intento: registra reembolso, pedido manual u otra decisión.")
    with payment_transaction():
        if incident.user_id:
            lock_user_cart(incident.user_id)
        incident = PaymentIncident.objects.select_for_update().get(pk=incident_id)
        if incident.status != PaymentIncident.Status.OPEN:
            raise AdminActionError("La incidencia ya está resuelta.")
        return resolve_incident(incident, note, actor)


def retry_cancellation(attempt_id: int, actor) -> str:
    _require_superuser(actor)
    status = PaymentAttempt.objects.values_list("status", flat=True).get(pk=attempt_id)
    if status not in (PaymentAttempt.Status.CANCELLING, PaymentAttempt.Status.CANCELLING_SUPERSEDED):
        raise AdminActionError("El intento no tiene una cancelación pendiente.")
    return payment_recovery.advance_cancellation(attempt_id)


def reconcile(attempt_id: int, actor) -> str:
    _require_superuser(actor)
    attempt = PaymentAttempt.objects.get(pk=attempt_id)
    if attempt.status == PaymentAttempt.Status.RECONCILING:
        return payment_recovery.reconcile_attempt(attempt_id)
    if attempt.status == PaymentAttempt.Status.ABANDONED and attempt.cancel_on_discovery:
        return payment_recovery.discover_and_cancel(attempt_id)
    raise AdminActionError("El intento no necesita reconciliación.")
