"""Orden del catálogo público: solo campos de una lista blanca."""

import pytest
from rest_framework.test import APIClient

from pedidos.test_support import make_product

pytestmark = pytest.mark.django_db

URL = "/api/productos/items/"


@pytest.fixture
def products():
    return [make_product("Beta", price="20.00", stock=3), make_product("Alfa", price="10.00", stock=5)]


def names(response):
    data = response.json()
    return [item["nombre"] for item in (data["results"] if isinstance(data, dict) else data)]


@pytest.mark.parametrize("ordering, expected", [("nombre", ["Alfa", "Beta"]), ("-nombre", ["Beta", "Alfa"]), ("effective_price", ["Alfa", "Beta"]), ("-effective_price", ["Beta", "Alfa"])])
def test_allowed_orderings_work(products, ordering, expected):
    assert names(APIClient().get(URL, {"ordering": ordering})) == expected


@pytest.mark.parametrize("ordering", ["reviews__user__email", "reviews__user__password", "-categoria__descripcion", "no_existe", "nombre;DROP"])
def test_other_orderings_are_ignored_without_errors(products, ordering):
    response = APIClient().get(URL, {"ordering": ordering})
    assert response.status_code == 200
    assert names(response) == names(APIClient().get(URL))  # orden por defecto
