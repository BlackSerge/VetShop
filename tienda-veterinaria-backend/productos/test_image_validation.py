"""Imágenes de producto subidas desde administración: solo imágenes y de tamaño acotado."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from productos.serializers import MAX_IMAGE_BYTES, ImagenProductoAdminSerializer
from pedidos.test_support import make_product

pytestmark = pytest.mark.django_db

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def validate(upload):
    product = make_product("P", price="10.00", stock=1)
    serializer = ImagenProductoAdminSerializer(data={"producto": product.pk, "imagen": upload})
    return serializer.is_valid(), serializer.errors


@pytest.mark.parametrize("name", ["foto.png", "foto.JPG", "foto.jpeg", "foto.webp"])
def test_allowed_images_are_accepted(name):
    valid, errors = validate(SimpleUploadedFile(name, PNG, content_type="image/png"))
    assert valid, errors


@pytest.mark.parametrize(
    "name, content_type",
    [("script.html", "text/html"), ("malware.exe", "application/octet-stream"), ("foto.svg", "image/svg+xml"), ("sin_extension", "image/png")],
)
def test_other_file_types_are_rejected(name, content_type):
    valid, errors = validate(SimpleUploadedFile(name, PNG, content_type=content_type))
    assert not valid and "imagen" in errors


def test_a_disguised_file_is_rejected_by_its_declared_type():
    valid, errors = validate(SimpleUploadedFile("foto.png", b"<html></html>", content_type="text/html"))
    assert not valid and "imagen" in errors


def test_an_image_over_the_size_limit_is_rejected():
    valid, errors = validate(SimpleUploadedFile("grande.png", PNG + b"0" * MAX_IMAGE_BYTES, content_type="image/png"))
    assert not valid and "imagen" in errors
