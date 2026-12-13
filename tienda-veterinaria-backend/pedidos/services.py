
from __future__ import annotations

import logging
from decimal import Decimal
from django.db import transaction
from django.conf import settings
import stripe

from .models import Order
from .exceptions import (
    OrderServiceError,
    InvalidAddressError,
    StripeWebhookError,
    InvalidOrderStatusError,
    OrderNotFoundError,
)
from . import payment_attempts, selectors
from productos import services as product_services
from usuarios.models import UserActivityLog, CustomUser


stripe.api_key = settings.STRIPE_SECRET_KEY

logger = logging.getLogger(__name__)

VIP_THRESHOLD = Decimal("500.00")


class PaymentService:

    @staticmethod
    def create_payment_intent(user_id: int, cart_id=None) -> str:
        return payment_attempts.create_payment_intent(user_id, cart_id)

    @staticmethod
    def verify_webhook_signature(payload: bytes, sig_header: str) -> dict:
      
        try:
            event = stripe.Webhook.construct_event(
                payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
            )
            return event
        except ValueError as e:
            raise StripeWebhookError("Payload inválido") from e
        except stripe.error.SignatureVerificationError as e:
            raise StripeWebhookError("Firma de seguridad inválida") from e


class OrderService:

    @staticmethod
    def validate_shipping_address(
        full_name: str, email: str, address: str, city: str, postal_code: str
    ) -> None:
       
        required_fields = {
            "full_name": full_name,
            "email": email,
            "address": address,
            "city": city,
            "postal_code": postal_code,
        }

        missing = [name for name, value in required_fields.items() if not value]
        if missing:
            raise InvalidAddressError(missing)

    @staticmethod
    def _billing_details(payment_intent) -> dict:
        # Las versiones actuales de la API de Stripe ya no incluyen `charges` en el PaymentIntent: la facturación está
        # en `latest_charge`, que solo es un objeto si se pidió expandido (en el webhook es un id). Se conserva la forma
        # antigua y no se llama a Stripe aquí: el pedido se crea con la transacción abierta.
        latest_charge = payment_intent.get("latest_charge")
        if hasattr(latest_charge, "get"):
            return latest_charge.get("billing_details") or {}
        charges = (payment_intent.get("charges") or {}).get("data") or []
        return (charges[0].get("billing_details") or {}) if charges else {}

    @staticmethod
    def extract_shipping_from_payment_intent(payment_intent: dict) -> dict:
        
        shipping = payment_intent.get("shipping") or {}
        address_info = shipping.get("address") or {}

        full_name = shipping.get("name")
        email = payment_intent.get("receipt_email")
        address = address_info.get("line1")
        city = address_info.get("city")
        postal_code = address_info.get("postal_code")

        if not address:
            billing = OrderService._billing_details(payment_intent)
            billing_address = billing.get("address") or {}
            full_name = full_name or billing.get("name")
            email = email or billing.get("email")
            address = billing_address.get("line1")
            city = billing_address.get("city")
            postal_code = billing_address.get("postal_code")

        if not address:
            logger.warning("PaymentIntent %s sin dirección de envío ni de facturación", payment_intent.get("id"))

        return {
            "full_name": full_name,
            "email": email,
            "address": address,
            "city": city,
            "postal_code": postal_code,
        }

    @staticmethod
    def _check_vip_upgrade(user: CustomUser) -> None:
      
        if user.is_vip:
            return  

        total_spent = selectors.get_total_user_spending(user.id)

        if total_spent >= VIP_THRESHOLD:
            user.is_vip = True
            user.save()

            UserActivityLog.objects.create(
                user=user,
                action="VIP_UPGRADE",
                details=f"Ascendido automáticamente por superar ${VIP_THRESHOLD} en compras.",
            )

    @staticmethod
    def update_order_status(order_id: int, new_status: str) -> Order:
        
        try:
            order = selectors.get_order_by_id(order_id)
        except OrderNotFoundError:
            raise OrderNotFoundError(order_id)

        valid_statuses = ["PENDING", "PAID", "SHIPPED", "CANCELLED"]
        if new_status not in valid_statuses:
            raise InvalidOrderStatusError(order.status, f"cambiar a {new_status}")

        order.status = new_status
        order.save()

        UserActivityLog.objects.create(
            user=order.user,
            action="ORDER_STATUS_UPDATE",
            details=f"Orden #{order.id} cambió a estado {new_status}",
        )

        return order

    @staticmethod
    @transaction.atomic
    def cancel_order(order_id: int) -> Order:
       
        try:
            order = selectors.get_order_by_id(order_id)
        except OrderNotFoundError:
            raise OrderNotFoundError(order_id)

        if order.status != "PENDING":
            raise InvalidOrderStatusError(order.status, "CANCEL")

        lines = [
            (item.product_id, item.quantity)
            for item in order.items.order_by("product_id")
        ]
        try:
            product_services.ProductService.increase_stock_ordered(lines)
        except Exception:
            raise OrderServiceError("Error al devolver stock")

        order.status = "CANCELLED"
        order.save()

        UserActivityLog.objects.create(
            user=order.user,
            action="ORDER_CANCELLED",
            details=f"Orden #{order.id} cancelada",
        )

        return order
