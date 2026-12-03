"""Perfil y registro: username no editable desde el perfil, validado al registrar y prueba de contraseña limitada."""

import pytest
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from pedidos.test_support import api_client
from usuarios.models import CustomUser

pytestmark = pytest.mark.django_db

PASSWORD = "Perfil#Pass123"


@pytest.fixture
def account():
    return CustomUser.objects.create_user(username="perfil", email="perfil@example.invalid", password=PASSWORD)


def test_the_username_cannot_be_changed_from_the_profile(account):
    response = api_client(account).patch("/api/cuentas/perfil/", {"username": "Soporte"}, format="json")
    assert response.status_code == 200
    account.refresh_from_db()
    assert account.username == "perfil"


@pytest.mark.parametrize("username", ["con espacio", "x" * 151, "<script>"])
def test_registration_validates_the_username_like_the_model(username):
    body = {"username": username, "email": "nuevo@example.invalid", "password": PASSWORD, "password2": PASSWORD}
    response = APIClient().post("/api/cuentas/registro/", body, format="json")
    assert response.status_code == 400 and "username" in response.json()


def test_guessing_the_current_password_from_the_profile_is_limited(account, monkeypatch):
    rates = {**SimpleRateThrottle.THROTTLE_RATES, "password_change": "2/hour"}
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", rates)
    client = api_client(account)
    body = {"email": "otro@example.invalid", "current_password": "incorrecta"}
    codes = [client.patch("/api/cuentas/perfil/", body, format="json").status_code for _ in range(3)]
    assert codes == [400, 400, 429]


def test_reading_and_editing_the_profile_without_a_password_is_not_limited_by_it(account, monkeypatch):
    rates = {**SimpleRateThrottle.THROTTLE_RATES, "password_change": "1/hour"}
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", rates)
    client = api_client(account)
    codes = [client.get("/api/cuentas/perfil/").status_code for _ in range(3)]
    codes += [client.patch("/api/cuentas/perfil/", {"first_name": "Ana"}, format="json").status_code for _ in range(2)]
    assert codes == [200] * 5
