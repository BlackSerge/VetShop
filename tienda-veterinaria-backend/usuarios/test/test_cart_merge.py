"""A-10: la fusión del carrito anónimo al iniciar sesión es atómica y bloquea ambos carritos por id ascendente.

La carrera con el webhook se prueba en PostgreSQL en pedidos/test_payments_postgres.py.
"""

import ast
import inspect
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from django.db import connection
from django.db.models.signals import pre_delete, pre_save
from django.test import RequestFactory
from rest_framework.test import APIClient

from carrito import services as cart_services
from carrito.models import Cart, CartItem
from pedidos.test_support import make_product, make_user
from usuarios import views as usuarios_views


def request_with(session_key=None):
    extra = {} if session_key is None else {"HTTP_X_CART_SESSION": str(session_key)}
    return RequestFactory().post("/", **extra)


def merge(user, anonymous_cart):
    return usuarios_views._merge_anonymous_cart(request_with(anonymous_cart.session_key), user)


def anonymous_cart(*lines):
    cart = Cart.objects.create()
    for product, quantity in lines:
        CartItem.objects.create(cart=cart, product=product, quantity=quantity, price=Decimal("0.01"))
    return cart


def user_cart(user, *lines):
    cart, _ = Cart.objects.get_or_create(user=user)
    for product, quantity in lines:
        CartItem.objects.create(cart=cart, product=product, quantity=quantity, price=Decimal("0.01"))
    return cart


def items_of(user):
    return {i.product_id: (i.quantity, i.price) for i in CartItem.objects.filter(cart__user=user)}


@pytest.fixture
def user():
    return make_user("merger")


@pytest.fixture
def product():
    return make_product("Pienso", price="100.00", offer="80.00", stock=10)


@pytest.fixture
def other():
    return make_product("Collar", price="30.00", stock=10)


# ---------------------------------------------------------------------------
# Comportamiento funcional conservado
# ---------------------------------------------------------------------------


def test_distinct_products_are_added_and_the_anonymous_cart_is_removed(user, product, other):
    user_cart(user, (product, 2))
    anon = anonymous_cart((other, 1))
    data = merge(user, anon)
    assert items_of(user) == {product.pk: (2, Decimal("0.01")), other.pk: (1, Decimal("30.00"))}
    assert not Cart.objects.filter(pk=anon.pk).exists()
    assert len(data["items"]) == 2


def test_repeated_product_adds_quantities_and_refreshes_the_price(user, product):
    user_cart(user, (product, 2))
    merge(user, anonymous_cart((product, 3)))
    assert items_of(user) == {product.pk: (5, Decimal("80.00"))}  # precio actual (oferta), no el obsoleto


def test_repeated_product_is_limited_by_the_available_stock(user, product):
    user_cart(user, (product, 2))
    merge(user, anonymous_cart((product, 9)))  # 2 + 9 > stock 10
    assert items_of(user) == {product.pk: (10, Decimal("80.00"))}


def test_repeated_product_with_stock_below_the_existing_quantity_keeps_current_behaviour(user, product):
    user_cart(user, (product, 6))
    product.stock = 3
    product.save()
    merge(user, anonymous_cart((product, 1)))
    assert items_of(user) == {product.pk: (3, Decimal("80.00"))}


def test_new_product_is_added_only_if_its_quantity_fits_the_stock(user, product, other):
    user_cart(user)
    merge(user, anonymous_cart((product, 10), (other, 11)))  # other: 11 > stock 10: se descarta
    assert items_of(user) == {product.pk: (10, Decimal("80.00"))}


def test_empty_anonymous_cart_changes_nothing_and_is_removed(user, product):
    user_cart(user, (product, 2))
    anon = anonymous_cart()
    data = merge(user, anon)
    assert items_of(user) == {product.pk: (2, Decimal("0.01"))}
    assert not Cart.objects.filter(pk=anon.pk).exists() and len(data["items"]) == 1


def test_missing_user_cart_is_created(user, product):
    assert not Cart.objects.filter(user=user).exists()
    data = merge(user, anonymous_cart((product, 2)))
    assert items_of(user) == {product.pk: (2, Decimal("80.00"))} and data["user"] == user.pk


@pytest.mark.parametrize("header", [None, "", "no-es-un-uuid"])
def test_missing_or_malformed_session_key_returns_none(user, product, header):
    user_cart(user, (product, 2))
    request = RequestFactory().post("/") if header is None else RequestFactory().post("/", HTTP_X_CART_SESSION=header)
    assert usuarios_views._merge_anonymous_cart(request, user) is None
    assert items_of(user) == {product.pk: (2, Decimal("0.01"))}


def test_unknown_session_key_and_carts_that_belong_to_a_user_return_none(user, product):
    user_cart(user, (product, 2))
    assert usuarios_views._merge_anonymous_cart(request_with(uuid.uuid4()), user) is None
    someone = make_user("someone")
    owned = user_cart(someone, (product, 1))
    assert usuarios_views._merge_anonymous_cart(request_with(owned.session_key), user) is None
    assert items_of(user) == {product.pk: (2, Decimal("0.01"))} and CartItem.objects.filter(cart=owned).exists()


def test_anonymous_cart_removed_while_waiting_for_the_locks_returns_none_without_writes(monkeypatch, user, product):
    user_cart(user, (product, 2))
    anon = anonymous_cart((product, 3))
    original = cart_services.lock_carts

    def vanishing(cart_ids):
        Cart.objects.filter(pk=anon.pk).delete()  # otra petición lo fusionó y lo borró
        return original(cart_ids)

    monkeypatch.setattr(cart_services, "lock_carts", vanishing)
    assert merge(user, anon) is None
    assert items_of(user) == {product.pk: (2, Decimal("0.01"))}


def test_vanished_anonymous_cart_leaves_no_partial_user_cart(monkeypatch, user, product):
    anon = anonymous_cart((product, 3))
    original = cart_services.lock_carts
    monkeypatch.setattr(
        cart_services, "lock_carts", lambda ids: (Cart.objects.filter(pk=anon.pk).delete(), original(ids))[1]
    )
    assert merge(user, anon) is None
    assert not Cart.objects.filter(user=user).exists()  # la transacción deshizo también la creación del carrito


# ---------------------------------------------------------------------------
# Sin escrituras parciales
# ---------------------------------------------------------------------------


def test_failure_after_all_line_writes_rolls_everything_back(monkeypatch, user, product, other):
    user_cart(user, (product, 2))
    anon = anonymous_cart((product, 3), (other, 1))

    def boom(self, *args, **kwargs):
        raise RuntimeError("fallo al borrar el carrito anónimo")

    monkeypatch.setattr(Cart, "delete", boom)
    with pytest.raises(RuntimeError):
        merge(user, anon)
    monkeypatch.undo()
    assert items_of(user) == {product.pk: (2, Decimal("0.01"))}  # ni suma ni línea nueva
    assert Cart.objects.filter(pk=anon.pk).exists() and CartItem.objects.filter(cart=anon).count() == 2


def test_failure_in_the_middle_of_the_loop_rolls_back_the_lines_already_written(monkeypatch, user, product, other):
    user_cart(user, (product, 2))
    anon = anonymous_cart((product, 3), (other, 1))  # primero se actualiza `product`, después se crea `other`

    def boom(*args, **kwargs):
        raise RuntimeError("fallo al crear la línea")

    monkeypatch.setattr(CartItem.objects, "create", boom)
    with pytest.raises(RuntimeError):
        merge(user, anon)
    monkeypatch.undo()
    assert items_of(user) == {product.pk: (2, Decimal("0.01"))}  # la suma ya hecha se deshizo
    assert Cart.objects.filter(pk=anon.pk).exists() and CartItem.objects.filter(cart=anon).count() == 2


# ---------------------------------------------------------------------------
# Integración con el inicio de sesión y el registro
# ---------------------------------------------------------------------------


def test_login_merges_the_anonymous_cart(product):
    account = make_user("loginmerge")
    anon = anonymous_cart((product, 2))
    response = APIClient().post(
        "/api/cuentas/token/", {"username": "loginmerge", "password": "Buyer#Pass123"},
        HTTP_X_CART_SESSION=str(anon.session_key),
    )
    assert response.status_code == 200
    assert len(response.data["cart"]["items"]) == 1
    assert items_of(account) == {product.pk: (2, Decimal("80.00"))} and not Cart.objects.filter(pk=anon.pk).exists()


def test_registration_merges_the_anonymous_cart(product):
    anon = anonymous_cart((product, 2))
    response = APIClient().post(
        "/api/cuentas/registro/",
        {"username": "regmerge", "email": "regmerge@example.invalid", "password": "StrongPassword123!",
         "password2": "StrongPassword123!"},
        HTTP_X_CART_SESSION=str(anon.session_key),
    )
    assert response.status_code == 201 and len(response.data["cart"]["items"]) == 1
    assert not Cart.objects.filter(pk=anon.pk).exists()


# ---------------------------------------------------------------------------
# Bloqueo: ascendente, antes de escribir y dentro de una transacción
# ---------------------------------------------------------------------------


def test_lock_carts_locks_ascending_and_once_per_cart_whatever_the_input_order(monkeypatch):
    locked = []
    monkeypatch.setattr(cart_services, "_lock_cart", lambda cart_id: locked.append(cart_id) or cart_id)
    assert cart_services.lock_carts([9, 3, 9, 5]) == {3: 3, 5: 5, 9: 9}
    assert locked == [3, 5, 9]


@pytest.mark.parametrize("anonymous_is_lower", [True, False])
def test_merge_locks_both_carts_in_ascending_id_order_before_any_write(monkeypatch, user, product, anonymous_is_lower):
    if anonymous_is_lower:
        anon = anonymous_cart((product, 3))
        user_cart(user, (product, 2))
    else:
        user_cart(user, (product, 2))
        anon = anonymous_cart((product, 3))
    owner_cart = Cart.objects.get(user=user)
    assert (anon.pk < owner_cart.pk) == anonymous_is_lower

    events = []
    original_lock = cart_services._lock_cart
    monkeypatch.setattr(cart_services, "_lock_cart", lambda cart_id: events.append(("lock", cart_id)) or original_lock(cart_id))
    baseline_depth = len(connection.savepoint_ids)

    def record_write(sender, instance, **kwargs):
        events.append(("write", sender.__name__, len(connection.savepoint_ids)))

    pre_save.connect(record_write, sender=CartItem, weak=False, dispatch_uid="a10-save")
    pre_delete.connect(record_write, sender=Cart, weak=False, dispatch_uid="a10-delete")
    try:
        merge(user, anon)
    finally:
        pre_save.disconnect(sender=CartItem, dispatch_uid="a10-save")
        pre_delete.disconnect(sender=Cart, dispatch_uid="a10-delete")

    locks = [e[1] for e in events if e[0] == "lock"]
    assert locks == sorted([anon.pk, owner_cart.pk])
    first_write = next(i for i, e in enumerate(events) if e[0] == "write")
    assert [e[0] for e in events[:first_write]] == ["lock", "lock"]  # ninguna escritura antes de los dos bloqueos
    assert all(e[2] > baseline_depth for e in events if e[0] == "write")  # todas dentro de la transacción de la fusión


# ---------------------------------------------------------------------------
# Prueba arquitectónica (estructura del código, no cadenas de texto)
# ---------------------------------------------------------------------------

WRITE_METHODS = {"save", "delete", "create", "get_or_create", "update_or_create", "update", "bulk_create", "bulk_update"}


def _function(module, name):
    tree = ast.parse(Path(inspect.getsourcefile(module)).read_text(encoding="utf-8"))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)


def _calls(node):
    return [n for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]


def _position(node):
    return (node.lineno, node.col_offset)


def test_merge_function_only_writes_inside_one_transaction_after_the_common_lock():
    func = _function(usuarios_views, "_merge_anonymous_cart")
    atomic_blocks = [
        n for n in ast.walk(func)
        if isinstance(n, ast.With)
        and any(isinstance(i.context_expr, ast.Call) and ast.unparse(i.context_expr.func) == "transaction.atomic" for i in n.items)
    ]
    assert len(atomic_blocks) == 1, "la fusión debe ejecutarse en un único bloque transaction.atomic()"
    inside = {id(n) for n in ast.walk(atomic_blocks[0])}
    calls = _calls(func)

    locks = [c for c in calls if ast.unparse(c.func) == "cart_services.lock_carts"]
    assert len(locks) == 1 and id(locks[0]) in inside, "falta el bloqueo común de carritos dentro de la transacción"
    lock_position = _position(locks[0])

    writes = [c for c in calls if c.func.attr in WRITE_METHODS]
    written = {ast.unparse(c.func) for c in writes}
    assert {"CartItem.objects.create", "existing_item.save", "anonymous_cart.delete"} <= written  # la prueba no es vacía
    for call in writes:
        assert id(call) in inside, f"{ast.unparse(call.func)} se ejecuta fuera de la transacción"
        if ast.unparse(call.func) == "Cart.objects.get_or_create":
            continue  # crea el carrito del usuario: hace falta su id para poder bloquear los dos carritos
        assert _position(call) > lock_position, f"{ast.unparse(call.func)} se ejecuta antes de bloquear los carritos"

    assert not [n for n in ast.walk(func) if isinstance(n, ast.Attribute) and n.attr == "select_for_update"], (
        "no se admite una implementación de bloqueo paralela: usa carrito.services.lock_carts"
    )


def test_common_lock_helper_sorts_ids_and_is_shared_with_the_cart_service():
    helper = _function(cart_services, "lock_carts")
    helper_calls = [ast.unparse(n.func) for n in ast.walk(helper) if isinstance(n, ast.Call)]
    assert "sorted" in helper_calls and "_lock_cart" in helper_calls
    service = _function(cart_services, "merge_anonymous_cart_to_user")
    service_calls = [ast.unparse(n.func) for n in ast.walk(service) if isinstance(n, ast.Call)]
    assert "lock_carts" in service_calls and "_lock_cart" not in service_calls
