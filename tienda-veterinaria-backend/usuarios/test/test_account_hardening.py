"""Endurecimiento de cuentas: IP de confianza, restablecimiento sin enumeración y cuentas creadas por administración."""

import logging

import pytest
from django.conf import settings
from django.core import mail
from django.test import RequestFactory, override_settings
from rest_framework.test import APIClient

from pedidos.test_support import api_client
from usuarios.models import CustomUser
from usuarios.services import UserService

pytestmark = pytest.mark.django_db

RESET = "/api/cuentas/restablecer-contrasena/solicitar/"


# -- P1: la IP registrada usa el mismo criterio de proxies que los límites ---------------------------


@pytest.mark.parametrize(
    "num_proxies, xff, expected",
    [
        (0, "1.1.1.1, 2.2.2.2", "9.9.9.9"),
        (1, "forjada, 2.2.2.2", "2.2.2.2"),
        (1, None, "9.9.9.9"),
    ],
)
def test_the_recorded_ip_follows_the_trusted_proxy_count(num_proxies, xff, expected):
    meta = {"REMOTE_ADDR": "9.9.9.9", **({"HTTP_X_FORWARDED_FOR": xff} if xff else {})}
    with override_settings(REST_FRAMEWORK={**settings.REST_FRAMEWORK, "NUM_PROXIES": num_proxies}):
        assert UserService.get_user_ip(RequestFactory().get("/", **meta)) == expected


# -- P3 y P2: restablecimiento de contraseña ---------------------------------------------------------


@pytest.fixture
def account():
    return CustomUser.objects.create_user(username="olvido", email="olvido@example.invalid", password="Olvido#Pass123")


def test_reset_answers_the_same_for_existing_and_unknown_emails(account):
    known = APIClient().post(RESET, {"email": account.email}, format="json")
    unknown = APIClient().post(RESET, {"email": "nadie@example.invalid"}, format="json")
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json()) == (200, known.json())
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [account.email]


def test_a_mail_failure_is_a_generic_200_and_is_logged(account, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise OSError("SMTP caído")

    monkeypatch.setattr("usuarios.services.send_mail", broken)
    with caplog.at_level(logging.ERROR):
        response = APIClient().post(RESET, {"email": account.email}, format="json")
    assert response.status_code == 200 and "message" in response.json()
    assert any("SMTP caído" in (r.exc_text or "") for r in caplog.records)


# -- P6: cuentas creadas desde la API de administración ----------------------------------------------


def test_accounts_created_by_an_administrator_have_an_unusable_password():
    admin = CustomUser.objects.create_user(
        username="admin_p6", email="admin_p6@example.invalid", password="Admin#Pass123", is_staff=True, is_superuser=True
    )
    body = {"username": "creada", "email": "creada@example.invalid"}
    assert api_client(admin).post("/api/cuentas/admin/users/", body, format="json").status_code == 201
    created = CustomUser.objects.get(username="creada")
    assert not created.has_usable_password() and created.password.startswith("!")
