"""Creación segura de PaymentIntents a partir de una instantánea persistente.

Orden de bloqueos: Cart -> PaymentAttempt (id ascendente) -> Producto. Ninguna llamada a
Stripe se hace con bloqueos activos: la instantánea se confirma antes, `stripe_calls_started`
se confirma antes de cada petición HTTP, y el `client_secret` solo se devuelve después de
guardar el id del PaymentIntent.
"""

import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import stripe
from django.db import IntegrityError, OperationalError
from django.db.models import Q
from django.utils import timezone

from carrito.models import Cart, CartItem
from operaciones.exceptions import OperationsFrozenError
from operaciones.freeze import State as FreezeState, read_state as read_freeze_state

from . import crash_points, payment_recovery, stripe_gateway
from .exceptions import (
    CartEmptyError,
    CartNotFoundError,
    InsufficientStockError,
    InvalidPaymentAmountError,
    PaymentAlreadyCompletedError,
    PaymentBlockedError,
    PaymentBusyError,
    PaymentFlowError,
    PaymentUnexpectedError,
    ProductNotAvailableError,
    StripeRequestRejectedError,
    StripeUnavailableError,
)
from .external_calls import classify_stripe_exception, external_payment_call
from .models import ExternalPaymentCall, PaymentAttempt, PaymentAttemptItem, PaymentIncident
from .payment_locks import (
    is_lock_error,
    lock_user_attempts,
    lock_user_cart,
    payment_transaction,
    set_local_lock_timeout,
    translate_lock_errors,
)

logger = logging.getLogger("pedidos.payments")

CURRENCY = "usd"
MIN_AMOUNT_CENTS = 50
# Stripe conserva las claves de idempotencia al menos 24 h desde que recibe la primera petición,
# que ocurre después de `stripe_first_call_at`: la hora de margen cubre la diferencia de reloj.
IDEMPOTENCY_WINDOW = timedelta(hours=23)
MAX_PLAN_ROUNDS = 4
# Una llamada `create` dura como mucho el tiempo de espera de Stripe (8 s). Un ticket abierto más reciente
# que esto pertenece a otra petición en curso (se espera su resultado); uno más antiguo es de un proceso muerto.
IN_FLIGHT_GRACE = timedelta(seconds=15)
IN_FLIGHT_WAIT_SECONDS = 10.0
IN_FLIGHT_POLL_SECONDS = 0.2
CENT = Decimal("0.01")

# Un cobro (o un estado que lo exige revisar) sin resolver bloquea nuevos pagos.
_CHARGE_BLOCKING_KINDS = tuple(
    kind for kind in PaymentIncident.BLOCKING_KINDS if kind != PaymentIncident.Kind.CANCEL_UNCONFIRMED
)


@dataclass(frozen=True)
class SnapshotLine:
    product_id: int
    name: str
    sku: str
    regular_price: Decimal
    unit_price: Decimal
    quantity: int
    line_total: Decimal


@dataclass(frozen=True)
class Snapshot:
    lines: tuple
    total: Decimal
    amount_cents: int
    signature: str


@dataclass(frozen=True)
class _Plan:
    action: str  # create | reuse | cancel | reconcile | reject
    attempt_id: int
    # False: se retoma un intento cuya instantánea no se comparó con el carrito actual. Su secreto no se entrega
    # sin volver a decidir (firma igual → reutilizar; distinta → cancelar).
    fresh: bool = True
    error: Exception = None  # reject: error del carrito actual, que se lanza tras confirmar la transacción


class SkipStripeCall(Exception):
    """El estado del intento cambió entre la decisión y la llamada: no se llama a Stripe."""


class _CallInFlightElsewhere(SkipStripeCall):
    """Otra petición tiene una llamada `create` de este intento en curso."""


def _money(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def compute_signature(lines, currency: str, amount_cents: int) -> str:
    """SHA-256 de una representación canónica: no depende del producto ni de datos que puedan cambiar."""
    payload = {
        "items": [
            [line.product_id, line.quantity, f"{line.unit_price:.2f}"]
            for line in sorted(lines, key=lambda line: line.product_id)
        ],
        "currency": currency,
        "amount_cents": amount_cents,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def attempt_signature(attempt: PaymentAttempt) -> str:
    """Firma recalculada desde las líneas persistidas, para comprobar que la instantánea no se alteró."""
    lines = [
        SnapshotLine(
            item.product_id_snapshot, item.product_name, item.sku, item.regular_price,
            item.unit_price, item.quantity, item.line_total,
        )
        for item in attempt.items.all()
    ]
    return compute_signature(lines, attempt.currency, attempt.amount_cents)


def build_snapshot(cart: Cart) -> Snapshot:
    """Precios y total recalculados en el servidor. Requiere el bloqueo del Cart tomado."""
    items = list(
        CartItem.objects.filter(cart=cart, quantity__gt=0).select_related("product").order_by("product_id")
    )
    if not items:
        raise CartEmptyError()
    lines = []
    for item in items:
        product = item.product
        if not product.is_active:
            raise ProductNotAvailableError(product.nombre)
        if item.quantity > product.stock:
            raise InsufficientStockError(product.nombre)
        unit_price = _money(product.get_precio_actual)
        if item.price != unit_price:
            item.price = unit_price
            item.save(update_fields=["price"])
        lines.append(
            SnapshotLine(
                product.pk, product.nombre, product.sku, _money(product.precio), unit_price,
                item.quantity, _money(unit_price * item.quantity),
            )
        )
    total = sum((line.line_total for line in lines), Decimal("0.00"))
    amount_cents = int((total * 100).to_integral_value(rounding=ROUND_HALF_UP))
    if amount_cents < MIN_AMOUNT_CENTS:
        raise InvalidPaymentAmountError()
    return Snapshot(tuple(lines), total, amount_cents, compute_signature(lines, CURRENCY, amount_cents))


def _persist_attempt(user_id: int, cart: Cart, snapshot: Snapshot) -> PaymentAttempt:
    try:
        attempt = PaymentAttempt.objects.create(
            user_id=user_id,
            cart=cart,
            amount_cents=snapshot.amount_cents,
            currency=CURRENCY,
            total=snapshot.total,
            items_signature=snapshot.signature,
            status=PaymentAttempt.Status.CREATING,
            may_fulfill=True,
        )
    except IntegrityError as exc:
        raise PaymentBusyError() from exc
    PaymentAttemptItem.objects.bulk_create(
        PaymentAttemptItem(
            attempt=attempt,
            product_id=line.product_id,
            product_id_snapshot=line.product_id,
            product_name=line.name,
            sku=line.sku,
            regular_price=line.regular_price,
            unit_price=line.unit_price,
            quantity=line.quantity,
            line_total=line.line_total,
        )
        for line in snapshot.lines
    )
    return attempt


def _check_cart_ownership(user_id: int, cart_id) -> None:
    """El carrito siempre sale de `request.user`: un `cart_id` ajeno responde 404 sin tocar Stripe."""
    if cart_id in (None, ""):
        return
    try:
        if isinstance(cart_id, bool):
            raise ValueError
        requested = int(cart_id)
    except (TypeError, ValueError):
        raise CartNotFoundError(user_id)
    if not Cart.objects.filter(pk=requested, user_id=user_id).exists():
        raise CartNotFoundError(user_id)


def _plan(user_id: int) -> _Plan:
    with payment_transaction():
        cart = lock_user_cart(user_id)
        attempts = lock_user_attempts(user_id)
        _raise_if_charge_unresolved(user_id, attempts)

        active = next((a for a in attempts if a.status in PaymentAttempt.ACTIVE_STATUSES), None)
        if active is None:
            superseded = next((a for a in attempts if a.status == PaymentAttempt.Status.CANCELLING_SUPERSEDED), None)
            if superseded is not None:
                return _Plan("cancel", superseded.pk)
            attempt = _persist_attempt(user_id, cart, build_snapshot(cart))
            return _Plan("create", attempt.pk)

        if active.status == PaymentAttempt.Status.CREATING:
            if active.stripe_calls_started:
                # Stripe pudo recibir la llamada: misma clave y mismos parámetros, nunca un segundo PaymentIntent.
                return _Plan("create", active.pk, fresh=False)
            return _plan_uncalled(user_id, cart, active)
        if active.status == PaymentAttempt.Status.RECONCILING:
            return _Plan("reconcile", active.pk)
        if active.status == PaymentAttempt.Status.CANCELLING:
            return _Plan("cancel", active.pk)

        try:
            current = build_snapshot(cart)
        except (PaymentFlowError, CartEmptyError, InsufficientStockError):
            # Carrito vacío, sin stock o con productos no disponibles: el PaymentIntent no debe seguir cobrable.
            # Tras confirmar la cancelación, la siguiente ronda devuelve el error del carrito.
            current = None
        if current is not None and current.signature == active.items_signature and active.stripe_payment_intent_id:
            return _Plan("reuse", active.pk)
        active.status = PaymentAttempt.Status.CANCELLING
        active.cancel_requested_reason = "content_changed" if current is not None else "cart_not_viable"
        active.save(update_fields=["status", "cancel_requested_reason", "updated_at"])
        return _Plan("cancel", active.pk)


def _plan_uncalled(user_id: int, cart: Cart, attempt: PaymentAttempt) -> _Plan:
    """CREATING sin llamadas a Stripe: solo se retoma si su instantánea sigue coincidiendo con el carrito.

    `stripe_calls_started` se confirma antes de cada petición HTTP, así que con 0 Stripe no recibió nada y el
    intento se puede descartar sin riesgo de cobro. Requiere el bloqueo Cart → intentos.
    """
    try:
        current = build_snapshot(cart)
    except (PaymentFlowError, CartEmptyError, InsufficientStockError) as exc:
        _discard_uncalled(attempt)
        return _Plan("reject", attempt.pk, error=exc)
    if current.signature == attempt.items_signature:
        return _Plan("create", attempt.pk)
    _discard_uncalled(attempt)  # antes de crear el nuevo: un solo intento cumplible por usuario
    return _Plan("create", _persist_attempt(user_id, cart, current).pk)


def _discard_uncalled(attempt: PaymentAttempt) -> None:
    attempt.status = PaymentAttempt.Status.FAILED
    attempt.may_fulfill = False
    attempt.failure_reason = "superseded_before_call"
    attempt.save(update_fields=["status", "may_fulfill", "failure_reason", "updated_at"])


def _raise_if_charge_unresolved(user_id: int, attempts) -> None:
    for attempt in attempts:
        if (
            attempt.status == PaymentAttempt.Status.PAID_UNFULFILLED
            and attempt.resolution_status == PaymentAttempt.ResolutionStatus.OPEN
        ):
            raise PaymentBlockedError()
    open_incidents = PaymentIncident.objects.filter(status=PaymentIncident.Status.OPEN).filter(
        Q(user_id=user_id) | Q(attempt__user_id=user_id)
    )
    if open_incidents.filter(kind__in=_CHARGE_BLOCKING_KINDS).exists():
        raise PaymentBlockedError()


def create_payment_intent(user_id: int, cart_id=None) -> str:
    """Devuelve el `client_secret` del PaymentIntent del carrito del usuario."""
    state = read_freeze_state()
    if state != FreezeState.OFF:
        raise OperationsFrozenError(state)
    _check_cart_ownership(user_id, cart_id)

    for _ in range(MAX_PLAN_ROUNDS):
        plan = _plan(user_id)
        if plan.action == "create":
            crash_points.crash_point("after_attempt_persisted")
            secret = _create_in_stripe(plan.attempt_id)
            if secret is not None and plan.fresh:
                return secret
        elif plan.action == "reject":
            raise plan.error
        elif plan.action == "reuse":
            secret = _client_secret_for_pending(plan.attempt_id)
            if secret is not None:
                return secret
        elif plan.action == "cancel":
            outcome = payment_recovery.advance_cancellation(plan.attempt_id)
            if outcome == payment_recovery.PAID:
                raise PaymentAlreadyCompletedError()
            if outcome == payment_recovery.UNRESOLVED:
                raise PaymentBlockedError("Hay un pago anterior cuya cancelación no está confirmada.")
        elif plan.action == "reconcile":
            if payment_recovery.reconcile_attempt(plan.attempt_id) == PaymentAttempt.Status.RECONCILING:
                raise PaymentBlockedError("Estamos verificando un pago anterior. Reintenta más tarde.")
    raise PaymentBlockedError()


def _lock_attempt(attempt_id: int) -> PaymentAttempt:
    """Cart -> PaymentAttempt. Debe llamarse dentro de una transacción."""
    user_id = PaymentAttempt.objects.values_list("user_id", flat=True).get(pk=attempt_id)
    lock_user_cart(user_id)
    return PaymentAttempt.objects.select_for_update().get(pk=attempt_id)


def _prepare_call(attempt_id: int) -> str:
    """go | reconciling | replan. Pasa a RECONCILING sin llamar a `create` una vez superada la ventana de 23 h."""
    with payment_transaction():
        attempt = _lock_attempt(attempt_id)
        if attempt.status != PaymentAttempt.Status.CREATING or attempt.stripe_payment_intent_id:
            return "replan"
        now = timezone.now()
        if attempt.stripe_first_call_at and now - attempt.stripe_first_call_at >= IDEMPOTENCY_WINDOW:
            attempt.status = PaymentAttempt.Status.RECONCILING
            attempt.reconciling_since = now
            attempt.save(update_fields=["status", "reconciling_since", "updated_at"])
            return "reconciling"
        return "go"


def _live_call_in_flight(attempt_id: int, excluding_ticket_id=None) -> bool:
    tickets = ExternalPaymentCall.objects.filter(
        attempt_id=attempt_id,
        outcome=ExternalPaymentCall.Outcome.IN_FLIGHT,
        started_at__gte=timezone.now() - IN_FLIGHT_GRACE,
    )
    if excluding_ticket_id is not None:
        tickets = tickets.exclude(pk=excluding_ticket_id)
    return tickets.exists()


def _record_call_started(attempt_id: int, call: ExternalPaymentCall) -> None:
    """Dentro de la transacción que inserta el ticket: se confirma antes de la petición HTTP."""
    set_local_lock_timeout()
    attempt = _lock_attempt(attempt_id)
    now = timezone.now()
    if attempt.status != PaymentAttempt.Status.CREATING or attempt.stripe_payment_intent_id:
        raise SkipStripeCall()
    if attempt.stripe_first_call_at and now - attempt.stripe_first_call_at >= IDEMPOTENCY_WINDOW:
        raise SkipStripeCall()
    if _live_call_in_flight(attempt_id, excluding_ticket_id=call.pk):
        raise _CallInFlightElsewhere()
    attempt.stripe_calls_started += 1
    attempt.stripe_first_call_at = attempt.stripe_first_call_at or now
    attempt.stripe_last_call_at = now
    attempt.save(update_fields=["stripe_calls_started", "stripe_first_call_at", "stripe_last_call_at", "updated_at"])


def _record_call_failed(attempt_id: int, exc: Exception) -> None:
    rejected = classify_stripe_exception(exc) == ExternalPaymentCall.Outcome.REJECTED_PRE_EXECUTION
    with payment_transaction():
        attempt = _lock_attempt(attempt_id)
        if rejected:
            attempt.stripe_calls_rejected_pre_execution += 1
        else:
            attempt.stripe_calls_indeterminate += 1
        if attempt.status == PaymentAttempt.Status.CREATING:
            if rejected and attempt.stripe_outcome_certain_absent:
                attempt.status = PaymentAttempt.Status.FAILED
                attempt.may_fulfill = False
                attempt.failure_reason = (
                    "stripe_invalid_request" if isinstance(exc, stripe.InvalidRequestError) else "stripe_config_error"
                )
            elif type(exc) is stripe.APIError and attempt.stripe_calls_started >= 2:
                # Un 500 de Stripe queda guardado con la clave: repetirla devuelve el mismo 500.
                attempt.status = PaymentAttempt.Status.RECONCILING
                attempt.reconciling_since = timezone.now()
        attempt.save()


def _store_payment_intent(attempt_id: int, intent) -> str:
    with payment_transaction():
        attempt = _lock_attempt(attempt_id)
        attempt.stripe_calls_succeeded += 1
        if attempt.stripe_payment_intent_id is None:
            attempt.stripe_payment_intent_id = intent.id
        elif attempt.stripe_payment_intent_id != intent.id:
            logger.critical("Intento %s: Stripe devolvió otro PaymentIntent (%s) con la misma clave", attempt.public_id, intent.id)
        if attempt.status in (PaymentAttempt.Status.CREATING, PaymentAttempt.Status.RECONCILING):
            attempt.status = PaymentAttempt.Status.PENDING
            attempt.reconciling_since = None
        attempt.save()
        deliverable = (
            attempt.status == PaymentAttempt.Status.PENDING and attempt.stripe_payment_intent_id == intent.id
        )
    if not deliverable:
        raise PaymentBlockedError("El pago cambió de estado mientras se creaba. Reintenta.")
    return intent.client_secret


def _create_in_stripe(attempt_id: int):
    """`client_secret`, o None si hay que volver a decidir (el estado cambió)."""
    with translate_lock_errors():
        prepared = _prepare_call(attempt_id)
    if prepared != "go":
        return None
    attempt = PaymentAttempt.objects.get(pk=attempt_id)
    try:
        with external_payment_call(
            user_id=attempt.user_id,
            cart_id=attempt.cart_id,
            attempt_id=attempt.pk,
            on_start=lambda call: _record_call_started(attempt.pk, call),
        ) as call:
            crash_points.crash_point("after_call_started")
            try:
                intent = stripe_gateway.create_payment_intent(attempt)
            except Exception as exc:
                _record_failure_safely(attempt.pk, exc)
                raise
            call.mark_succeeded(intent.id)
            crash_points.crash_point("after_stripe_create")
            secret = _store_payment_intent(attempt.pk, intent)
            crash_points.crash_point("after_payment_intent_saved")
            return secret
    except (OperationsFrozenError, PaymentFlowError):
        raise
    except _CallInFlightElsewhere:
        _wait_for_call_in_flight(attempt.pk)
        return None
    except SkipStripeCall:
        raise PaymentBusyError()
    except stripe.IdempotencyError as exc:
        logger.critical("Intento %s: clave de idempotencia rechazada por Stripe", attempt.public_id)
        raise PaymentBusyError() from exc
    except stripe.InvalidRequestError as exc:
        raise StripeRequestRejectedError() from exc
    except stripe.StripeError as exc:
        raise StripeUnavailableError() from exc
    except OperationalError as exc:
        if is_lock_error(exc):
            raise PaymentBusyError() from exc
        logger.exception("Intento %s: error de base de datos al crear el PaymentIntent", attempt.public_id)
        raise PaymentUnexpectedError() from exc
    except Exception as exc:
        logger.exception("Intento %s: error inesperado al crear el PaymentIntent", attempt.public_id)
        raise PaymentUnexpectedError() from exc


def _wait_for_call_in_flight(attempt_id: int) -> None:
    """Espera el resultado de la llamada de otra petición para reutilizarlo; si tarda demasiado, 409."""
    deadline = time.monotonic() + IN_FLIGHT_WAIT_SECONDS
    while time.monotonic() < deadline:
        time.sleep(IN_FLIGHT_POLL_SECONDS)
        attempt = PaymentAttempt.objects.get(pk=attempt_id)
        if attempt.status != PaymentAttempt.Status.CREATING or not _live_call_in_flight(attempt_id):
            return
    raise PaymentBusyError()


def _record_failure_safely(attempt_id: int, exc: Exception) -> None:
    """Si no se puede registrar, la llamada queda como no registrada y cuenta como indeterminada."""
    try:
        _record_call_failed(attempt_id, exc)
    except Exception:
        logger.exception("No se pudo registrar el desenlace de la llamada a Stripe del intento %s", attempt_id)


def _client_secret_for_pending(attempt_id: int):
    attempt = PaymentAttempt.objects.get(pk=attempt_id)
    try:
        remote = stripe_gateway.retrieve_payment_intent(attempt.stripe_payment_intent_id)
    except Exception as exc:
        logger.warning("No se pudo consultar el PaymentIntent del intento %s: %s", attempt.public_id, type(exc).__name__)
        raise StripeUnavailableError() from exc
    status = remote["status"]
    if status in payment_recovery.PAYABLE_STATUSES:
        if remote["amount"] != attempt.amount_cents or remote["currency"] != attempt.currency:
            logger.critical("Intento %s: el PaymentIntent no coincide con la instantánea", attempt.public_id)
            raise PaymentBlockedError()
        return remote["client_secret"]
    if status == "canceled":
        payment_recovery.mark_cancelled(attempt.pk)
        return None
    if status == "succeeded":
        crash_points.crash_point("before_process_paid_pending")
        payment_recovery.process_succeeded(remote)
        raise PaymentAlreadyCompletedError()
    if status == "processing":
        raise PaymentBlockedError("El pago anterior se está procesando.")
    payment_recovery.record_unexpected_status(attempt.pk, remote)
    raise PaymentBlockedError()
