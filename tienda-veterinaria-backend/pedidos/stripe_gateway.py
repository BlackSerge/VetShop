"""Única capa que habla con la API de Stripe.

Tiempo de espera de 8 s por petición y sin reintentos automáticos de la librería:
los reintentos los decide el flujo, que confirma sus marcas de tiempo antes de cada petición.
"""

import stripe
from django.conf import settings

STRIPE_TIMEOUT_SECONDS = 8
LIST_PAGE_SIZE = 100


def _ensure_http_client() -> None:
    # La clave se fija aquí y no solo al importar pedidos.services: los comandos de gestión y la consola no lo importan.
    stripe.api_key = settings.STRIPE_SECRET_KEY
    if stripe.default_http_client is None:
        stripe.default_http_client = stripe.RequestsClient(timeout=STRIPE_TIMEOUT_SECONDS)


def create_payment_intent(attempt):
    """Parámetros derivados solo de la instantánea persistida: un reintento con la misma clave repite la petición exacta."""
    _ensure_http_client()
    return stripe.PaymentIntent.create(
        amount=attempt.amount_cents,
        currency=attempt.currency,
        metadata={"payment_attempt": str(attempt.public_id), "user_id": str(attempt.user_id)},
        automatic_payment_methods={"enabled": True},
        idempotency_key=attempt.idempotency_key,
        max_network_retries=0,
    )


def retrieve_payment_intent(payment_intent_id: str):
    _ensure_http_client()
    # latest_charge expandido: la dirección de facturación sirve de respaldo si el pago no trae dirección de envío.
    return stripe.PaymentIntent.retrieve(payment_intent_id, expand=["latest_charge"], max_network_retries=0)


def cancel_payment_intent(payment_intent_id: str):
    _ensure_http_client()
    return stripe.PaymentIntent.cancel(payment_intent_id, max_network_retries=0)


def list_payment_intents(created_gte: int, created_lte: int, starting_after: str = None):
    _ensure_http_client()
    params = {"created": {"gte": created_gte, "lte": created_lte}, "limit": LIST_PAGE_SIZE, "max_network_retries": 0}
    if starting_after:
        params["starting_after"] = starting_after
    return stripe.PaymentIntent.list(**params)


def create_refund(payment_intent_id: str, idempotency_key: str):
    """Reembolso total. La misma clave devuelve el mismo reembolso: un reintento nunca reembolsa dos veces."""
    _ensure_http_client()
    return stripe.Refund.create(
        payment_intent=payment_intent_id, idempotency_key=idempotency_key, max_network_retries=0
    )


def list_refunds(payment_intent_id: str):
    _ensure_http_client()
    return stripe.Refund.list(payment_intent=payment_intent_id, limit=LIST_PAGE_SIZE, max_network_retries=0)["data"]
