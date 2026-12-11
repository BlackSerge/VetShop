"""Límites de peticiones: caché compartida en base de datos, tasas aprobadas e identificación del cliente."""

import pytest
from django.conf import settings
from django.core.cache import caches
from django.db import connection
from django.test import RequestFactory, override_settings
from rest_framework.test import APIClient
from rest_framework.throttling import BaseThrottle, SimpleRateThrottle

from pedidos.test_support import api_client, make_user

pytestmark = pytest.mark.django_db

APPROVED_RATES = {
    "anon": "300/hour",
    "user": "1000/hour",
    "login": "5/min",
    "register": "10/hour",
    "password_reset": "5/hour",
    "password_reset_confirm": "10/hour",
    "refresh": "30/min",
    "password_change": "10/hour",
    "maintenance": "12/hour",
}


@pytest.fixture
def low_rates(monkeypatch):
    """DRF lee las tasas al importar la clase: se sustituyen allí para no esperar minutos u horas."""
    rates = {**APPROVED_RATES, **{scope: "2/hour" for scope in APPROVED_RATES if scope not in ("anon", "user")}}
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", rates)
    return rates


def test_configured_rates_are_the_approved_ones():
    assert settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] == APPROVED_RATES


def test_the_cache_is_a_shared_database_cache_created_by_a_migration():
    assert settings.CACHES["default"]["BACKEND"] == "django.core.cache.backends.db.DatabaseCache"
    assert settings.CACHES["default"]["LOCATION"] in connection.introspection.table_names()
    caches["default"].set("probe", 1)
    assert caches["default"].get("probe") == 1


@pytest.mark.parametrize(
    "path, body",
    [
        ("/api/cuentas/token/", {"username": "nadie", "password": "Incorrecta#1"}),
        ("/api/cuentas/registro/", {}),
        ("/api/cuentas/restablecer-contrasena/solicitar/", {"email": "nadie@example.invalid"}),
        ("/api/cuentas/restablecer-contrasena/confirmar/", {}),
        ("/api/cuentas/token/refresh/", {"refresh": "no-es-un-token"}),
    ],
    ids=["login", "register", "password_reset", "password_reset_confirm", "refresh"],
)
def test_sensitive_anonymous_endpoints_answer_429_over_their_limit(low_rates, path, body):
    client = APIClient()
    assert [client.post(path, body, format="json").status_code != 429 for _ in range(2)] == [True, True]
    assert client.post(path, body, format="json").status_code == 429


def test_password_change_is_limited_per_user(low_rates):
    client = api_client(make_user("throttled_user"))
    for _ in range(2):
        assert client.post("/api/cuentas/cambiar-contrasena/", {}, format="json").status_code != 429
    assert client.post("/api/cuentas/cambiar-contrasena/", {}, format="json").status_code == 429


def test_a_forged_x_forwarded_for_does_not_reset_the_login_limit(low_rates):
    client = APIClient()
    body = {"username": "nadie", "password": "Incorrecta#1"}
    codes = [
        client.post("/api/cuentas/token/", body, format="json", HTTP_X_FORWARDED_FOR=f"10.0.0.{i}").status_code
        for i in range(3)
    ]
    assert codes[-1] == 429


def test_the_stripe_webhook_is_never_throttled(monkeypatch):
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", {**APPROVED_RATES, "anon": "2/hour"})
    client = APIClient()
    codes = {client.post("/api/pedidos/webhook/", {}, format="json").status_code for _ in range(5)}
    assert codes == {400}  # firma inválida, nunca 429: Stripe reintenta y no debe perder eventos


@pytest.mark.parametrize(
    "num_proxies, xff, expected",
    [
        (0, "1.1.1.1, 2.2.2.2", "9.9.9.9"),  # sin proxies de confianza: la IP de la conexión
        (1, "spoofed, 2.2.2.2", "2.2.2.2"),  # la entrada que añade el último proxy de confianza
        (1, None, "9.9.9.9"),
    ],
)
def test_client_identity_follows_the_trusted_proxy_count(num_proxies, xff, expected):
    meta = {"REMOTE_ADDR": "9.9.9.9", **({"HTTP_X_FORWARDED_FOR": xff} if xff else {})}
    with override_settings(REST_FRAMEWORK={**settings.REST_FRAMEWORK, "NUM_PROXIES": num_proxies}):
        assert BaseThrottle().get_ident(RequestFactory().get("/", **meta)) == expected
