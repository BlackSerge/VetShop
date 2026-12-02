"""Listado de pedidos para administración: filtros y validación de parámetros."""

from decimal import Decimal

import pytest

from pedidos.models import Order
from pedidos.test_support import api_client, make_user

URL = "/api/pedidos/admin/orders/"


def make_order(user, status="PENDING"):
    return Order.objects.create(
        user=user, full_name="Ana", email=user.email, address="Calle 1", city="Madrid", postal_code="28001",
        status=status, total=Decimal("10.00"),
    )


@pytest.fixture
def staff():
    account = make_user("order_admin")
    account.is_staff = True
    account.save()
    return account


@pytest.fixture
def orders():
    first, second = make_user("order_first"), make_user("order_second")
    return {"first": first, "second": second, "paid": make_order(first, "PAID"), "pending": make_order(second)}


def ids(response):
    return sorted(item["id"] for item in response.json())


@pytest.mark.parametrize("bad", ["abc", "1.5", "-", "1;2", " ", "9" * 40])
def test_non_numeric_user_id_is_a_400_not_a_server_error(staff, orders, bad):
    response = api_client(staff).get(URL, {"user_id": bad})
    assert response.status_code == 400


def test_numeric_user_id_filters_by_user(staff, orders):
    response = api_client(staff).get(URL, {"user_id": orders["first"].id})
    assert response.status_code == 200 and ids(response) == [orders["paid"].id]


def test_unknown_numeric_user_id_returns_an_empty_list(staff, orders):
    response = api_client(staff).get(URL, {"user_id": 987654})
    assert response.status_code == 200 and response.json() == []


def test_status_and_user_id_filters_combine(staff, orders):
    other_paid = make_order(orders["second"], "PAID")
    client = api_client(staff)
    assert ids(client.get(URL, {"status": "PAID", "user_id": orders["second"].id})) == [other_paid.id]
    assert ids(client.get(URL, {"status": "PAID"})) == sorted([orders["paid"].id, other_paid.id])


def test_an_invalid_user_id_is_rejected_even_with_a_status_filter(staff, orders):
    assert api_client(staff).get(URL, {"status": "PAID", "user_id": "abc"}).status_code == 400


def test_without_filters_all_orders_are_listed(staff, orders):
    assert ids(api_client(staff).get(URL)) == sorted([orders["paid"].id, orders["pending"].id])


def test_only_administrators_can_list_orders(orders):
    assert api_client(orders["first"]).get(URL, {"user_id": "abc"}).status_code == 403
