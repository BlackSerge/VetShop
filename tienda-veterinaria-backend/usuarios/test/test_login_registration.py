"""Login y registro: una sola autenticación, una sola entrada de actividad y errores registrados."""

import ast
import logging
from pathlib import Path

import pytest
from rest_framework.test import APIClient

from usuarios import views
from usuarios.models import CustomUser, UserActivityLog

pytestmark = pytest.mark.django_db

PASSWORD = "Acceso#Pass123"
LOGIN = "/api/cuentas/token/"
REGISTER = "/api/cuentas/registro/"


@pytest.fixture
def account():
    return CustomUser.objects.create_user(username="loginuser", email="loginuser@example.invalid", password=PASSWORD)


def actions(user, action):
    return list(UserActivityLog.objects.filter(user=user, action=action))


def login(**extra):
    return APIClient().post(LOGIN, {"username": "loginuser", "password": PASSWORD}, format="json", **extra)


def test_login_returns_tokens_and_the_user(account):
    response = login()
    assert response.status_code == 200
    body = response.json()
    assert body["access"] and body["refresh"] and body["user"]["username"] == "loginuser"


def test_login_records_a_single_login_activity_with_the_ip(account):
    login(REMOTE_ADDR="203.0.113.9")
    entries = actions(account, "LOGIN")
    assert len(entries) == 1 and entries[0].ip_address == "203.0.113.9"


def test_login_authenticates_the_password_once(account, monkeypatch):
    checks = []
    original = CustomUser.check_password
    monkeypatch.setattr(CustomUser, "check_password", lambda self, raw: checks.append(1) or original(self, raw))
    assert login().status_code == 200
    assert len(checks) == 1


@pytest.mark.parametrize("password", ["incorrecta", ""])
def test_wrong_credentials_are_a_401_without_activity(account, password):
    response = APIClient().post(LOGIN, {"username": "loginuser", "password": password}, format="json")
    assert response.status_code in (400, 401) and "access" not in response.json()
    assert actions(account, "LOGIN") == []


def test_inactive_accounts_cannot_log_in(account):
    CustomUser.objects.filter(pk=account.pk).update(is_active=False)
    assert login().status_code == 401
    assert actions(account, "LOGIN") == []


def test_a_failure_in_the_cart_merge_is_logged_and_does_not_block_the_login(account, monkeypatch, caplog, capsys):
    def boom(request, user):
        raise RuntimeError("fallo al fusionar")

    monkeypatch.setattr(views, "_merge_anonymous_cart", boom)
    with caplog.at_level(logging.ERROR):
        response = login()
    assert response.status_code == 200 and response.json()["access"]
    assert any("fusionar" in (record.exc_text or record.getMessage()) for record in caplog.records)
    assert capsys.readouterr().out == ""  # nada de print()


def test_registration_records_a_single_registration_activity_with_the_ip():
    body = {
        "username": "nuevo", "email": "nuevo@example.invalid", "password": PASSWORD, "password2": PASSWORD,
    }
    response = APIClient().post(REGISTER, body, format="json", REMOTE_ADDR="203.0.113.7")
    assert response.status_code == 201
    entries = actions(CustomUser.objects.get(username="nuevo"), "REGISTRATION")
    assert len(entries) == 1 and entries[0].ip_address == "203.0.113.7"


def test_the_users_views_never_print():
    tree = ast.parse(Path(views.__file__).read_text(encoding="utf-8"))
    prints = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "print"]
    assert prints == []
