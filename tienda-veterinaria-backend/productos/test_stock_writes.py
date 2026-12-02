"""Escrituras de stock desde administración: nunca pisan un descuento concurrente (SQLite)."""

import json
from io import StringIO

import pytest
from django.contrib.admin.sites import site
from django.core.management import call_command
from django.test import RequestFactory

from pedidos.test_support import api_client, make_product, make_user
from productos.models import Producto
from productos.services import ProductService

pytestmark = pytest.mark.django_db


@pytest.fixture
def staff():
    account = make_user("stock_admin")
    account.is_staff = account.is_superuser = True
    account.save()
    return account


@pytest.fixture
def product():
    return make_product("Pienso stock", price="10.00", stock=10, sku="STOCK-1")


def url(product):
    return f"/api/productos/admin/items/{product.slug}/"


def sold(product, units):
    """Una venta concurrente: el descuento atómico que hace el webhook."""
    ProductService.decrease_stock(product.pk, units)


def stock_of(product):
    return Producto.objects.values_list("stock", flat=True).get(pk=product.pk)


def test_changing_the_stock_with_the_loaded_value_applies_it(staff, product):
    response = api_client(staff).patch(url(product), {"stock": 15, "expected_stock": 10}, format="json")
    assert response.status_code == 200 and stock_of(product) == 15
    assert "expected_stock" not in response.json()


def test_a_stale_stock_change_is_a_409_and_nothing_of_the_request_is_saved(staff, product):
    sold(product, 2)
    response = api_client(staff).patch(
        url(product), {"stock": 15, "expected_stock": 10, "nombre": "Nombre nuevo"}, format="json"
    )
    assert response.status_code == 409
    product.refresh_from_db()
    assert (product.stock, product.nombre) == (8, "Pienso stock")


def test_saving_other_fields_with_the_unchanged_loaded_stock_keeps_the_sale(staff, product):
    sold(product, 2)
    response = api_client(staff).patch(
        url(product), {"stock": 10, "expected_stock": 10, "nombre": "Nombre nuevo"}, format="json"
    )
    assert response.status_code == 200
    product.refresh_from_db()
    assert (product.stock, product.nombre) == (8, "Nombre nuevo")


def test_a_patch_without_stock_never_writes_the_stock_column(staff, product):
    sold(product, 3)
    assert api_client(staff).patch(url(product), {"nombre": "Otro"}, format="json").status_code == 200
    assert stock_of(product) == 7


@pytest.mark.parametrize("method", ["patch", "put"])
def test_a_panel_without_expected_stock_can_still_save_when_the_stock_is_unchanged(staff, product, method):
    body = {"nombre": "Panel antiguo", "precio": "10.00", "stock": 10}
    assert getattr(api_client(staff), method)(url(product), body, format="json").status_code == 200
    product.refresh_from_db()
    assert (product.stock, product.nombre) == (10, "Panel antiguo")


@pytest.mark.parametrize("method", ["patch", "put"])
def test_a_stock_change_without_expected_stock_is_refused_without_saving(staff, product, method):
    body = {"nombre": "No se guarda", "precio": "10.00", "stock": 15}
    response = getattr(api_client(staff), method)(url(product), body, format="json")
    assert response.status_code == 400
    product.refresh_from_db()
    assert (product.stock, product.nombre) == (10, "Pienso stock")


def test_put_applies_the_same_optimistic_check(staff, product):
    client = api_client(staff)
    body = {"nombre": "PUT", "precio": "10.00", "stock": 12, "expected_stock": 10}
    assert client.put(url(product), body, format="json").status_code == 200 and stock_of(product) == 12
    sold(product, 2)
    body = {"nombre": "PUT 2", "precio": "10.00", "stock": 20, "expected_stock": 12}
    assert client.put(url(product), body, format="json").status_code == 409
    product.refresh_from_db()
    assert (product.stock, product.nombre) == (10, "PUT")


def test_negative_stock_is_still_rejected(staff, product):
    response = api_client(staff).patch(url(product), {"stock": -1, "expected_stock": 10}, format="json")
    assert response.status_code == 400 and stock_of(product) == 10


def test_creating_a_product_sets_its_initial_stock(staff):
    body = {"nombre": "Nuevo", "precio": "5.00", "stock": 7, "sku": "NEW-1"}
    response = api_client(staff).post("/api/productos/admin/items/", body, format="json")
    assert response.status_code == 201 and Producto.objects.get(nombre="Nuevo").stock == 7


def test_django_admin_shows_the_stock_read_only_when_editing_but_not_when_creating(staff, product):
    model_admin = site._registry[Producto]
    request = RequestFactory().get("/")
    request.user = staff
    assert "stock" in model_admin.get_readonly_fields(request, product)
    assert "stock" not in model_admin.get_readonly_fields(request, None)


def test_django_admin_change_never_writes_the_stock_column(staff, product):
    from django.test import Client

    client = Client()
    client.force_login(staff)
    stale = Producto.objects.get(pk=product.pk)  # el formulario se cargó con stock 10
    sold(product, 4)
    model_admin = site._registry[Producto]
    request = RequestFactory().post("/")
    request.user = staff
    form = model_admin.get_form(request, stale)(
        instance=stale,
        data={
            "nombre": "Admin Django", "slug": stale.slug, "descripcion_corta": "", "descripcion_larga": "x",
            "precio": "10.00", "categoria": stale.categoria_id, "marca": "", "tipo_mascota": stale.tipo_mascota or "otros",
            "sku": stale.sku, "is_active": "on",
        },
    )
    assert form.is_valid(), form.errors
    model_admin.save_model(request, form.save(commit=False), form, change=True)
    product.refresh_from_db()
    assert (product.stock, product.nombre) == (6, "Admin Django")


def write_import(tmp_path, stock):
    data_dir = tmp_path / "backend" / "data" / "products_db"
    data_dir.mkdir(parents=True)
    item = {"nombre": "Pienso stock", "sku": "STOCK-1", "precio": "10.00", "stock": stock}
    (data_dir / "productos_todos.json").write_text(json.dumps([item]), encoding="utf-8")


def test_import_keeps_the_stock_of_existing_products_by_default(product, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    write_import(tmp_path, stock=99)
    sold(product, 1)
    call_command("migrate_products_from_json", stdout=StringIO())
    assert stock_of(product) == 9


def test_import_overwrites_the_stock_only_when_asked(product, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    write_import(tmp_path, stock=99)
    call_command("migrate_products_from_json", "--overwrite-stock", stdout=StringIO())
    assert stock_of(product) == 99


def test_import_sets_the_stock_of_new_products(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    write_import(tmp_path, stock=12)
    call_command("migrate_products_from_json", stdout=StringIO())
    assert Producto.objects.get(sku="STOCK-1").stock == 12


def test_put_saving_other_fields_after_a_sale_keeps_it(staff, product, monkeypatch):
    from productos import selectors

    original = selectors.get_product_by_id

    def load_then_sell(product_id):
        loaded = original(product_id)  # instancia cargada con stock 10
        sold(product, 2)  # venta entre la carga y el guardado
        return loaded

    monkeypatch.setattr(selectors, "get_product_by_id", load_then_sell)
    body = {"nombre": "PUT tras venta", "precio": "10.00", "stock": 10, "expected_stock": 10}
    assert api_client(staff).put(url(product), body, format="json").status_code == 200
    product.refresh_from_db()
    assert (product.stock, product.nombre) == (8, "PUT tras venta")
