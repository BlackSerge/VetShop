"""Cifras del panel: los ingresos de una línea de pedido son precio × cantidad, no solo el precio unitario."""

from decimal import Decimal

import pytest

from pedidos import selectors
from pedidos.models import Order, OrderItem
from pedidos.test_support import make_product, make_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def paid_order():
    user = make_user("dash_buyer")
    pienso = make_product("Pienso", price="10.00")
    collar = make_product("Collar", price="4.50")
    order = Order.objects.create(
        user=user, full_name="Ana Pérez", email=user.email, address="Calle 1", city="Madrid",
        postal_code="28001", status="PAID", total=Decimal("39.00"),
    )
    OrderItem.objects.create(order=order, product=pienso, price=Decimal("10.00"), quantity=3)
    OrderItem.objects.create(order=order, product=collar, price=Decimal("4.50"), quantity=2)
    return order


def test_top_products_revenue_multiplies_by_quantity(paid_order):
    rows = {r["product__nombre"]: r for r in selectors.get_top_products_sold()}
    assert rows["Pienso"]["total_quantity"] == 3 and rows["Pienso"]["total_revenue"] == Decimal("30.00")
    assert rows["Collar"]["total_revenue"] == Decimal("9.00")


def test_top_products_of_the_period_multiply_by_quantity(paid_order):
    rows = {r["product__nombre"]: r for r in selectors.get_top_products_sold_period(days=30)}
    assert rows["Pienso"]["total_revenue"] == Decimal("30.00")


def test_sales_by_category_add_up_to_the_paid_total(paid_order):
    rows = selectors.get_sales_by_category_period(days=30)
    assert sum(r["total_sales"] for r in rows) == paid_order.total


@pytest.mark.parametrize(
    "current, previous, expected",
    [(150, 100, 50.0), (50, 100, -50.0), (100, 100, 0.0), (80, 0, None), (0, 0, None)],
)
def test_growth_is_none_without_a_previous_period(current, previous, expected):
    assert selectors.calculate_growth_percentage(current, previous) == expected


def test_the_orders_trend_counts_paid_orders_like_the_orders_figure(paid_order):
    Order.objects.create(
        user=paid_order.user, full_name="Ana Pérez", email=paid_order.email, address="Calle 1", city="Madrid",
        postal_code="28001", status="PENDING", total=Decimal("5.00"),
    )
    assert selectors.get_period_metrics(30)["orders"] == 1
