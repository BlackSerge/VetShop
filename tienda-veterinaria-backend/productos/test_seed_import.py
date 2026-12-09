"""Importación de productos de ejemplo: imágenes locales solo en desarrollo y semilla coherente."""

import json
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings as django_settings
from django.core.management import call_command

from productos.models import ImagenProducto, Producto

pytestmark = pytest.mark.django_db

SEED_DIR = Path(django_settings.BASE_DIR) / "backend" / "data" / "products_db"


def write_seed(tmp_path, images=True):
    data_dir = tmp_path / "backend" / "data" / "products_db"
    (data_dir / "images").mkdir(parents=True)
    (data_dir / "images" / "placeholder_a.svg").write_text("<svg/>", encoding="utf-8")
    item = {"nombre": "Pienso", "sku": "SEED-1", "precio": "10.00", "stock": 5}
    if images:
        item["imagenes"] = [{"imagen": "placeholder_a.svg", "alt_text": "Ejemplo", "is_feature": True, "order": 1}]
    (data_dir / "productos_todos.json").write_text(json.dumps([item]), encoding="utf-8")


@pytest.fixture
def dev(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.DEBUG = True
    return tmp_path


def run_import(*args):
    call_command("migrate_products_from_json", *args, stdout=StringIO())


def test_in_development_the_example_image_is_copied_and_linked_by_absolute_url(dev):
    write_seed(dev)
    run_import()
    image = Producto.objects.get(sku="SEED-1").imagenes.get()
    assert image.imagen.format == "svg" and image.imagen.public_id.endswith("seed/placeholder_a")
    assert (dev / "media" / "seed" / "placeholder_a.svg").is_file()


def test_the_media_base_url_can_be_changed(dev):
    write_seed(dev)
    run_import("--media-base-url", "http://127.0.0.1:9000/")
    image = Producto.objects.get(sku="SEED-1").imagenes.get()
    assert image.imagen.public_id.startswith("http://127.0.0.1:9000/media/seed/")


def test_importing_twice_does_not_duplicate_the_images(dev):
    write_seed(dev)
    run_import()
    run_import()
    assert ImagenProducto.objects.count() == 1


def test_an_existing_product_without_images_gets_them(dev):
    Producto.objects.create(nombre="Pienso", slug="pienso", sku="SEED-1", precio="10.00", stock=5)
    write_seed(dev)
    run_import()
    assert ImagenProducto.objects.filter(producto__sku="SEED-1").count() == 1


def test_an_existing_product_with_images_keeps_them(dev):
    write_seed(dev)
    run_import()
    ImagenProducto.objects.update(alt_text="Subida por el administrador")
    run_import()
    assert ImagenProducto.objects.get().alt_text == "Subida por el administrador"


def test_without_debug_no_image_is_copied_or_linked(dev, settings):
    settings.DEBUG = False
    write_seed(dev)
    run_import()
    assert Producto.objects.filter(sku="SEED-1").exists()
    assert ImagenProducto.objects.count() == 0
    assert not (dev / "media").exists()


def test_the_shipped_seed_is_consistent():
    products = json.loads((SEED_DIR / "productos_todos.json").read_text(encoding="utf-8"))["results"]
    skus = [p["sku"] for p in products]
    assert len(products) >= 12 and len(set(skus)) == len(skus)
    assert any(p["is_featured"] for p in products)
    for product in products:
        assert product["imagenes"], product["sku"]
        for image in product["imagenes"]:
            assert (SEED_DIR / "images" / image["imagen"]).is_file(), image["imagen"]


def test_the_api_returns_the_full_url_of_a_local_image_with_its_extension(dev):
    from rest_framework.test import APIClient

    write_seed(dev)
    run_import()
    body = APIClient().get("/api/productos/items/").json()
    product = next(p for p in body["results"] if p["sku"] == "SEED-1")
    assert product["imagenes"][0]["imagen"] == "http://localhost:8000/media/seed/placeholder_a.svg"


def test_the_cart_returns_the_full_url_of_a_local_image_with_its_extension(dev):
    from pedidos.test_support import api_client, make_user

    write_seed(dev)
    run_import()
    product = Producto.objects.get(sku="SEED-1")
    client = api_client(make_user("seed_buyer"))
    client.post("/api/carrito/cart/", {"product_id": product.pk, "quantity": 1}, format="json")
    cart = client.get("/api/carrito/cart/").json()
    assert cart["items"][0]["product_main_image"] == "http://localhost:8000/media/seed/placeholder_a.svg"
