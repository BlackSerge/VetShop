"""Eliminar una cuenta la anonimiza: se van los datos personales y se quedan los pedidos y los pagos."""

from decimal import Decimal

import pytest
from django.db.models import ProtectedError
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from carrito.models import Cart, CartItem
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import Order, PaymentAttempt
from pedidos.services import PaymentService
from pedidos.test_support import FakeStripeAPI, api_client
from productos.models import Categoria, Producto, Review
from usuarios.models import CustomUser, UserActivityLog

pytestmark = pytest.mark.django_db

PASSWORD = "Borrar#Pass123"
PROFILE_URL = "/api/cuentas/perfil/"
SHIPPING = {"name": "Ana Pérez", "address": {"line1": "Calle 1", "city": "Ciudad", "postal_code": "10100"}}


@pytest.fixture
def product():
    category = Categoria.objects.create(nombre="Alimentos", slug="alimentos")
    return Producto.objects.create(nombre="Pienso", precio=Decimal("20.00"), stock=10, categoria=category)


@pytest.fixture
def customer(product):
    user = CustomUser.objects.create_user(
        username="ana", email="ana@example.invalid", password=PASSWORD, first_name="Ana", last_name="Pérez", is_vip=True
    )
    cart = Cart.objects.create(user=user)
    CartItem.objects.create(cart=cart, product=product, quantity=1, price=Decimal("20.00"))
    Review.objects.create(product=product, user=user, rating=5, comment="Muy bueno")
    UserActivityLog.objects.create(user=user, action="LOGIN", ip_address="203.0.113.7")
    Order.objects.create(user=user, full_name="Ana Pérez", email="ana@example.invalid", address="Calle 1",
                         city="Ciudad", postal_code="10100", total=Decimal("20.00"), status="PAID")
    return user


@pytest.fixture
def staff():
    return CustomUser.objects.create_user(username="staff", email="staff@example.invalid", password=PASSWORD, is_staff=True)


def assert_anonymized(user_pk):
    user = CustomUser.objects.get(pk=user_pk)
    assert user.username == f"borrado-{user_pk}"
    assert user.email == f"borrado-{user_pk}@borrado.invalid"
    assert (user.first_name, user.last_name) == ("", "")
    assert not user.is_active and not user.is_staff and not user.is_superuser and not user.is_vip
    assert not user.has_usable_password()
    assert not Cart.objects.filter(user_id=user_pk).exists()
    assert not Review.objects.filter(user_id=user_pk).exists()
    logs = list(UserActivityLog.objects.filter(user_id=user_pk))
    assert [log.action for log in logs] == ["ACCOUNT_DELETED"] and logs[0].ip_address is None
    # El pedido sigue ahí, con sus datos de envío.
    order = Order.objects.get(user_id=user_pk)
    assert order.full_name == "Ana Pérez" and order.total == Decimal("20.00")


def test_deleting_your_own_account_anonymizes_it_and_keeps_the_orders(customer):
    response = api_client(customer).delete(PROFILE_URL, {"current_password": PASSWORD}, format="json")
    assert response.status_code == 204
    assert_anonymized(customer.pk)


def test_an_admin_deleting_an_account_anonymizes_it(customer, staff):
    assert api_client(staff).delete(f"/api/cuentas/admin/users/{customer.pk}/").status_code == 204
    assert_anonymized(customer.pk)
    assert UserActivityLog.objects.get(user=customer).details == f"Cuenta eliminada por el administrador {staff.pk}"


def test_the_sessions_of_a_deleted_account_stop_working(customer):
    refresh = RefreshToken.for_user(customer)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")
    assert client.get(PROFILE_URL).status_code == 200

    client.delete(PROFILE_URL, {"current_password": PASSWORD}, format="json")

    assert client.get(PROFILE_URL).status_code == 401
    token = OutstandingToken.objects.get(jti=refresh["jti"])
    assert BlacklistedToken.objects.filter(token=token).exists()
    assert APIClient().post("/api/cuentas/token/refresh/", {"refresh": str(refresh)}, format="json").status_code == 401


def test_a_payment_whose_webhook_arrives_after_the_deletion_still_creates_its_order(customer, monkeypatch):
    stripe_api = FakeStripeAPI().install(monkeypatch)
    PaymentService.create_payment_intent(customer.id)
    attempt = PaymentAttempt.objects.get(user=customer)

    api_client(customer).delete(PROFILE_URL, {"current_password": PASSWORD}, format="json")
    paid = stripe_api.succeed(stripe_api.last_intent["id"], shipping=SHIPPING, receipt_email="ana@example.invalid")
    result = process_payment_succeeded(paid)

    order = Order.objects.get(pk=result.order_id)
    assert order.user_id == customer.pk and order.stripe_payment_intent_id == paid["id"]
    attempt.refresh_from_db()
    assert attempt.order_id == order.pk


def test_a_user_with_orders_cannot_be_hard_deleted(customer):
    with pytest.raises(ProtectedError):
        CustomUser.objects.get(pk=customer.pk).delete()
    assert Order.objects.filter(user_id=customer.pk).exists()
