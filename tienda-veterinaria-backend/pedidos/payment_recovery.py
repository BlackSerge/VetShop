"""Cancelación y reconciliación de intentos con Stripe (solo pruebas positivas).

Cancelaciones, consultas y listados no crean cobros: no pasan por el cerrojo de congelación.
Ninguna llamada a Stripe se hace con bloqueos activos; el estado final se guarda después en una
transacción nueva con el orden Cart -> PaymentAttempt.
"""

import logging
from datetime import timedelta

import stripe

from . import crash_points, stripe_gateway
from .models import PaymentAttempt, PaymentIncident
from .payment_incidents import open_incident, resolve_incident
from .payment_locks import ensure_no_open_transaction, lock_user_attempts, lock_user_cart, payment_transaction

logger = logging.getLogger("pedidos.payments")

CANCELLED = "cancelled"
PAID = "paid"
UNRESOLVED = "unresolved"

PAYABLE_STATUSES = ("requires_payment_method", "requires_confirmation", "requires_action")

RECONCILE_WINDOW_BEFORE = timedelta(minutes=5)
RECONCILE_WINDOW_AFTER = timedelta(minutes=60)
# Las llamadas `list` son secuenciales (timeout de 8 s cada una): 2 páginas de 100 caben de sobra en los 30 s de
# Gunicorn. Si queda más, la búsqueda es incompleta y abre una incidencia en lugar de concluir nada.
RECONCILE_MAX_PAGES = 2

_CANCELLABLE_FROM = (
    PaymentAttempt.Status.CREATING,
    PaymentAttempt.Status.PENDING,
    PaymentAttempt.Status.RECONCILING,
    PaymentAttempt.Status.CANCELLING,
    PaymentAttempt.Status.CANCELLING_SUPERSEDED,
    PaymentAttempt.Status.ABANDONED,
)


def process_succeeded(payment_intent):
    from .fulfillment import process_payment_succeeded

    return process_payment_succeeded(payment_intent)


def _lock_one(attempt_id: int):
    """Cart -> PaymentAttempt del intento (más los demás sin terminar, por id ascendente)."""
    user_id = PaymentAttempt.objects.values_list("user_id", flat=True).get(pk=attempt_id)
    lock_user_cart(user_id)
    attempts = lock_user_attempts(user_id, extra_ids=[attempt_id])
    return next(a for a in attempts if a.pk == attempt_id)


def mark_cancelled(attempt_id: int) -> None:
    """CANCELLED solo con la confirmación de Stripe (`status == "canceled"`) ya comprobada por quien llama."""
    with payment_transaction():
        attempt = _lock_one(attempt_id)
        if attempt.status in _CANCELLABLE_FROM:
            attempt.status = PaymentAttempt.Status.CANCELLED
            attempt.may_fulfill = False
            attempt.save(update_fields=["status", "may_fulfill", "updated_at"])
        for incident in PaymentIncident.objects.filter(
            attempt=attempt, kind=PaymentIncident.Kind.CANCEL_UNCONFIRMED, status=PaymentIncident.Status.OPEN
        ):
            resolve_incident(incident, "Cancelación confirmada por Stripe (automático).")


def record_unexpected_status(attempt_id: int, remote) -> None:
    with payment_transaction():
        attempt = _lock_one(attempt_id)
        open_incident(
            PaymentIncident.Kind.UNEXPECTED_PI_STATUS,
            attempt=attempt,
            payment_intent_id=remote["id"],
            amount_cents=remote.get("amount"),
            currency=remote.get("currency") or "",
            details={"remote_status": remote.get("status")},
        )


def _record_cancel_unconfirmed(attempt_id: int, remote_status) -> None:
    with payment_transaction():
        attempt = _lock_one(attempt_id)
        if attempt.status not in (PaymentAttempt.Status.CANCELLING, PaymentAttempt.Status.CANCELLING_SUPERSEDED):
            return
        open_incident(
            PaymentIncident.Kind.CANCEL_UNCONFIRMED,
            attempt=attempt,
            payment_intent_id=attempt.stripe_payment_intent_id,
            amount_cents=attempt.amount_cents,
            currency=attempt.currency,
            details={"remote_status": remote_status},
            reopen=True,
        )


def advance_cancellation(attempt_id: int) -> str:
    """Intenta confirmar la cancelación de un intento CANCELLING / CANCELLING_SUPERSEDED.

    CANCELLED: Stripe confirmó `canceled`. PAID: resultó cobrado y se procesó. UNRESOLVED: sin certeza.
    """
    ensure_no_open_transaction("advance_cancellation")
    attempt = PaymentAttempt.objects.filter(pk=attempt_id).first()
    if attempt is None:
        return CANCELLED
    if attempt.status not in (PaymentAttempt.Status.CANCELLING, PaymentAttempt.Status.CANCELLING_SUPERSEDED):
        if attempt.status == PaymentAttempt.Status.CANCELLED:
            return CANCELLED
        if attempt.status in (PaymentAttempt.Status.COMPLETED, PaymentAttempt.Status.PAID_UNFULFILLED):
            return PAID
        return UNRESOLVED
    if not attempt.stripe_payment_intent_id:
        return UNRESOLVED

    pi_id = attempt.stripe_payment_intent_id
    try:
        remote = stripe_gateway.cancel_payment_intent(pi_id)
    except stripe.StripeError:
        remote = _retrieve_or_none(pi_id)
    except Exception:
        logger.exception("Cancelación del PaymentIntent del intento %s: error inesperado", attempt.public_id)
        remote = None
    if remote is None:
        _record_cancel_unconfirmed(attempt_id, None)
        return UNRESOLVED
    return _apply_remote_status(attempt_id, remote)


def _retrieve_or_none(pi_id: str):
    try:
        return stripe_gateway.retrieve_payment_intent(pi_id)
    except Exception as exc:
        logger.warning("No se pudo consultar el PaymentIntent tras una cancelación ambigua: %s", type(exc).__name__)
        return None


def _apply_remote_status(attempt_id: int, remote) -> str:
    status = remote["status"]
    if status == "canceled":
        crash_points.crash_point("after_cancel_before_save")
        mark_cancelled(attempt_id)
        return CANCELLED
    if status == "succeeded":
        process_succeeded(remote)
        return PAID
    if status == "processing" or status in PAYABLE_STATUSES:
        _record_cancel_unconfirmed(attempt_id, status)
    else:
        record_unexpected_status(attempt_id, remote)
    return UNRESOLVED


def _search_window(attempt: PaymentAttempt):
    first = attempt.stripe_first_call_at or attempt.created_at
    last = attempt.stripe_last_call_at or first
    return int((first - RECONCILE_WINDOW_BEFORE).timestamp()), int((last + RECONCILE_WINDOW_AFTER).timestamp())


def _list_candidates(attempt: PaymentAttempt):
    """(candidatos, búsqueda incompleta). Lanza si Stripe falla: sin lista no hay ninguna conclusión."""
    created_gte, created_lte = _search_window(attempt)
    candidates, starting_after, pages = [], None, 0
    while True:
        page = stripe_gateway.list_payment_intents(created_gte, created_lte, starting_after)
        pages += 1
        for intent in page["data"]:
            if (intent.get("metadata") or {}).get("payment_attempt") == str(attempt.public_id):
                candidates.append(intent)
        if not page["has_more"]:
            return candidates, False
        if pages >= RECONCILE_MAX_PAGES:
            return candidates, True
        starting_after = page["data"][-1]["id"]


def reconcile_attempt(attempt_id: int) -> str:
    """Busca el PaymentIntent de un intento RECONCILING. Devuelve el estado resultante.

    Solo la prueba positiva (un único candidato coherente) cambia el estado. Importe distinto,
    varios candidatos o búsqueda incompleta abren una incidencia y el intento sigue RECONCILING.
    """
    ensure_no_open_transaction("reconcile_attempt")
    attempt = PaymentAttempt.objects.get(pk=attempt_id)
    if attempt.status != PaymentAttempt.Status.RECONCILING:
        return attempt.status
    try:
        candidates, incomplete = _list_candidates(attempt)
    except Exception as exc:
        logger.warning("Reconciliación del intento %s: el listado falló (%s)", attempt.public_id, type(exc).__name__)
        return attempt.status
    crash_points.crash_point("reconcile_after_list")

    paid_intent = None
    with payment_transaction():
        attempt = _lock_one(attempt_id)
        if attempt.status != PaymentAttempt.Status.RECONCILING:
            return attempt.status
        Kind = PaymentIncident.Kind
        if incomplete:
            open_incident(Kind.RECONCILE_INCOMPLETE_SEARCH, attempt=attempt, details={"pages": RECONCILE_MAX_PAGES})
        elif len(candidates) > 1:
            open_incident(
                Kind.RECONCILE_MULTIPLE_CANDIDATES,
                attempt=attempt,
                details={"candidates": sorted(c["id"] for c in candidates)},
            )
        elif len(candidates) == 1:
            intent = candidates[0]
            if intent["amount"] != attempt.amount_cents or intent["currency"] != attempt.currency:
                open_incident(
                    Kind.RECONCILE_AMOUNT_MISMATCH,
                    attempt=attempt,
                    payment_intent_id=intent["id"],
                    amount_cents=intent["amount"],
                    currency=intent["currency"],
                )
            else:
                paid_intent = _adopt_candidate(attempt, intent)
    if paid_intent is not None:
        process_succeeded(paid_intent)
    return PaymentAttempt.objects.values_list("status", flat=True).get(pk=attempt_id)


def _adopt_candidate(attempt: PaymentAttempt, intent):
    """Aplica la tabla de estados de Stripe al candidato encontrado. Devuelve el PaymentIntent si hay que procesar un cobro."""
    status = intent["status"]
    if status == "succeeded":
        return intent
    if status in PAYABLE_STATUSES or status == "processing":
        attempt.stripe_payment_intent_id = intent["id"]
        attempt.status = PaymentAttempt.Status.PENDING
        attempt.reconciling_since = None
        attempt.save(update_fields=["stripe_payment_intent_id", "status", "reconciling_since", "updated_at"])
    elif status == "canceled":
        attempt.stripe_payment_intent_id = intent["id"]
        attempt.status = PaymentAttempt.Status.CANCELLED
        attempt.may_fulfill = False
        attempt.save(update_fields=["stripe_payment_intent_id", "status", "may_fulfill", "updated_at"])
    else:
        open_incident(
            PaymentIncident.Kind.UNEXPECTED_PI_STATUS,
            attempt=attempt,
            payment_intent_id=intent["id"],
            amount_cents=intent["amount"],
            currency=intent["currency"],
            details={"remote_status": status},
        )
    return None


def _awaits_discovery(attempt: PaymentAttempt) -> bool:
    return attempt.status == PaymentAttempt.Status.ABANDONED and attempt.cancel_on_discovery


def discover_and_cancel(attempt_id: int) -> str:
    """ABANDONED con `cancel_on_discovery` (otro intento ya generó el pedido): busca su PaymentIntent.

    Solo un único candidato coherente se adopta: el intento pasa a CANCELLING_SUPERSEDED, como un hermano con id
    conocido, y `advance_cancellation` lo cancela con confirmación de Stripe o registra su cobro sin otro pedido.
    Sin prueba positiva no cambia nada; la ambigüedad abre una incidencia (no bloquea: el usuario ya tiene su pedido).
    """
    ensure_no_open_transaction("discover_and_cancel")
    attempt = PaymentAttempt.objects.get(pk=attempt_id)
    if not _awaits_discovery(attempt):
        return attempt.status
    try:
        candidates, incomplete = _list_candidates(attempt)
    except Exception as exc:
        logger.warning("Búsqueda del intento %s abandonado: el listado falló (%s)", attempt.public_id, type(exc).__name__)
        return attempt.status

    with payment_transaction():
        attempt = _lock_one(attempt_id)
        if not _awaits_discovery(attempt):
            return attempt.status
        Kind = PaymentIncident.Kind
        if incomplete:
            open_incident(Kind.RECONCILE_INCOMPLETE_SEARCH, attempt=attempt, details={"pages": RECONCILE_MAX_PAGES})
            return attempt.status
        if not candidates:
            return attempt.status
        if len(candidates) > 1:
            open_incident(
                Kind.RECONCILE_MULTIPLE_CANDIDATES, attempt=attempt,
                details={"candidates": sorted(c["id"] for c in candidates)},
            )
            return attempt.status
        intent = candidates[0]
        if intent["amount"] != attempt.amount_cents or intent["currency"] != attempt.currency:
            open_incident(
                Kind.RECONCILE_AMOUNT_MISMATCH, attempt=attempt, payment_intent_id=intent["id"],
                amount_cents=intent["amount"], currency=intent["currency"],
            )
            return attempt.status
        attempt.stripe_payment_intent_id = intent["id"]
        attempt.status = PaymentAttempt.Status.CANCELLING_SUPERSEDED
        attempt.cancel_on_discovery = False
        attempt.cancel_requested_reason = "order_completed"
        attempt.save(
            update_fields=["stripe_payment_intent_id", "status", "cancel_on_discovery", "cancel_requested_reason", "updated_at"]
        )
    advance_cancellation(attempt_id)
    return PaymentAttempt.objects.values_list("status", flat=True).get(pk=attempt_id)
