"""Un X-Cart-Session sin carrito no rompe el carrito: se crea uno nuevo."""

import uuid

import pytest
from rest_framework.test import APIClient

from pedidos.test_support import make_product

pytestmark = pytest.mark.django_db

STALE = {"HTTP_X_CART_SESSION": str(uuid.uuid4())}


def test_adding_a_product_with_a_stale_session_key_creates_a_new_cart():
    product = make_product("Pienso", stock=10, sku="STALE-1")
    response = APIClient().post("/api/carrito/cart/", {"product_id": product.pk, "quantity": 1}, format="json", **STALE)
    assert response.status_code == 200
    assert response["X-Cart-Session"] != STALE["HTTP_X_CART_SESSION"]
    assert len(response.json()["items"]) == 1


def test_getting_the_cart_with_a_stale_session_key_creates_a_new_cart():
    response = APIClient().get("/api/carrito/cart/", **STALE)
    assert response.status_code == 201
    assert response["X-Cart-Session"] != STALE["HTTP_X_CART_SESSION"]


def test_a_business_error_before_the_cart_exists_is_not_a_500():
    response = APIClient().post("/api/carrito/cart/", {"product_id": 999999, "quantity": 1}, format="json", **STALE)
    assert response.status_code == 404


def test_clearing_a_cart_that_is_already_empty_returns_the_empty_cart():
    """Tras un pago el webhook ya vació el carrito y la página de éxito lo vacía otra vez."""
    from pedidos.test_support import api_client, make_user

    client = api_client(make_user("buyer_after_payment"))
    client.get("/api/carrito/cart/")
    response = client.delete("/api/carrito/cart/")
    assert response.status_code == 200
    assert response.json()["items"] == []
