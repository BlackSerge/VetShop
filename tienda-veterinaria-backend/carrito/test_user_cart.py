"""Un usuario autenticado sin carrito recibe un carrito propio, no uno anónimo."""

import pytest

from carrito.models import Cart
from pedidos.test_support import api_client, make_product, make_user

pytestmark = pytest.mark.django_db

URL = "/api/carrito/cart/"


def test_adding_a_product_creates_the_users_own_cart():
    user = make_user("sin_carrito")
    product = make_product("P", price="10.00", stock=5)
    assert not Cart.objects.filter(user=user).exists()
    response = api_client(user).post(URL, {"product_id": product.pk, "quantity": 1}, format="json")
    assert response.status_code == 200
    cart = Cart.objects.get(user=user)
    assert cart.items.count() == 1 and not Cart.objects.filter(user__isnull=True).exists()


def test_reading_the_cart_creates_the_users_own_cart_not_an_anonymous_one():
    user = make_user("lee_carrito")
    assert api_client(user).get(URL).status_code in (200, 201)
    assert Cart.objects.filter(user=user).count() == 1
    assert not Cart.objects.filter(user__isnull=True).exists()


def test_anonymous_visitors_still_get_an_anonymous_cart():
    from rest_framework.test import APIClient

    response = APIClient().get(URL)
    assert response.status_code == 201 and Cart.objects.filter(user__isnull=True).count() == 1
