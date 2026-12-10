"""Acciones administrativas sobre pagos. Registran decisiones y no crean pedidos; la única que actúa en Stripe es
`refund_paid_attempt`, y lo hace fuera de toda transacción.

Mismo orden de bloqueos que el resto del flujo (Cart -> PaymentAttempt). Solo superusuarios.
"""

import logging
from datetime import timedelta

import stripe
from django.utils import timezone

from . import payment_recovery, stripe_gateway
from .exceptions import AdminActionError
from .models import PaymentAttempt, PaymentIncident
from .payment_incidents import resolve_incident
from .payment_locks import ensure_no_open_transaction, lock_user_attempts, lock_user_cart, payment_transaction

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


def _require_open_paid_attempt(attempt: PaymentAttempt) -> None:
    if (
        attempt.status != PaymentAttempt.Status.PAID_UNFULFILLED
        or attempt.resolution_status != PaymentAttempt.ResolutionStatus.OPEN
    ):
        raise AdminActionError("El intento no es un cobro sin pedido con la resolución abierta.")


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
        _require_open_paid_attempt(attempt)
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


REFUND_CONFIRMED_STATUSES = ("succeeded", "pending")


def refund_paid_attempt(attempt_id: int, note: str, confirmed: bool, actor) -> str:
    """Reembolsa en Stripe el cobro completo de un intento sin pedido y registra la resolución REFUNDED.

    Nunca se registra un reembolso que Stripe no haya confirmado, y nunca se reembolsa dos veces: la clave de
    idempotencia es fija por intento y Stripe no reembolsa más de lo cobrado. Devuelve el id del reembolso.
    """
    _require_superuser(actor)
    note = _require_note(note)
    if not confirmed:
        raise AdminActionError("Debes confirmar el reembolso total del cobro.")
    with payment_transaction():
        attempt = _lock_attempt(attempt_id)
        _require_open_paid_attempt(attempt)
        payment_intent_id = attempt.stripe_payment_intent_id
        if not payment_intent_id:
            raise AdminActionError(
                "El intento no tiene un PaymentIntent asociado: reembolsa desde el panel de Stripe con el de su "
                "incidencia y registra la resolución."
            )
        idempotency_key = f"vetshop-refund-{attempt.public_id}"

    ensure_no_open_transaction("refund_paid_attempt")
    refund = _create_or_find_refund(payment_intent_id, idempotency_key)
    logger.info("Reembolso %s (%s) del intento %s", refund["id"], refund["status"], attempt_id)
    try:
        resolve_paid_attempt(
            attempt_id,
            PaymentAttempt.ResolutionKind.REFUNDED,
            f"{note} [reembolso de Stripe {refund['id']}, estado {refund['status']}]",
            actor,
        )
    except AdminActionError:
        current = PaymentAttempt.objects.get(pk=attempt_id)
        if current.resolution_kind == PaymentAttempt.ResolutionKind.REFUNDED and refund["id"] in current.resolution_note:
            return refund["id"]  # otro administrador registró este mismo reembolso (misma clave de idempotencia)
        # Otra resolución se registró mientras se hablaba con Stripe: el reembolso ya está hecho y no se pierde.
        logger.error("Reembolso %s hecho, pero el intento %s ya tenía otra resolución", refund["id"], attempt_id)
        raise AdminActionError(
            f"Reembolso {refund['id']} hecho en Stripe, pero el intento ya tenía otra resolución registrada: revísalo."
        )
    return refund["id"]


def _create_or_find_refund(payment_intent_id: str, idempotency_key: str):
    try:
        refund = stripe_gateway.create_refund(payment_intent_id, idempotency_key)
    except stripe.InvalidRequestError as exc:
        if getattr(exc, "code", None) != "charge_already_refunded":
            raise AdminActionError(f"Stripe rechazó el reembolso: {exc.user_message or exc.code or 'sin detalle'}.")
        refund = _existing_refund(payment_intent_id)
    except stripe.StripeError:
        raise AdminActionError(
            "No se pudo confirmar el reembolso con Stripe y no se ha registrado nada. Reintenta: la misma clave de "
            "idempotencia impide un segundo reembolso."
        )
    if refund["status"] not in REFUND_CONFIRMED_STATUSES:
        raise AdminActionError(f"El reembolso {refund['id']} está en estado {refund['status']}: no se registra.")
    return refund


def _existing_refund(payment_intent_id: str):
    try:
        refunds = stripe_gateway.list_refunds(payment_intent_id)
    except stripe.StripeError:
        raise AdminActionError("El cobro ya estaba reembolsado, pero no se pudo consultar el reembolso en Stripe.")
    refund = next((r for r in refunds if r["status"] in REFUND_CONFIRMED_STATUSES), None)
    if refund is None:
        raise AdminActionError("Stripe indica que el cobro ya está reembolsado, pero no hay un reembolso confirmado.")
    return refund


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
