"""Escrituras de stock desde administración frente a una venta concurrente, en PostgreSQL real."""

import pytest

from pedidos.test_support import Worker, api_client, make_product, make_user, pause_after
from productos import views
from productos.models import Producto
from productos.services import ProductService

pytestmark = [pytest.mark.postgres, pytest.mark.django_db(transaction=True)]


def setup_world(name):
    admin = make_user(name)
    admin.is_staff = admin.is_superuser = True
    admin.save()
    return admin, make_product(f"Stock {name}", price="10.00", stock=10, sku=f"PG-{name}")


def patch_after_a_sale(monkeypatch, admin, product, body):
    """El administrador carga el producto (stock 10), se vende y después guarda el formulario antiguo."""
    loaded = pause_after(monkeypatch, views.ProductoAdminRetrieveUpdateDestroyAPIView, "get_object")
    saving = Worker(lambda: api_client(admin).patch(f"/api/productos/admin/items/{product.slug}/", body, format="json"))
    loaded.wait_reached()
    ProductService.decrease_stock(product.pk, 2)  # la venta, confirmada mientras el formulario seguía abierto
    loaded.release()
    saving.join()
    assert saving.error is None
    product.refresh_from_db()
    return saving.result


def test_saving_other_fields_of_a_stale_form_keeps_the_concurrent_sale(monkeypatch):
    admin, product = setup_world("pg_stock_a")
    response = patch_after_a_sale(monkeypatch, admin, product, {"nombre": "Renombrado", "stock": 10, "expected_stock": 10})
    assert response.status_code == 200
    assert (product.stock, product.nombre) == (8, "Renombrado")


def test_a_stale_absolute_stock_change_is_refused_and_saves_nothing(monkeypatch):
    admin, product = setup_world("pg_stock_b")
    response = patch_after_a_sale(monkeypatch, admin, product, {"nombre": "No", "stock": 15, "expected_stock": 10})
    assert response.status_code == 409
    assert (product.stock, product.nombre) == (8, "Stock pg_stock_b")


def test_an_old_panel_resending_the_stale_stock_is_refused_instead_of_undoing_the_sale(monkeypatch):
    admin, product = setup_world("pg_stock_c")
    response = patch_after_a_sale(monkeypatch, admin, product, {"nombre": "No", "stock": 10})
    assert response.status_code == 400
    assert (product.stock, product.nombre) == (8, "Stock pg_stock_c")


def test_concurrent_sales_and_a_valid_stock_change_never_lose_units(monkeypatch):
    admin, product = setup_world("pg_stock_d")
    client = api_client(admin)
    assert client.patch(f"/api/productos/admin/items/{product.slug}/", {"stock": 20, "expected_stock": 10}, format="json").status_code == 200
    sales = [Worker(lambda: ProductService.decrease_stock(product.pk, 1)) for _ in range(5)]
    for sale in sales:
        sale.join()
    assert all(sale.error is None for sale in sales)
    assert Producto.objects.values_list("stock", flat=True).get(pk=product.pk) == 15
