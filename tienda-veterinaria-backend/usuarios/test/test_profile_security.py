"""Perfil: cambiar el email o borrar la cuenta exige la contraseña actual."""

import pytest

from pedidos.test_support import api_client
from usuarios.models import CustomUser

pytestmark = pytest.mark.django_db

PASSWORD = "Perfil#Pass123"
URL = "/api/cuentas/perfil/"


@pytest.fixture
def account():
    return CustomUser.objects.create_user(username="perfil", email="perfil@example.invalid", password=PASSWORD)


def email_of(user):
    return CustomUser.objects.values_list("email", flat=True).get(pk=user.pk)


@pytest.mark.parametrize("method", ["patch", "put"])
def test_changing_the_email_without_the_current_password_is_a_400(account, method):
    body = {"username": "perfil", "email": "otro@example.invalid"}
    response = getattr(api_client(account), method)(URL, body, format="json")
    assert response.status_code == 400 and "current_password" in response.json()
    assert email_of(account) == "perfil@example.invalid"


def test_changing_the_email_with_a_wrong_current_password_is_a_400(account):
    body = {"email": "otro@example.invalid", "current_password": "incorrecta"}
    response = api_client(account).patch(URL, body, format="json")
    assert response.status_code == 400 and "current_password" in response.json()
    assert email_of(account) == "perfil@example.invalid"


@pytest.mark.parametrize("method", ["patch", "put"])
def test_changing_the_email_with_the_current_password_works(account, method):
    body = {"username": "perfil", "email": "otro@example.invalid", "current_password": PASSWORD}
    response = getattr(api_client(account), method)(URL, body, format="json")
    assert response.status_code == 200
    assert email_of(account) == "otro@example.invalid"
    assert "current_password" not in response.json()


def test_other_fields_do_not_need_the_password(account):
    response = api_client(account).patch(URL, {"first_name": "Ana"}, format="json")
    assert response.status_code == 200
    account.refresh_from_db()
    assert account.first_name == "Ana"


def test_resending_the_same_email_does_not_need_the_password(account):
    body = {"email": "perfil@example.invalid", "first_name": "Ana"}
    assert api_client(account).patch(URL, body, format="json").status_code == 200


def test_deleting_the_account_requires_the_current_password(account):
    client = api_client(account)
    assert client.delete(URL).status_code == 400
    assert client.delete(URL, {"current_password": "incorrecta"}, format="json").status_code == 400
    assert CustomUser.objects.filter(pk=account.pk).exists()


def test_deleting_the_account_with_the_current_password_works(account):
    assert api_client(account).delete(URL, {"current_password": PASSWORD}, format="json").status_code == 204
    # La cuenta no se borra: se anonimiza (test_account_anonymization.py).
    assert not CustomUser.objects.get(pk=account.pk).is_active
