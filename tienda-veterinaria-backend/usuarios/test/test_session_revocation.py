"""Cambiar o restablecer la contraseña cierra todas las sesiones abiertas (incluidos los refresh ya rotados)."""

import pytest
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from usuarios.models import CustomUser

pytestmark = pytest.mark.django_db

PASSWORD = "Sesion#Pass123"
NEW_PASSWORD = "Nueva#Pass456"


@pytest.fixture
def account():
    return CustomUser.objects.create_user(username="sesiones", email="sesiones@example.invalid", password=PASSWORD)


def login():
    response = APIClient().post("/api/cuentas/token/", {"username": "sesiones", "password": PASSWORD}, format="json")
    assert response.status_code == 200
    return response.json()


def refresh(token):
    return APIClient().post("/api/cuentas/token/refresh/", {"refresh": token}, format="json")


def test_changing_the_password_revokes_every_refresh_token(account):
    first, second = login(), login()
    rotated = refresh(second["refresh"]).json()["refresh"]  # un refresh emitido por rotación
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {first['access']}")
    body = {"old_password": PASSWORD, "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD}
    assert client.post("/api/cuentas/cambiar-contrasena/", body, format="json").status_code == 200
    assert [refresh(token).status_code for token in (first["refresh"], rotated)] == [401, 401]


def test_resetting_the_password_revokes_every_refresh_token(account):
    tokens = login()
    body = {
        "uidb64": urlsafe_base64_encode(force_bytes(account.pk)),
        "token": default_token_generator.make_token(account),
        "new_password": NEW_PASSWORD,
        "new_password_confirm": NEW_PASSWORD,
    }
    assert APIClient().post("/api/cuentas/restablecer-contrasena/confirmar/", body, format="json").status_code == 200
    assert refresh(tokens["refresh"]).status_code == 401


def test_other_users_sessions_are_not_touched(account):
    other = CustomUser.objects.create_user(username="ajeno", email="ajeno@example.invalid", password=PASSWORD)
    theirs = APIClient().post("/api/cuentas/token/", {"username": "ajeno", "password": PASSWORD}, format="json").json()
    from usuarios.services import UserService

    UserService.change_password(account, PASSWORD, NEW_PASSWORD, NEW_PASSWORD)
    assert refresh(theirs["refresh"]).status_code == 200 and other.pk
