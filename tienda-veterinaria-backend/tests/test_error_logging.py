"""Los errores inesperados quedan registrados con su traza y el cliente solo recibe un mensaje genérico."""

import logging

import pytest
from rest_framework.test import APIClient

from carrito import views as cart_views
from pedidos.test_support import make_product
from productos.exceptions import ImageUploadError
from productos.models import ImagenProducto
from productos.services import ImageService

pytestmark = pytest.mark.django_db


def test_an_unexpected_error_in_a_view_is_logged_with_its_traceback(monkeypatch, caplog):
    def boom(self, request):
        raise RuntimeError("detalle interno")

    monkeypatch.setattr(cart_views.CartView, "_get_cart_from_request", boom)
    with caplog.at_level(logging.ERROR, logger="carrito"):
        response = APIClient().get("/api/carrito/cart/")
    assert response.status_code == 500
    assert "detalle interno" not in response.content.decode()
    record = next(r for r in caplog.records if r.name == "carrito.views")
    assert record.exc_info and "detalle interno" in str(record.exc_info[1])


def test_an_image_failure_does_not_reveal_the_internal_error(monkeypatch, caplog):
    product = make_product("Collar")

    def boom(**kwargs):
        raise RuntimeError("credenciales de cloudinary: <REDACTED>")

    monkeypatch.setattr(ImagenProducto.objects, "create", boom)
    with caplog.at_level(logging.ERROR, logger="productos"), pytest.raises(ImageUploadError) as error:
        ImageService.upload_image(product.id, imagen=None)
    assert "credenciales" not in error.value.message and error.value.message.endswith("No se pudo subir la imagen")
    assert any(r.name == "productos.services" and r.exc_info for r in caplog.records)
