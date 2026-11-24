"""
B0 (Fase 3): congelación de operaciones. Pruebas de lógica en SQLite.

La concurrencia real (cerrojos consultivos, FOR SHARE/FOR UPDATE, drenaje) se
prueba en operaciones/test_freeze_postgres.py con backend.settings.pg_concurrency.
"""

import hashlib
import hmac
import json
import time
from decimal import Decimal

import pytest
import stripe
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, override_settings
from rest_framework.test import APIClient

from carrito.models import Cart, CartItem
from operaciones.exceptions import InvalidFreezeTransition, OperationsFrozenError
from operaciones.freeze import (
    FreezeService,
    State,
    assert_writes_allowed,
    external_operation_gate,
    read_state,
    release_advisory_locks_after_request,
)
from operaciones.models import OperationsFreeze
from pedidos.models import ExternalPaymentCall, Order
from productos.admin import ProductoAdmin
from productos.models import Categoria, Producto

User = get_user_model()

PAYMENT_URL = "/api/pedidos/create-payment-intent/"
STATUS_URL = "/api/ops/status/"


def set_state(state):
    OperationsFreeze.objects.filter(pk=1).update(state=state)


@pytest.fixture
def product():
    cat = Categoria.objects.create(nombre="Cat B0", slug="cat-b0")
    return Producto.objects.create(nombre="Pienso B0", precio=Decimal("10.00"), stock=50, categoria=cat, sku="B0-1")


@pytest.fixture
def buyer(product):
    user = User.objects.create_user(username="buyer_b0", email="buyer_b0@example.invalid", password="Buyer#Pass123")
    cart = Cart.objects.create(user=user)
    CartItem.objects.create(cart=cart, product=product, quantity=2, price=product.precio)
    return user, cart


@pytest.fixture
def superuser():
    return User.objects.create_superuser(username="root_b0", email="root_b0@example.invalid", password="Root#Pass1234")


class FakeStripe:
    """Sustituye solo la llamada externa a Stripe y registra lo que ve en la BD al ejecutarse."""

    def __init__(self, error=None):
        self.calls = 0
        self.error = error
        self.tickets_in_flight_seen = []

    def __call__(self, **kwargs):
        self.calls += 1
        self.tickets_in_flight_seen.append(
            ExternalPaymentCall.objects.filter(outcome=ExternalPaymentCall.Outcome.IN_FLIGHT).count()
        )
        if self.error is not None:
            raise self.error

        class Intent:
            id = f"pi_b0_{self.calls}"
            client_secret = f"pi_b0_{self.calls}_secret_fake"

        return Intent()


@pytest.fixture
def fake_stripe(monkeypatch):
    fake = FakeStripe()
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", fake)
    return fake


def pay(user, cart):
    client = APIClient()
    client.force_authenticate(user=user)
    return client.post(PAYMENT_URL, {"cart_id": cart.id}, format="json")


# ---------------------------------------------------------------------------
# Modelo y transiciones
# ---------------------------------------------------------------------------


def test_singleton_row_exists_in_off():
    obj = OperationsFreeze.objects.get(pk=1)
    assert obj.state == State.OFF
    assert read_state() == State.OFF


def test_missing_row_is_fail_closed(django_db_blocker):
    OperationsFreeze.objects.all().delete()
    assert read_state() == State.FROZEN
    with pytest.raises(OperationsFrozenError):
        assert_writes_allowed()


def test_transitions_off_draining_frozen_off(superuser):
    obj = FreezeService.begin(actor=superuser, reason="mantenimiento")
    assert obj.state == State.DRAINING and obj.changed_by == superuser and obj.drain_started_at
    # begin es idempotente
    assert FreezeService.begin(actor=superuser).state == State.DRAINING
    result = FreezeService.complete(actor=superuser)
    assert result.frozen and read_state() == State.FROZEN
    assert OperationsFreeze.objects.get(pk=1).drained_at is not None
    # complete es idempotente
    assert FreezeService.complete().frozen
    assert FreezeService.unfreeze(actor=superuser).state == State.OFF


def test_complete_requires_begin():
    with pytest.raises(InvalidFreezeTransition):
        FreezeService.complete()


# ---------------------------------------------------------------------------
# Pagos: cerrojo y tickets
# ---------------------------------------------------------------------------


def test_payment_with_off_calls_stripe_and_records_ticket(buyer, fake_stripe):
    user, cart = buyer
    response = pay(user, cart)
    assert response.status_code == 200
    assert fake_stripe.calls == 1
    # El ticket existía (IN_FLIGHT) cuando se ejecutó la llamada a Stripe.
    assert fake_stripe.tickets_in_flight_seen == [1]
    call = ExternalPaymentCall.objects.get()
    assert call.outcome == ExternalPaymentCall.Outcome.SUCCEEDED
    assert call.stripe_object_id == "pi_b0_1"
    assert call.user == user and call.cart_id == cart.id and call.finished_at


@pytest.mark.parametrize("state", [State.DRAINING, State.FROZEN])
def test_payment_refused_when_not_off_without_calling_stripe(buyer, fake_stripe, state):
    user, cart = buyer
    set_state(state)
    response = pay(user, cart)
    assert response.status_code == 503
    assert fake_stripe.calls == 0
    assert ExternalPaymentCall.objects.count() == 0


@pytest.mark.parametrize(
    "error, outcome",
    [
        (stripe.InvalidRequestError("bad param", "amount"), ExternalPaymentCall.Outcome.REJECTED_PRE_EXECUTION),
        (stripe.AuthenticationError("bad key"), ExternalPaymentCall.Outcome.REJECTED_PRE_EXECUTION),
        (stripe.APIConnectionError("timeout"), ExternalPaymentCall.Outcome.INDETERMINATE),
        (stripe.APIError("500"), ExternalPaymentCall.Outcome.INDETERMINATE),
        (stripe.RateLimitError("429"), ExternalPaymentCall.Outcome.INDETERMINATE),
    ],
)
def test_stripe_errors_close_ticket_with_classification(buyer, monkeypatch, error, outcome):
    user, cart = buyer
    fake = FakeStripe(error=error)
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", fake)
    response = pay(user, cart)
    assert response.status_code == 403  # comportamiento actual del endpoint ante errores de Stripe
    call = ExternalPaymentCall.objects.get()
    assert call.outcome == outcome
    assert call.error_class == type(error).__name__
    assert call.finished_at is not None


class SimulatedProcessDeath(BaseException):
    """Imita la muerte del proceso: no la captura ningún `except Exception`."""


def test_process_death_during_stripe_call_leaves_ticket_in_flight(buyer, monkeypatch):
    user, cart = buyer
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", FakeStripe(error=SimulatedProcessDeath()))
    client = APIClient()
    client.force_authenticate(user=user)
    with pytest.raises(SimulatedProcessDeath):
        client.post(PAYMENT_URL, {"cart_id": cart.id}, format="json")
    call = ExternalPaymentCall.objects.get()
    # Resultado indeterminado: nunca se interpreta como fallo seguro.
    assert call.outcome == ExternalPaymentCall.Outcome.IN_FLIGHT
    assert call.finished_at is None


@override_settings(VETSHOP_ALLOW_GATE_IN_ATOMIC=False)
def test_gate_refuses_to_run_inside_a_transaction():
    # Los tests de SQLite corren dentro de una transacción: en modo estricto se rechaza.
    with pytest.raises(RuntimeError):
        with external_operation_gate():
            pass


def test_advisory_release_receiver_is_noop_on_sqlite():
    release_advisory_locks_after_request()


# ---------------------------------------------------------------------------
# Escrituras locales: API de administración
# ---------------------------------------------------------------------------


@pytest.fixture
def admin_client(superuser):
    client = APIClient()
    client.force_authenticate(user=superuser)
    return client


def _write_requests(product):
    cat_slug = product.categoria.slug
    return [
        ("post", "/api/productos/admin/categorias/", {"nombre": "Nueva cat", "slug": "nueva-cat"}),
        ("patch", f"/api/productos/admin/categorias/{cat_slug}/", {"nombre": "Renombrada"}),
        ("delete", f"/api/productos/admin/categorias/{cat_slug}/", None),
        ("post", "/api/productos/admin/items/", {"nombre": "Nuevo", "precio": "5.00", "stock": 3}),
        ("patch", f"/api/productos/admin/items/{product.slug}/", {"nombre": "Cambiado"}),
        ("put", f"/api/productos/admin/items/{product.slug}/", {"nombre": "Cambiado", "precio": "9.00", "stock": 1}),
        ("delete", f"/api/productos/admin/items/{product.slug}/", None),
        ("post", "/api/productos/admin/imagenes/", {"producto": product.id, "alt_text": "x"}),
    ]


@pytest.mark.parametrize("state", [State.DRAINING, State.FROZEN])
def test_admin_api_writes_refused_when_not_off(admin_client, product, state):
    set_state(state)
    before = list(Producto.objects.values_list("id", "nombre", "stock", "precio"))
    cats_before = list(Categoria.objects.values_list("id", "nombre"))
    for method, url, data in _write_requests(product):
        response = getattr(admin_client, method)(url, data, format="json") if data is not None else getattr(admin_client, method)(url)
        assert response.status_code == 503, (method, url, response.status_code)
        assert response.data["detail"].code == "operations_frozen"
    assert list(Producto.objects.values_list("id", "nombre", "stock", "precio")) == before
    assert list(Categoria.objects.values_list("id", "nombre")) == cats_before


def test_admin_api_reads_still_work_when_frozen(admin_client, product):
    set_state(State.FROZEN)
    assert admin_client.get("/api/productos/admin/items/").status_code == 200
    assert admin_client.get(f"/api/productos/admin/items/{product.slug}/").status_code == 200
    assert admin_client.get("/api/productos/admin/categorias/").status_code == 200


def test_admin_api_write_works_when_off(admin_client, product):
    response = admin_client.patch(f"/api/productos/admin/items/{product.slug}/", {"nombre": "Cambiado"}, format="json")
    assert response.status_code == 200
    product.refresh_from_db()
    assert product.nombre == "Cambiado"


def test_frozen_check_runs_after_authentication(product):
    set_state(State.FROZEN)
    response = APIClient().patch(f"/api/productos/admin/items/{product.slug}/", {"nombre": "x"}, format="json")
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Escrituras locales: admin de Django
# ---------------------------------------------------------------------------


def _admin_request(user):
    request = RequestFactory().post("/admin/")
    request.user = user
    return request


def test_django_admin_has_no_write_permissions_when_frozen(superuser, product):
    model_admin = ProductoAdmin(Producto, admin.site)
    request = _admin_request(superuser)
    assert model_admin.has_change_permission(request, product)
    set_state(State.FROZEN)
    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request, product)
    assert not model_admin.has_delete_permission(request, product)


def test_django_admin_writes_raise_when_frozen(superuser, product):
    model_admin = ProductoAdmin(Producto, admin.site)
    request = _admin_request(superuser)
    set_state(State.FROZEN)
    product.nombre = "No debe guardarse"
    with pytest.raises(PermissionDenied):
        model_admin.save_model(request, product, form=None, change=True)
    with pytest.raises(PermissionDenied):
        model_admin.delete_model(request, product)
    with pytest.raises(PermissionDenied):
        model_admin.delete_queryset(request, Producto.objects.filter(pk=product.pk))
    product.refresh_from_db()
    assert product.nombre == "Pienso B0"
    assert Producto.objects.filter(pk=product.pk).exists()


def test_django_admin_delete_view_forbidden_when_frozen(client, superuser, product):
    client.force_login(superuser)
    set_state(State.FROZEN)
    response = client.post(f"/admin/productos/producto/{product.pk}/delete/", {"post": "yes"})
    assert response.status_code == 403
    assert Producto.objects.filter(pk=product.pk).exists()


# ---------------------------------------------------------------------------
# Comandos de gestión
# ---------------------------------------------------------------------------


def test_import_command_refused_when_frozen():
    set_state(State.FROZEN)
    before = Producto.objects.count()
    with pytest.raises(CommandError):
        call_command("migrate_products_from_json")
    assert Producto.objects.count() == before


def test_import_command_stops_if_frozen_during_run(monkeypatch):
    # La comprobación inicial ve OFF, pero la congelación llega antes de la primera escritura:
    # la comprobación transaccional (FOR SHARE) la detiene sin escribir nada.
    set_state(State.FROZEN)
    monkeypatch.setattr("productos.management.commands.migrate_products_from_json.read_state", lambda: State.OFF)
    before_products, before_cats = Producto.objects.count(), Categoria.objects.count()
    with pytest.raises(CommandError):
        call_command("migrate_products_from_json")
    assert Producto.objects.count() == before_products
    assert Categoria.objects.count() == before_cats


def test_reupload_command_refused_when_frozen():
    set_state(State.FROZEN)
    with pytest.raises(CommandError):
        call_command("reupload_to_cloudinary")


def test_ops_freeze_command_cycle(capsys):
    call_command("ops_freeze", "begin", "--reason", "prueba")
    assert read_state() == State.DRAINING
    call_command("ops_freeze", "complete", "--timeout", "1")
    assert read_state() == State.FROZEN
    call_command("ops_freeze", "status")
    assert "FROZEN" in capsys.readouterr().out
    call_command("ops_freeze", "off")
    assert read_state() == State.OFF


def test_ops_freeze_complete_without_begin_fails():
    with pytest.raises(CommandError):
        call_command("ops_freeze", "complete")


# ---------------------------------------------------------------------------
# Webhook: nunca se congela
# ---------------------------------------------------------------------------


def _signed_webhook(payload: bytes, secret: str):
    timestamp = int(time.time())
    signature = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={signature}"


@pytest.mark.parametrize("state", [State.DRAINING, State.FROZEN])
def test_webhook_keeps_recording_payments_when_frozen(settings, buyer, state):
    user, cart = buyer
    set_state(state)
    event = {
        "id": "evt_b0",
        "object": "event",
        "type": "payment_intent.succeeded",
        "data": {
            "object": {
                "id": "pi_b0_webhook",
                "object": "payment_intent",
                "amount": 2000,
                "currency": "usd",
                "metadata": {"user_id": str(user.id), "cart_id": str(cart.id)},
                "receipt_email": None,
                "shipping": None,
            }
        },
    }
    payload = json.dumps(event).encode()
    response = APIClient().post(
        "/api/pedidos/webhook/",
        data=payload,
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE=_signed_webhook(payload, settings.STRIPE_WEBHOOK_SECRET),
    )
    assert response.status_code == 200
    assert Order.objects.filter(stripe_payment_intent_id="pi_b0_webhook", user=user).count() == 1


@pytest.mark.parametrize("state", [State.DRAINING, State.FROZEN])
def test_unsigned_webhook_still_400_not_503_when_frozen(state):
    set_state(state)
    response = APIClient().post("/api/pedidos/webhook/", data=b"{}", content_type="application/json")
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# /api/ops/status/
# ---------------------------------------------------------------------------


def test_status_requires_staff(buyer):
    user, _ = buyer
    assert APIClient().get(STATUS_URL).status_code == 401
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.get(STATUS_URL).status_code == 403


def test_status_for_staff(admin_client):
    set_state(State.DRAINING)
    ExternalPaymentCall.objects.create(kind=ExternalPaymentCall.Kind.PAYMENT_INTENT_CREATE)
    response = admin_client.get(STATUS_URL)
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    data = response.json()
    assert data["release"] == "phase3-b0"
    assert data["freeze"]["state"] == State.DRAINING and data["freeze"]["row_present"] is True
    assert data["advisory_lock"]["supported"] is False  # SQLite
    assert data["external_payment_calls"]["open"] == 1
    assert data["migrations"]["operaciones"] == "0001_initial"
    assert data["migrations"]["pedidos"] == "0002_externalpaymentcall"


def test_status_not_published_in_api_schema():
    schema = APIClient().get("/api/schema/").content.decode()
    assert "/api/ops/status/" not in schema


@pytest.mark.parametrize("state", [State.DRAINING, State.FROZEN])
def test_payment_precheck_refuses_before_cart_validation(buyer, fake_stripe, state):
    """Procedimiento de despliegue: una petición inocua (sin carrito) demuestra la congelación."""
    user, _ = buyer
    client = APIClient()
    client.force_authenticate(user=user)
    set_state(state)
    assert client.post(PAYMENT_URL, {}, format="json").status_code == 503
    set_state(State.OFF)
    assert client.post(PAYMENT_URL, {}, format="json").status_code == 404  # inocuo: no llega a Stripe
    assert fake_stripe.calls == 0


ADMIN_FREEZE_URL = "/admin/operaciones/operationsfreeze/"


def _run_admin_action(client, action):
    return client.post(ADMIN_FREEZE_URL, {"action": action, "_selected_action": ["1"]}, follow=True)


def test_admin_actions_cycle_for_superuser(client, superuser):
    client.force_login(superuser)
    assert client.get(ADMIN_FREEZE_URL).status_code == 200
    _run_admin_action(client, "iniciar_congelacion")
    assert read_state() == State.DRAINING
    assert OperationsFreeze.objects.get(pk=1).changed_by == superuser
    _run_admin_action(client, "completar_congelacion")
    assert read_state() == State.FROZEN
    _run_admin_action(client, "descongelar")
    assert read_state() == State.OFF


def test_admin_freeze_not_available_to_non_superuser_staff(client):
    staff = User.objects.create_user(
        username="staff_b0", email="staff_b0@example.invalid", password="Staff#Pass123", is_staff=True
    )
    client.force_login(staff)
    assert client.get(ADMIN_FREEZE_URL).status_code == 403
    _run_admin_action(client, "iniciar_congelacion")
    assert read_state() == State.OFF


def test_freeze_row_cannot_be_edited_or_deleted_from_admin(client, superuser):
    client.force_login(superuser)
    response = client.post(f"{ADMIN_FREEZE_URL}1/delete/", {"post": "yes"})
    assert response.status_code == 403
    assert OperationsFreeze.objects.filter(pk=1).exists()
