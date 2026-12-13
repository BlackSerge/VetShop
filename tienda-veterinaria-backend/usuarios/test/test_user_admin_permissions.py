"""Gestión de cuentas desde la API de administración: solo un superusuario gestiona cuentas privilegiadas."""

import pytest

from pedidos.test_support import api_client
from usuarios.models import CustomUser

pytestmark = pytest.mark.django_db

LIST = "/api/cuentas/admin/users/"


def account(name, *, staff=False, superuser=False):
    return CustomUser.objects.create_user(
        username=name, email=f"{name}@example.invalid", password="Cuenta#Pass123", is_staff=staff, is_superuser=superuser
    )


@pytest.fixture
def staff():
    return account("staff_member", staff=True)


@pytest.fixture
def root():
    return account("root_member", staff=True, superuser=True)


@pytest.fixture
def client_account():
    return account("customer")


def detail(user):
    return f"{LIST}{user.pk}/"


def snapshot(user):
    user.refresh_from_db()
    return (user.email, user.is_staff, user.is_superuser, user.is_active)


# -- staff frente a cuentas privilegiadas ------------------------------------------------------------


@pytest.mark.parametrize("target_kind", ["other_staff", "superuser"])
@pytest.mark.parametrize(
    "method, body",
    [
        ("patch", {"email": "robado@example.invalid"}),
        ("patch", {"is_active": False}),
        ("patch", {"is_staff": False}),
        ("put", {"username": "x", "email": "robado@example.invalid", "is_staff": True, "is_active": True}),
    ],
)
def test_staff_cannot_modify_privileged_accounts(staff, root, target_kind, method, body):
    target = account("other_staff", staff=True) if target_kind == "other_staff" else root
    before = snapshot(target)
    response = getattr(api_client(staff), method)(detail(target), body, format="json")
    assert response.status_code == 403
    assert snapshot(target) == before


@pytest.mark.parametrize("target_kind", ["other_staff", "superuser"])
def test_staff_cannot_delete_privileged_accounts(staff, root, target_kind):
    target = account("other_staff", staff=True) if target_kind == "other_staff" else root
    assert api_client(staff).delete(detail(target)).status_code == 403
    assert CustomUser.objects.filter(pk=target.pk).exists()


def test_staff_cannot_modify_its_own_account_through_the_admin_api(staff):
    assert api_client(staff).patch(detail(staff), {"is_active": False}, format="json").status_code == 403
    assert snapshot(staff)[3] is True


def test_staff_can_still_view_privileged_accounts(staff, root):
    assert api_client(staff).get(detail(root)).status_code == 200


# -- staff y el privilegio is_staff ------------------------------------------------------------------


def test_staff_cannot_grant_staff_to_a_customer(staff, client_account):
    response = api_client(staff).patch(detail(client_account), {"is_staff": True}, format="json")
    assert response.status_code == 403
    assert snapshot(client_account)[1] is False


def test_staff_cannot_create_a_staff_account(staff):
    body = {"username": "nuevo_staff", "email": "nuevo_staff@example.invalid", "is_staff": True}
    assert api_client(staff).post(LIST, body, format="json").status_code == 403
    assert not CustomUser.objects.filter(username="nuevo_staff").exists()


# -- staff frente a clientes: sigue pudiendo gestionarlos -------------------------------------------


def test_staff_manages_customers(staff, client_account):
    client = api_client(staff)
    assert client.patch(detail(client_account), {"email": "nuevo@example.invalid", "is_vip": True}, format="json").status_code == 200
    assert client.patch(detail(client_account), {"is_staff": False}, format="json").status_code == 200  # sin cambio de privilegio
    assert snapshot(client_account)[0] == "nuevo@example.invalid"
    body = {"username": "cliente_nuevo", "email": "cliente_nuevo@example.invalid"}
    assert client.post(LIST, body, format="json").status_code == 201
    assert client.delete(detail(client_account)).status_code == 204


def test_staff_edits_of_a_customer_are_recorded_without_the_values(staff, client_account):
    from usuarios.models import UserActivityLog

    response = api_client(staff).patch(detail(client_account), {"email": "otro@example.invalid", "is_vip": True}, format="json")
    assert response.status_code == 200
    entry = UserActivityLog.objects.get(user=client_account, action="ADMIN_UPDATE")
    assert str(staff.pk) in entry.details and "email, is_vip" in entry.details
    assert "otro@example.invalid" not in entry.details


# -- superusuario: gestiona todo -------------------------------------------------------------------


def test_superuser_manages_privileged_accounts(root):
    other = account("other_staff", staff=True)
    client = api_client(root)
    assert client.patch(detail(other), {"email": "staff2@example.invalid", "is_staff": False}, format="json").status_code == 200
    assert snapshot(other)[:2] == ("staff2@example.invalid", False)
    customer = account("promoted")
    assert client.patch(detail(customer), {"is_staff": True}, format="json").status_code == 200
    assert snapshot(customer)[1] is True
    assert client.post(LIST, {"username": "s3", "email": "s3@example.invalid", "is_staff": True}, format="json").status_code == 201
    assert client.delete(detail(other)).status_code == 204


def test_customers_cannot_use_the_admin_api(client_account, root):
    assert api_client(client_account).patch(detail(root), {"email": "x@example.invalid"}, format="json").status_code == 403


# -- datos para la interfaz y protección frente a uno mismo ---------------------------------------------


def test_the_admin_api_says_which_accounts_are_superusers(root, client_account):
    rows = {row["username"]: row for row in api_client(root).get(LIST).json()}
    assert rows["root_member"]["is_superuser"] is True and rows["customer"]["is_superuser"] is False
    assert api_client(root).get(detail(client_account)).json()["is_superuser"] is False


def test_is_superuser_cannot_be_set_through_the_admin_api(root, client_account):
    api_client(root).patch(detail(client_account), {"is_superuser": True}, format="json")
    client_account.refresh_from_db()
    assert client_account.is_superuser is False


@pytest.mark.parametrize("body", [{"is_active": False}, {"is_staff": False}])
def test_a_superuser_cannot_lock_themselves_out_from_the_panel(root, body):
    before = snapshot(root)
    response = api_client(root).patch(detail(root), body, format="json")
    assert response.status_code == 400 and snapshot(root) == before


def test_a_superuser_cannot_delete_their_own_account_from_the_panel(root):
    assert api_client(root).delete(detail(root)).status_code == 400
    assert CustomUser.objects.filter(pk=root.pk).exists()


def test_a_superuser_can_still_edit_their_own_name(root):
    response = api_client(root).patch(detail(root), {"first_name": "Raíz"}, format="json")
    root.refresh_from_db()
    assert response.status_code == 200 and root.first_name == "Raíz"
