"""Un producto ya vendido no se borra: sus líneas de pedido son el historial de compras."""

from decimal import Decimal

import pytest

from pedidos.models import Order, OrderItem
from pedidos.test_support import api_client, make_product, make_user
from productos.models import Producto

pytestmark = pytest.mark.django_db


@pytest.fixture
def staff():
    user = make_user("delete_staff")
    user.is_staff = True
    user.save()
    return user


def url(product):
    return f"/api/productos/admin/items/{product.slug}/"


def test_a_sold_product_cannot_be_deleted_and_keeps_its_order_lines(staff):
    product = make_product("Vendido", price="10.00")
    order = Order.objects.create(
        user=make_user("delete_buyer"), full_name="Ana Pérez", email="a@example.invalid", address="Calle 1",
        city="Madrid", postal_code="28001", status="PAID", total=Decimal("20.00"),
    )
    OrderItem.objects.create(order=order, product=product, price=Decimal("10.00"), quantity=2)

    response = api_client(staff).delete(url(product))

    assert response.status_code == 409 and "desactív" in response.json()["detail"]
    assert Producto.objects.filter(pk=product.pk).exists()
    assert OrderItem.objects.filter(order=order).count() == 1


def test_a_product_without_sales_can_be_deleted(staff):
    product = make_product("Sin ventas", price="10.00")
    assert api_client(staff).delete(url(product)).status_code == 204
    assert not Producto.objects.filter(pk=product.pk).exists()
