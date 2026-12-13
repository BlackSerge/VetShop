"""Un precio de oferta solo es oferta si es menor que el precio: si no, la tienda cobraría más de lo anunciado."""

from decimal import Decimal

import pytest

from pedidos.test_support import api_client, make_product, make_user
from productos.models import Categoria, Producto

pytestmark = pytest.mark.django_db

LIST = "/api/productos/admin/items/"


@pytest.fixture
def staff():
    user = make_user("offer_staff")
    user.is_staff = True
    user.save()
    return user


def new_product(**overrides):
    category, _ = Categoria.objects.get_or_create(slug="cat-oferta", defaults={"nombre": "Cat oferta"})
    body = {"nombre": "Oferta QA", "precio": "10.00", "stock": 5, "categoria": category.pk, "tipo_mascota": "perro"}
    body.update(overrides)
    return body


@pytest.mark.parametrize("offer", ["12.00", "10.00"])
def test_an_offer_not_below_the_price_is_rejected_on_create(staff, offer):
    response = api_client(staff).post(LIST, new_product(precio_oferta=offer), format="json")
    assert response.status_code == 400 and "precio_oferta" in response.json()
    assert not Producto.objects.filter(nombre="Oferta QA").exists()


def test_a_real_offer_is_accepted(staff):
    response = api_client(staff).post(LIST, new_product(precio_oferta="8.00"), format="json")
    assert response.status_code == 201
    assert Producto.objects.get(nombre="Oferta QA").get_precio_actual == Decimal("8.00")


def test_lowering_the_price_below_the_current_offer_is_rejected(staff):
    product = make_product("Con oferta", price="10.00", offer="8.00")
    response = api_client(staff).patch(f"{LIST}{product.slug}/", {"precio": "7.00"}, format="json")
    product.refresh_from_db()
    assert response.status_code == 400 and product.precio == Decimal("10.00")


def test_removing_the_offer_is_allowed(staff):
    product = make_product("Sin oferta", price="10.00", offer="8.00")
    response = api_client(staff).patch(f"{LIST}{product.slug}/", {"precio_oferta": None}, format="json")
    product.refresh_from_db()
    assert response.status_code == 200 and product.precio_oferta is None
