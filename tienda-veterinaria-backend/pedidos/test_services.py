
import pytest
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.db import transaction

from carrito.models import Cart, CartItem
from productos.models import Producto
from usuarios.models import UserActivityLog
from .models import Order, OrderItem
from .fulfillment import process_payment_succeeded
from .services import OrderService, PaymentService
from .test_support import FakeStripeAPI
from .exceptions import (
    CartEmptyError,
    InvalidAddressError,
    InvalidOrderStatusError,
)

User = get_user_model()



@pytest.fixture
def test_user(db):
    return User.objects.create_user(
        username="testuser",
        email="test@example.com",
        password="TestPassword123!",
        first_name="John",
        last_name="Doe",
    )


@pytest.fixture
def admin_user(db):
    return User.objects.create_superuser(
        username="admin",
        email="admin@example.com",
        password="AdminPassword123!",
    )


@pytest.fixture
def test_product(db):
    from productos.models import Categoria

    category = Categoria.objects.create(nombre="Test Category", slug="test-category")
    return Producto.objects.create(
        nombre="Test Product",
        precio=Decimal("100.00"),
        precio_oferta=Decimal("80.00"),
        stock=50,
        categoria=category,
    )


@pytest.fixture
def test_cart(db, test_user, test_product):
    cart = Cart.objects.create(user=test_user)
    CartItem.objects.create(cart=cart, product=test_product, quantity=2, price=Decimal("80.00"))
    return cart



@pytest.mark.django_db
def test_validate_shipping_address_success():
    OrderService.validate_shipping_address(
        full_name="John Doe",
        email="john@example.com",
        address="123 Main St",
        city="Springfield",
        postal_code="12345",
    )
  

@pytest.mark.django_db
def test_validate_shipping_address_missing_field():
    with pytest.raises(InvalidAddressError):
        OrderService.validate_shipping_address(
            full_name="",  # Vacío
            email="john@example.com",
            address="123 Main St",
            city="Springfield",
            postal_code="12345",
        )




@pytest.mark.django_db
def test_extract_shipping_from_intent_with_shipping_data():
    intent = {
        "id": "pi_test",
        "shipping": {
            "name": "John Doe",
            "address": {
                "line1": "123 Main St",
                "city": "Springfield",
                "postal_code": "12345",
            },
        },
        "receipt_email": "john@example.com",
    }

    result = OrderService.extract_shipping_from_payment_intent(intent)

    assert result["full_name"] == "John Doe"
    assert result["address"] == "123 Main St"
    assert result["city"] == "Springfield"
    assert result["postal_code"] == "12345"


@pytest.mark.django_db
def test_extract_shipping_from_intent_fallback_to_charges():
    intent = {
        "id": "pi_test",
        "receipt_email": "john@example.com",
        "charges": {
            "data": [
                {
                    "billing_details": {
                        "name": "Jane Smith",
                        "email": "jane@example.com",
                        "address": {
                            "line1": "456 Oak Ave",
                            "city": "Shelbyville",
                            "postal_code": "54321",
                        },
                    }
                }
            ]
        },
    }

    result = OrderService.extract_shipping_from_payment_intent(intent)

    assert result["full_name"] == "Jane Smith"
    assert result["address"] == "456 Oak Ave"




@pytest.fixture
def stripe_api(monkeypatch):
    return FakeStripeAPI().install(monkeypatch)


SHIPPING = {"name": "John Doe", "address": {"line1": "123 Main St", "city": "Springfield", "postal_code": "12345"}}


def _pay(stripe_api, user, **paid_kwargs):
    """Crea el pago por la vía real y simula el cobro y el webhook. Devuelve (PaymentIntent cobrado, resultado)."""
    PaymentService.create_payment_intent(user.id)
    paid = stripe_api.succeed(stripe_api.last_intent["id"], **paid_kwargs)
    return paid, process_payment_succeeded(paid)


@pytest.mark.django_db
def test_create_order_from_payment_success(test_user, test_cart, test_product, stripe_api):
    paid, result = _pay(stripe_api, test_user, shipping=SHIPPING, receipt_email="john@example.com")

    order = Order.objects.get(pk=result.order_id)
    assert order.id is not None
    assert order.status == "PAID"
    assert order.stripe_payment_intent_id == paid["id"]
    assert order.total == Decimal("160.00")  # 2 * $80
    assert order.items.count() == 1
    assert order.items.first().quantity == 2
    assert order.address == "123 Main St" and order.email == "john@example.com"

    test_product.refresh_from_db()
    assert test_product.stock == 48  # 50 - 2


@pytest.mark.django_db
def test_create_order_from_payment_duplicate_prevention(test_user, test_cart, test_product, stripe_api):
    paid, first = _pay(stripe_api, test_user, shipping=SHIPPING)
    assert first.order_id is not None

    CartItem.objects.create(cart=test_cart, product=test_product, quantity=1, price=Decimal("80.00"))

    # El mismo PaymentIntent entregado otra vez no crea otro pedido ni vuelve a descontar stock.
    again = process_payment_succeeded(paid)
    assert again.order_id == first.order_id
    assert Order.objects.filter(stripe_payment_intent_id=paid["id"]).count() == 1
    test_product.refresh_from_db()
    assert test_product.stock == 48


@pytest.mark.django_db
def test_create_order_empty_cart(test_user, test_product, stripe_api):
    Cart.objects.create(user=test_user)

    with pytest.raises(CartEmptyError):
        PaymentService.create_payment_intent(test_user.id)
    assert stripe_api.calls == []


@pytest.mark.django_db
def test_vip_upgrade_automatic(test_user, test_cart, test_product, stripe_api):
    test_product.precio_oferta = Decimal("1000.00")
    test_product.save()

    test_cart.items.all().delete()
    CartItem.objects.create(
        cart=test_cart, product=test_product, quantity=1, price=Decimal("1000.00")
    )

    assert test_user.is_vip is False

    _pay(stripe_api, test_user)

    test_user.refresh_from_db()
    assert test_user.is_vip is True

    activity = UserActivityLog.objects.filter(user=test_user, action="VIP_UPGRADE").last()
    assert activity is not None



@pytest.mark.django_db
def test_update_order_status_success(test_user, test_cart):

    order = Order.objects.create(
        user=test_user,
        full_name="John Doe",
        email="john@example.com",
        address="123 Main St",
        city="Springfield",
        postal_code="12345",
        total=Decimal("100.00"),
        status="PENDING",
    )

    updated_order = OrderService.update_order_status(order.id, "PAID")

    assert updated_order.status == "PAID"

    activity = UserActivityLog.objects.filter(
        user=test_user, action="ORDER_STATUS_UPDATE"
    ).last()
    assert activity is not None


@pytest.mark.django_db
def test_update_order_status_invalid(test_user):
    order = Order.objects.create(
        user=test_user,
        full_name="John Doe",
        email="john@example.com",
        address="123 Main St",
        city="Springfield",
        postal_code="12345",
        total=Decimal("100.00"),
        status="PENDING",
    )

    with pytest.raises(InvalidOrderStatusError):
        OrderService.update_order_status(order.id, "INVALID_STATUS")


@pytest.mark.django_db
def test_cancel_order_success(test_user, test_product):
    order = Order.objects.create(
        user=test_user,
        full_name="John Doe",
        email="john@example.com",
        address="123 Main St",
        city="Springfield",
        postal_code="12345",
        total=Decimal("160.00"),
        status="PENDING",
    )

    OrderItem.objects.create(
        order=order, product=test_product, price=Decimal("80.00"), quantity=2
    )

    initial_stock = test_product.stock

    cancelled_order = OrderService.cancel_order(order.id)

    assert cancelled_order.status == "CANCELLED"

    test_product.refresh_from_db()
    assert test_product.stock == initial_stock + 2


@pytest.mark.django_db
def test_cancel_order_not_pending(test_user):

    order = Order.objects.create(
        user=test_user,
        full_name="John Doe",
        email="john@example.com",
        address="123 Main St",
        city="Springfield",
        postal_code="12345",
        total=Decimal("100.00"),
        status="PAID",  # Ya pagada
    )

    with pytest.raises(InvalidOrderStatusError):
        OrderService.cancel_order(order.id)




@pytest.mark.django_db
def test_verify_webhook_signature_invalid():
   
    from .exceptions import StripeWebhookError

    payload = b'{"type": "payment_intent.succeeded"}'
    invalid_sig = "invalid_signature_header"

    with pytest.raises(StripeWebhookError):
        PaymentService.verify_webhook_signature(payload, invalid_sig)


BILLING = {
    "name": "Jane Smith",
    "email": "jane@example.com",
    "address": {"line1": "456 Oak Ave", "city": "Shelbyville", "postal_code": "54321"},
}


def test_extract_shipping_falls_back_to_the_expanded_latest_charge():
    """Versiones actuales de la API de Stripe: sin `charges`, la facturación está en `latest_charge`."""
    intent = {"id": "pi_test", "latest_charge": {"id": "ch_1", "billing_details": BILLING}}

    result = OrderService.extract_shipping_from_payment_intent(intent)

    assert result == {
        "full_name": "Jane Smith",
        "email": "jane@example.com",
        "address": "456 Oak Ave",
        "city": "Shelbyville",
        "postal_code": "54321",
    }


def test_extract_shipping_prefers_the_shipping_address_over_the_latest_charge():
    intent = {
        "id": "pi_test",
        "shipping": {"name": "John Doe", "address": {"line1": "123 Main St", "city": "Springfield", "postal_code": "1"}},
        "latest_charge": {"billing_details": BILLING},
    }

    assert OrderService.extract_shipping_from_payment_intent(intent)["address"] == "123 Main St"


def test_extract_shipping_without_any_address_logs_a_warning(caplog):
    """En el webhook `latest_charge` es solo un id: sin dirección de envío no hay respaldo y queda registrado."""
    intent = {"id": "pi_sin_direccion", "latest_charge": "ch_123"}

    with caplog.at_level("WARNING", logger="pedidos.services"):
        result = OrderService.extract_shipping_from_payment_intent(intent)

    assert result["address"] is None
    assert "pi_sin_direccion" in caplog.text


def test_retrieving_a_payment_intent_expands_the_latest_charge(monkeypatch):
    from pedidos import stripe_gateway

    calls = []
    monkeypatch.setattr(stripe_gateway.stripe.PaymentIntent, "retrieve", lambda *a, **kw: calls.append((a, kw)))

    stripe_gateway.retrieve_payment_intent("pi_x")

    assert calls == [(("pi_x",), {"expand": ["latest_charge"], "max_network_retries": 0})]


def test_every_stripe_call_sets_the_api_key_from_the_settings(monkeypatch, settings):
    """Los comandos de gestión no importan pedidos.services, que también fija la clave al cargarse."""
    from pedidos import stripe_gateway

    settings.STRIPE_SECRET_KEY = "sk_test_desde_settings"
    monkeypatch.setattr(stripe_gateway.stripe, "api_key", None)
    monkeypatch.setattr(stripe_gateway.stripe.Refund, "create", lambda **kw: {"id": "re_x"})

    stripe_gateway.create_refund("pi_x", "clave")

    assert stripe_gateway.stripe.api_key == "sk_test_desde_settings"
