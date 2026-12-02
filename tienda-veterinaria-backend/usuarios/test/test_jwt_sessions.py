"""Sesiones JWT: un refresh rotado o cerrado deja de servir."""

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from usuarios.models import CustomUser

pytestmark = pytest.mark.django_db

PASSWORD = "Sesion#Pass123"


def login(username):
    CustomUser.objects.create_user(username=username, email=f"{username}@example.invalid", password=PASSWORD)
    response = APIClient().post("/api/cuentas/token/", {"username": username, "password": PASSWORD}, format="json")
    assert response.status_code == 200
    return response.json()


def refresh(token):
    return APIClient().post("/api/cuentas/token/refresh/", {"refresh": token}, format="json")


def logout(access, body):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return client.post("/api/cuentas/logout/", body, format="json")


def test_the_blacklist_app_is_installed():
    assert "rest_framework_simplejwt.token_blacklist" in settings.INSTALLED_APPS
    assert settings.SIMPLE_JWT["ROTATE_REFRESH_TOKENS"] and settings.SIMPLE_JWT["BLACKLIST_AFTER_ROTATION"]


def test_a_rotated_refresh_token_stops_working():
    tokens = login("rotator")
    rotated = refresh(tokens["refresh"])
    assert rotated.status_code == 200 and rotated.json()["refresh"] != tokens["refresh"]
    assert refresh(tokens["refresh"]).status_code == 401  # el anterior quedó en la blacklist
    assert refresh(rotated.json()["refresh"]).status_code == 200  # el nuevo sigue sirviendo


def test_logout_invalidates_the_refresh_token():
    tokens = login("leaver")
    assert logout(tokens["access"], {"refresh": tokens["refresh"]}).status_code == 200
    assert refresh(tokens["refresh"]).status_code == 401


@pytest.mark.parametrize("body", [{}, {"refresh": "no-es-un-token"}], ids=["missing", "invalid"])
def test_logout_without_a_valid_refresh_token_is_a_400(body):
    tokens = login("sloppy")
    assert logout(tokens["access"], body).status_code == 400
    assert refresh(tokens["refresh"]).status_code == 200


def test_logout_cannot_invalidate_another_users_session():
    mine, theirs = login("mine"), login("theirs")
    assert logout(mine["access"], {"refresh": theirs["refresh"]}).status_code == 400
    assert refresh(theirs["refresh"]).status_code == 200


def test_logout_requires_authentication():
    tokens = login("anonymous_logout")
    assert APIClient().post("/api/cuentas/logout/", {"refresh": tokens["refresh"]}, format="json").status_code == 401
    assert refresh(tokens["refresh"]).status_code == 200
