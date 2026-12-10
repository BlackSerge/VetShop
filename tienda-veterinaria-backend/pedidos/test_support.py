"""Ayudas de las pruebas de pagos: Stripe falso con estado y utilidades. No contiene pruebas.

Solo se sustituye la API de Stripe: el resto del flujo (bloqueos, ticket, instantánea, pedido) es el real.
Semántica reproducida de la documentación de Stripe: la misma clave con los mismos parámetros devuelve la
misma respuesta; un 500 queda guardado con la clave; una clave con otros parámetros da error; las claves
caducan; las cancelaciones solo funcionan en estados cancelables; el listado se pagina.
"""

import hashlib
import hmac
import json
import smtplib
import threading
import time
from decimal import Decimal

import stripe
from django.contrib.auth import get_user_model
from django.core.mail.backends import locmem
from django.core.mail.backends.base import BaseEmailBackend
from django.db import connection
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
        self.refunds = {}
        self.refund_idempotency = {}
        self.refund_script = []
        self.refund_status = "succeeded"
        self.refund_delay = 0.0

    # -- instalación -------------------------------------------------------------------------
    def install(self, monkeypatch):
        monkeypatch.setattr(stripe.PaymentIntent, "create", self.create)
        monkeypatch.setattr(stripe.PaymentIntent, "retrieve", self.retrieve)
        monkeypatch.setattr(stripe.PaymentIntent, "cancel", self.cancel)
        monkeypatch.setattr(stripe.PaymentIntent, "list", self.list)
        monkeypatch.setattr(stripe.Refund, "create", self.create_refund)
        monkeypatch.setattr(stripe.Refund, "list", self.list_refunds)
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

    def create_refund(self, **kwargs):
        with self._lock:  # como en Stripe, la clave de idempotencia y el saldo reembolsable se comprueban atómicamente
            if self.refund_delay:
                time.sleep(self.refund_delay)
            key, intent_id = kwargs["idempotency_key"], kwargs["payment_intent"]
            self.calls.append(("refund", intent_id))
            step = self.refund_script.pop(0) if self.refund_script else None
            if isinstance(step, BaseException):
                raise step
            if key in self.refund_idempotency:
                return self.refund_idempotency[key]
            if any(r["status"] in ("succeeded", "pending") for r in self.refunds.get(intent_id, [])):
                raise stripe.InvalidRequestError(
                    "Charge has already been refunded.", None, code="charge_already_refunded"
                )
            intent = self.intents[intent_id]
            refund = FakePI(
                id=f"re_fake_{len(self.refund_idempotency) + 1}",
                object="refund",
                status=self.refund_status,
                payment_intent=intent_id,
                amount=intent.get("amount_received"),
            )
            self.refunds.setdefault(intent_id, []).append(refund)
            self.refund_idempotency[key] = refund
            if step == "lose_response":
                raise stripe.APIConnectionError("response lost")
            return refund

    def list_refunds(self, **params):
        self.calls.append(("list_refunds", params.get("payment_intent")))
        return FakePI(data=list(self.refunds.get(params.get("payment_intent"), [])))

    def refund_calls(self):
        return [c for c in self.calls if c[0] == "refund"]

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


# -- carreras deterministas ------------------------------------------------------------------------
class Pause:
    """Punto de sincronización: el primer hilo que lo alcanza se detiene hasta `release()`.

    Se usa para forzar un orden concreto entre dos operaciones (la pausada conserva sus bloqueos)
    en lugar de confiar en pausas de tiempo.
    """

    def __init__(self, label: str, timeout: float = 20.0):
        self.label = label
        self.timeout = timeout
        self.reached = threading.Event()
        self.released = threading.Event()
        self._claimed = False
        self._guard = threading.Lock()

    def hit(self) -> None:
        with self._guard:
            if self._claimed:
                return
            self._claimed = True
        self.reached.set()
        if not self.released.wait(self.timeout):
            raise AssertionError(f"punto de pausa '{self.label}' sin liberar tras {self.timeout} s")

    def wait_reached(self, timeout: float = 10.0) -> None:
        assert self.reached.wait(timeout), f"el punto de pausa '{self.label}' no se alcanzó"

    def release(self) -> None:
        self.released.set()


def pause_at(monkeypatch, point: str) -> Pause:
    """Pausa el primer hilo que pasa por `crash_points.crash_point(point)`. Se encadena con otros ganchos."""
    from pedidos import crash_points

    pause, previous = Pause(point), crash_points.crash_point

    def hook(name):
        previous(name)
        if name == point:
            pause.hit()

    monkeypatch.setattr(crash_points, "crash_point", hook)
    return pause


def pause_after(monkeypatch, target, attribute: str) -> Pause:
    """Pausa el primer hilo justo después de que `target.attribute(...)` devuelva (p. ej. tras tomar un bloqueo)."""
    original = getattr(target, attribute)
    pause = Pause(f"{getattr(target, '__name__', target)}.{attribute}")

    def wrapper(*args, **kwargs):
        result = original(*args, **kwargs)
        pause.hit()
        return result

    monkeypatch.setattr(target, attribute, wrapper)
    return pause


class Worker:
    """Ejecuta `fn` en un hilo propio con su conexión a la base de datos y guarda resultado o excepción."""

    def __init__(self, fn):
        self.result = None
        self.error = None

        def run():
            try:
                self.result = fn()
            except BaseException as exc:  # noqa: BLE001 - se inspecciona en el test
                self.error = exc
            finally:
                connection.close()

        self._thread = threading.Thread(target=run)
        self._thread.start()

    @property
    def done(self) -> bool:
        return not self._thread.is_alive()

    def join(self, timeout: float = 30.0):
        self._thread.join(timeout)
        assert self.done, "hilo bloqueado: posible interbloqueo"
        return self


# -- correo ----------------------------------------------------------------------------------------
class FailingEmailBackend(BaseEmailBackend):
    """SMTP que rechaza todo: la excepción incluye la dirección, como la de smtplib."""

    def send_messages(self, email_messages):
        recipients = {address: (550, b"mailbox unavailable") for m in email_messages for address in m.to}
        raise smtplib.SMTPRecipientsRefused(recipients)


class SelectiveFailingEmailBackend(locmem.EmailBackend):
    """Falla solo si algún destinatario contiene «bad»; el resto se guarda en `mail.outbox`."""

    def send_messages(self, email_messages):
        if any("bad" in address for m in email_messages for address in m.to):
            raise smtplib.SMTPException("simulated failure")
        return super().send_messages(email_messages)


class InspectingEmailBackend(locmem.EmailBackend):
    """Anota el estado de la base de datos en el momento del envío: ¿hay una transacción con XID abierta?"""

    inspections = []

    def send_messages(self, email_messages):
        info = {"in_atomic": connection.in_atomic_block}
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM pg_locks WHERE pid = pg_backend_pid() AND locktype = 'transactionid'"
                )
                info["xid_locks"] = cursor.fetchone()[0]
        InspectingEmailBackend.inspections.append(info)
        return super().send_messages(email_messages)

