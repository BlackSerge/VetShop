"""Ayudas de las pruebas de pagos: Stripe falso con estado y utilidades. No contiene pruebas.

Solo se sustituye la API de Stripe: el resto del flujo (bloqueos, ticket, instantánea, pedido) es el real.
Semántica reproducida de la documentación de Stripe: la misma clave con los mismos parámetros devuelve la
misma respuesta; un 500 queda guardado con la clave; una clave con otros parámetros da error; las claves
caducan; las cancelaciones solo funcionan en estados cancelables; el listado se pagina.
"""

import hashlib
import hmac
import json
import threading
import time
from decimal import Decimal

import stripe
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from carrito.models import Cart, CartItem
from productos.models import Categoria, Producto

User = get_user_model()

PAYABLE = ("requires_payment_method", "requires_confirmation", "requires_action")


class FakePI(dict):
    """Imita un StripeObject: acceso por clave y por atributo."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)


class FakeStripeAPI:
    def __init__(self):
        self.intents = {}
        self.idempotency = {}
        self.calls = []
        self.create_script = []
        self.cancel_script = []
        self.retrieve_error = None
        self.list_error = None
        self.list_page_size = None
        self.counter = 0
        self.clock = int(time.time())
        self._lock = threading.RLock()
        self.create_delay = 0.0

    # -- instalación -------------------------------------------------------------------------
    def install(self, monkeypatch):
        monkeypatch.setattr(stripe.PaymentIntent, "create", self.create)
        monkeypatch.setattr(stripe.PaymentIntent, "retrieve", self.retrieve)
        monkeypatch.setattr(stripe.PaymentIntent, "cancel", self.cancel)
        monkeypatch.setattr(stripe.PaymentIntent, "list", self.list)
        return self

    # -- API falsa ---------------------------------------------------------------------------
    def create(self, **kwargs):
        with self._lock:  # la comprobación de la clave de idempotencia es atómica en Stripe
            if self.create_delay:
                time.sleep(self.create_delay)
            return self._create(**kwargs)

    def _create(self, **kwargs):
        key = kwargs["idempotency_key"]
        signature = (kwargs["amount"], kwargs["currency"], json.dumps(kwargs["metadata"], sort_keys=True))
        self.calls.append(("create", key))
        step = self.create_script.pop(0) if self.create_script else None
        if isinstance(step, BaseException):
            raise step
        if key in self.idempotency:
            stored_signature, stored = self.idempotency[key]
            if stored_signature != signature:
                raise stripe.IdempotencyError("Keys for idempotent requests can only be used with the same parameters")
            if isinstance(stored, BaseException):
                raise stored
            return stored
        if step == "error_500":
            error = stripe.APIError("Internal error")
            self.idempotency[key] = (signature, error)
            raise error
        intent = self._new_intent(kwargs)
        self.idempotency[key] = (signature, intent)
        if step == "lose_response":
            raise stripe.APIConnectionError("response lost")
        return intent

    def _new_intent(self, kwargs) -> FakePI:
        self.counter += 1
        intent_id = f"pi_fake_{self.counter}"
        intent = FakePI(
            id=intent_id,
            object="payment_intent",
            status="requires_payment_method",
            client_secret=f"{intent_id}_secret_fake",
            amount=kwargs["amount"],
            amount_received=0,
            currency=kwargs["currency"],
            metadata=dict(kwargs["metadata"]),
            created=self.clock + self.counter,
            shipping=None,
            receipt_email=None,
        )
        self.intents[intent_id] = intent
        return intent

    def retrieve(self, intent_id, **kwargs):
        self.calls.append(("retrieve", intent_id))
        if self.retrieve_error is not None:
            raise self.retrieve_error
        if intent_id not in self.intents:
            raise stripe.InvalidRequestError("No such payment_intent", "id")
        return self.intents[intent_id]

    def cancel(self, intent_id, **kwargs):
        self.calls.append(("cancel", intent_id))
        step = self.cancel_script.pop(0) if self.cancel_script else None
        if isinstance(step, BaseException):
            raise step
        if intent_id not in self.intents:
            raise stripe.InvalidRequestError("No such payment_intent", "id")
        intent = self.intents[intent_id]
        if intent["status"] not in PAYABLE:
            raise stripe.InvalidRequestError(f"Cannot cancel a payment_intent with status {intent['status']}", "id")
        intent["status"] = "canceled"
        if step == "lose_response":
            raise stripe.APIConnectionError("response lost")
        return intent

    def list(self, **params):
        self.calls.append(("list", params.get("starting_after")))
        if self.list_error is not None:
            raise self.list_error
        created = params.get("created") or {}
        matching = sorted(
            (i for i in self.intents.values() if created.get("gte", 0) <= i["created"] <= created.get("lte", 10**12)),
            key=lambda i: -i["created"],
        )
        starting_after = params.get("starting_after")
        if starting_after:
            ids = [i["id"] for i in matching]
            matching = matching[ids.index(starting_after) + 1:]
        limit = self.list_page_size or params.get("limit", 10)
        page = matching[:limit]
        return FakePI(data=page, has_more=len(matching) > limit)

    # -- ayudas para los tests ---------------------------------------------------------------
    @property
    def last_intent(self) -> FakePI:
        return list(self.intents.values())[-1]

    def created_calls(self):
        return [c for c in self.calls if c[0] == "create"]

    def succeed(self, intent_id, *, shipping=None, receipt_email=None, amount_received=None, currency=None) -> FakePI:
        """El cliente paga en el navegador: el PaymentIntent pasa a `succeeded`."""
        intent = self.intents[intent_id]
        intent["status"] = "succeeded"
        intent["amount_received"] = intent["amount"] if amount_received is None else amount_received
        if currency:
            intent["currency"] = currency
        if shipping is not None:
            intent["shipping"] = shipping
        if receipt_email is not None:
            intent["receipt_email"] = receipt_email
        return intent

    def orphan_intent(self, amount, metadata, currency="usd") -> FakePI:
        """PaymentIntent creado en Stripe sin que nuestro servidor llegara a conocerlo."""
        return self._new_intent({"amount": amount, "currency": currency, "metadata": metadata})


def webhook_event(payment_intent, event_type="payment_intent.succeeded", event_id="evt_test_1") -> dict:
    return {"id": event_id, "object": "event", "type": event_type, "data": {"object": dict(payment_intent)}}


def sign_payload(payload: bytes, secret: str) -> str:
    timestamp = int(time.time())
    signature = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={signature}"


def post_webhook(settings, event: dict, signature: str = None):
    payload = json.dumps(event).encode()
    return APIClient().post(
        "/api/pedidos/webhook/",
        data=payload,
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE=signature or sign_payload(payload, settings.STRIPE_WEBHOOK_SECRET),
    )


# -- datos -----------------------------------------------------------------------------------------
def make_user(name="buyer"):
    return User.objects.create_user(
        username=name, email=f"{name}@example.invalid", password="Buyer#Pass123", first_name="Ana", last_name="Pérez"
    )


def make_product(name="Pienso", price="10.00", offer=None, stock=50, sku=None):
    category, _ = Categoria.objects.get_or_create(slug="cat-pagos", defaults={"nombre": "Cat pagos"})
    return Producto.objects.create(
        nombre=name,
        precio=Decimal(price),
        precio_oferta=Decimal(offer) if offer else None,
        stock=stock,
        categoria=category,
        sku=sku or f"SKU-{name.upper()[:10]}",
    )


def fill_cart(user, *items):
    """items: (producto, cantidad). El precio del carrito se deja desfasado a propósito."""
    cart, _ = Cart.objects.get_or_create(user=user)
    for product, quantity in items:
        CartItem.objects.create(cart=cart, product=product, quantity=quantity, price=Decimal("0.01"))
    return cart


def api_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client
