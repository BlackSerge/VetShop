"""Procesamiento de cobros (`payment_intent.succeeded`) y creación del pedido desde la instantánea.

Orden de bloqueos: Cart -> PaymentAttempt (id ascendente) -> Producto (id ascendente). El pedido sale
únicamente de `PaymentAttemptItem`; el carrito solo se descuenta. El cobro se registra siempre, aunque
no pueda generar un pedido, y solo se responde 200 al webhook cuando el resultado quedó confirmado.
"""

import logging
from dataclasses import dataclass, field
from typing import Optional
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from carrito.models import CartItem
from productos.exceptions import InsufficientStockError as ProductStockError
from productos.exceptions import ProductNotFoundError
from productos.services import ProductService
from usuarios.models import UserActivityLog

from . import crash_points, notifications, payment_recovery
from .models import Order, OrderItem, PaymentAttempt, PaymentIncident
from .payment_attempts import attempt_signature
from .payment_incidents import open_incident
from .payment_locks import ensure_no_open_transaction, lock_user_attempts, lock_user_cart, payment_transaction

logger = logging.getLogger("pedidos.payments")

Status = PaymentAttempt.Status
Kind = PaymentIncident.Kind


@dataclass
class FulfillmentResult:
    status: str = ""
    attempt_id: Optional[int] = None
    order_id: Optional[int] = None
    cancel_attempt_ids: list = field(default_factory=list)


def _metadata(payment_intent) -> dict:
    return payment_intent.get("metadata") or {}


def _find_attempt(payment_intent) -> Optional[PaymentAttempt]:
    attempt = PaymentAttempt.objects.filter(stripe_payment_intent_id=payment_intent["id"]).first()
    if attempt is not None:
        return attempt
    try:
        public_id = UUID(str(_metadata(payment_intent).get("payment_attempt")))
    except (ValueError, TypeError):
        return None
    return PaymentAttempt.objects.filter(public_id=public_id).first()


def process_payment_succeeded(payment_intent) -> FulfillmentResult:
    """Registra el cobro de un PaymentIntent `succeeded`. Idempotente: repetirlo no cambia nada."""
    ensure_no_open_transaction("process_payment_succeeded")  # cancela hermanos en Stripe tras confirmar
    if payment_intent.get("status") != "succeeded":
        return FulfillmentResult(status="ignored")
    found = _find_attempt(payment_intent)
    if found is None:
        _record_unknown(payment_intent, "no_attempt")
        return FulfillmentResult(status="unknown_payment_intent")

    result = FulfillmentResult(attempt_id=found.pk)
    with payment_transaction():
        cart = lock_user_cart(found.user_id)
        attempts = lock_user_attempts(found.user_id, extra_ids=[found.pk])
        attempt = next(a for a in attempts if a.pk == found.pk)
        crash_points.crash_point("webhook_after_locks")
        _process_locked(attempt, attempts, cart, payment_intent, result)
    _after_commit(result)
    return result


def _record_unknown(payment_intent, reason: str) -> None:
    metadata = {str(k)[:40]: str(v)[:200] for k, v in list(_metadata(payment_intent).items())[:20]}
    with payment_transaction():
        open_incident(
            Kind.UNKNOWN_PAYMENT_INTENT,
            payment_intent_id=payment_intent["id"],
            amount_cents=payment_intent.get("amount_received"),
            currency=payment_intent.get("currency") or "",
            details={"reason": reason, "metadata": metadata},
        )


def _process_locked(attempt, attempts, cart, payment_intent, result: FulfillmentResult) -> None:
    pi_id = payment_intent["id"]
    stored = attempt.stripe_payment_intent_id
    result.status = attempt.status
    result.order_id = attempt.order_id

    if stored == pi_id and attempt.status in (Status.COMPLETED, Status.PAID_UNFULFILLED):
        return
    if stored and stored != pi_id:
        open_incident(
            Kind.DUPLICATE_PAYMENT_INTENT,
            attempt=attempt,
            payment_intent_id=pi_id,
            amount_cents=payment_intent.get("amount_received"),
            currency=payment_intent.get("currency") or "",
            details={"stored_payment_intent": stored},
        )
        result.status = "duplicate_payment_intent"
        return

    metadata = _metadata(payment_intent)
    if (
        metadata.get("payment_attempt") != str(attempt.public_id)
        or str(metadata.get("user_id")) != str(attempt.user_id)
    ):
        if stored == pi_id:
            _record_payment(attempt, payment_intent)
            _paid_without_order(attempt, "metadata_mismatch", None, payment_intent)
        else:
            open_incident(
                Kind.UNKNOWN_PAYMENT_INTENT,
                attempt=attempt,
                payment_intent_id=pi_id,
                amount_cents=payment_intent.get("amount_received"),
                currency=payment_intent.get("currency") or "",
                details={"reason": "metadata_mismatch"},
            )
            result.status = "metadata_mismatch"
        return

    if PaymentIncident.objects.filter(
        attempt=attempt, kind=Kind.RECONCILE_MULTIPLE_CANDIDATES, status=PaymentIncident.Status.OPEN
    ).exists():
        _record_payment(attempt, payment_intent)
        open_incident(
            Kind.CANDIDATE_PAID,
            attempt=attempt,
            payment_intent_id=pi_id,
            amount_cents=payment_intent.get("amount_received"),
            currency=payment_intent.get("currency") or "",
        )
        if attempt.status != Status.PAID_UNFULFILLED:
            _paid_without_order(attempt, "multiple_candidates_paid", None, payment_intent)
        _refresh_group_incident(attempt.user_id)
        result.status = attempt.status
        return

    if stored is None:
        attempt.stripe_payment_intent_id = pi_id
    _record_payment(attempt, payment_intent)

    status = attempt.status
    if status == Status.ABANDONED:
        late = Kind.PAID_AFTER_SUPERSEDED if attempt.superseded_by_order_id else Kind.PAID_AFTER_ABANDON
        _paid_without_order(attempt, late.value, late, payment_intent)
    elif status == Status.CANCELLING_SUPERSEDED:
        _paid_without_order(attempt, Kind.PAID_AFTER_SUPERSEDED.value, Kind.PAID_AFTER_SUPERSEDED, payment_intent)
    elif status == Status.CANCELLED:
        _paid_without_order(attempt, Kind.PAID_AFTER_CANCEL.value, Kind.PAID_AFTER_CANCEL, payment_intent)
    elif status == Status.FAILED:
        _paid_without_order(attempt, Kind.PAID_AFTER_FAILED.value, Kind.PAID_AFTER_FAILED, payment_intent)
    elif status in (Status.PAID_UNFULFILLED, Status.COMPLETED):
        attempt.save()
    elif payment_intent.get("amount_received") != attempt.amount_cents:
        _paid_without_order(attempt, "amount_mismatch", None, payment_intent)
    elif (payment_intent.get("currency") or "").lower() != attempt.currency:
        _paid_without_order(attempt, "currency_mismatch", None, payment_intent)
    elif attempt_signature(attempt) != attempt.items_signature:
        _paid_without_order(attempt, "signature_mismatch", None, payment_intent)
    else:
        _fulfill(attempt, attempts, cart, payment_intent, result)
        return
    result.status = attempt.status
    result.order_id = attempt.order_id


def _record_payment(attempt: PaymentAttempt, payment_intent) -> None:
    attempt.paid_amount_cents = payment_intent.get("amount_received")
    attempt.paid_currency = (payment_intent.get("currency") or "")[:3]
    attempt.paid_at = attempt.paid_at or timezone.now()


def _paid_without_order(attempt: PaymentAttempt, reason: str, kind, payment_intent) -> None:
    """Cobro registrado sin pedido ni stock: el usuario queda bloqueado hasta resolver la incidencia."""
    attempt.status = Status.PAID_UNFULFILLED
    attempt.may_fulfill = False
    attempt.failure_reason = reason
    # Un intento ya resuelto (p. ej. abandonado) vuelve a abrirse sin heredar la decisión anterior, que queda en su incidencia.
    attempt.resolution_status = PaymentAttempt.ResolutionStatus.OPEN
    attempt.resolution_kind = ""
    attempt.resolution_note = ""
    attempt.uncertainty_acknowledged = False
    attempt.resolved_by = None
    attempt.resolved_at = None
    attempt.save()
    if kind is not None:
        open_incident(
            kind,
            attempt=attempt,
            payment_intent_id=payment_intent["id"],
            amount_cents=payment_intent.get("amount_received"),
            currency=payment_intent.get("currency") or "",
        )
    _refresh_group_incident(attempt.user_id)


def _refresh_group_incident(user_id: int) -> None:
    """`multiple_attempts_paid`: dos o más intentos cobrados y alguno sin resolver. Como mucho una abierta por usuario."""
    paid = list(PaymentAttempt.objects.filter(user_id=user_id, paid_at__isnull=False).order_by("id"))
    unresolved = any(
        a.status == Status.PAID_UNFULFILLED and a.resolution_status == PaymentAttempt.ResolutionStatus.OPEN
        for a in paid
    )
    if len(paid) < 2 or not unresolved:
        return
    details = {
        "attempts": [
            {
                "attempt": str(a.public_id),
                "payment_intent": a.stripe_payment_intent_id,
                "amount_cents": a.paid_amount_cents,
                "status": a.status,
            }
            for a in paid
        ]
    }
    group = PaymentIncident.objects.filter(
        user_id=user_id, kind=Kind.MULTIPLE_ATTEMPTS_PAID, status=PaymentIncident.Status.OPEN
    ).first()
    if group is None:
        PaymentIncident.objects.create(user_id=user_id, kind=Kind.MULTIPLE_ATTEMPTS_PAID, details=details)
    else:
        group.details = details
        group.save(update_fields=["details"])


def _fulfill(attempt, attempts, cart, payment_intent, result: FulfillmentResult) -> None:
    items = list(attempt.items.all())
    lines = [(item.product_id_snapshot, item.quantity) for item in items]
    try:
        with transaction.atomic():
            ProductService.decrease_stock_ordered(lines)
            crash_points.crash_point("after_stock_before_order")
            order = _create_order(attempt, payment_intent, items)
            notifications.enqueue_order_confirmation(order)  # misma transacción que el pedido
    except ProductStockError:
        _paid_without_order(attempt, "insufficient_stock", None, payment_intent)
        result.status = attempt.status
        return
    except ProductNotFoundError:
        _paid_without_order(attempt, "product_deleted", None, payment_intent)
        result.status = attempt.status
        return

    _subtract_from_cart(cart, items)
    attempt.status = Status.COMPLETED
    attempt.may_fulfill = False
    attempt.order = order
    attempt.save()
    UserActivityLog.objects.create(
        user=attempt.user,
        action="PURCHASE",
        details=f"Orden #{order.id} creada por ${order.total}",
    )
    from .services import OrderService

    OrderService._check_vip_upgrade(attempt.user)
    _supersede_siblings(attempt, attempts, order, result)
    _refresh_group_incident(attempt.user_id)
    result.status = Status.COMPLETED
    result.order_id = order.pk


def _create_order(attempt, payment_intent, items) -> Order:
    from .services import OrderService

    user = attempt.user
    shipping = OrderService.extract_shipping_from_payment_intent(payment_intent)
    order = Order.objects.create(
        user=user,
        full_name=shipping.get("full_name") or f"{user.first_name} {user.last_name}",
        email=shipping.get("email") or user.email,
        address=shipping.get("address") or "Dirección no provista",
        city=shipping.get("city") or "",
        postal_code=shipping.get("postal_code") or "",
        total=attempt.total,
        status="PAID",
        stripe_payment_intent_id=payment_intent["id"],
    )
    OrderItem.objects.bulk_create(
        OrderItem(order=order, product_id=item.product_id_snapshot, price=item.unit_price, quantity=item.quantity)
        for item in items
    )
    return order


def _subtract_from_cart(cart, items) -> None:
    """Resta solo lo pagado: lo añadido después se conserva y un carrito ya vaciado no se toca."""
    paid = {item.product_id_snapshot: item.quantity for item in items}
    for cart_item in CartItem.objects.filter(cart=cart, product_id__in=list(paid)):
        remaining = cart_item.quantity - paid[cart_item.product_id]
        if remaining > 0:
            cart_item.quantity = remaining
            cart_item.save(update_fields=["quantity"])
        else:
            cart_item.delete()


def _supersede_siblings(attempt, attempts, order, result: FulfillmentResult) -> None:
    """Los demás intentos que aún podrían cobrarse nunca podrán generar otro pedido."""
    for sibling in attempts:
        if sibling.pk == attempt.pk:
            continue
        if sibling.status == Status.ABANDONED and not sibling.stripe_payment_intent_id:
            sibling.superseded_by_order = order
            sibling.cancel_on_discovery = True
            sibling.save(update_fields=["superseded_by_order", "cancel_on_discovery", "updated_at"])
        elif sibling.status == Status.ABANDONED:
            sibling.status = Status.CANCELLING_SUPERSEDED
            sibling.may_fulfill = False
            sibling.cancel_requested_reason = "order_completed"
            sibling.save(update_fields=["status", "may_fulfill", "cancel_requested_reason", "updated_at"])
            result.cancel_attempt_ids.append(sibling.pk)
        elif sibling.status in PaymentAttempt.ACTIVE_STATUSES:
            # Inalcanzable: la restricción única deja un solo intento cumplible por usuario. No se toca su estado.
            logger.critical("Intento %s activo junto al intento %s que genera el pedido", sibling.public_id, attempt.public_id)


def _after_commit(result: FulfillmentResult) -> None:
    """Fuera de la transacción y sin bloqueos: correo (vía Outbox) y cancelación de los hermanos."""
    if result.order_id:
        notifications.dispatch_for_order(result.order_id)
    crash_points.crash_point("before_cancel_siblings")
    for attempt_id in result.cancel_attempt_ids:
        try:
            payment_recovery.advance_cancellation(attempt_id)
        except Exception:
            logger.exception("No se pudo avanzar la cancelación del intento %s", attempt_id)
