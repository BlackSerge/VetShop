"""Configuración de producción: se carga en un subproceso porque `prod.py` modifica la configuración global."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CORS = "corsheaders.middleware.CorsMiddleware"
SECURITY = "django.middleware.security.SecurityMiddleware"
WHITENOISE = "whitenoise.middleware.WhiteNoiseMiddleware"
COMMON = "django.middleware.common.CommonMiddleware"


VALID_SECRETS = {
    "SECRET_KEY": "clave-ficticia-solo-para-pruebas-0123456789-abcdefghijklmnopqrstuvwxyz",
    "STRIPE_SECRET_KEY": "sk_test_ficticia_para_pruebas",
    "STRIPE_WEBHOOK_SECRET": "whsec_ficticia_para_pruebas",
    "FRONTEND_URL": "https://vetshop.example",
    "ADMIN_URL": "gestion-pruebas/",
}


def load_prod(*names, **extra_env):
    """Valores de `backend.settings.prod` tras cargarlo con variables de entorno ficticias (None quita una variable)."""
    env = {
        **{k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG")},
        "DJANGO_SETTINGS_MODULE": "backend.settings.prod",
        "EMAIL_HOST_USER": "usuario@example.invalid",
        "EMAIL_HOST_PASSWORD": "ficticia",
        "PYTHONDONTWRITEBYTECODE": "1",
        **VALID_SECRETS,
    }
    for key, value in extra_env.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    code = f"import json; from backend.settings import prod; print(json.dumps([getattr(prod, n) for n in {list(names)!r}]))"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def load_prod_middleware():
    return load_prod("MIDDLEWARE")[0]


def test_security_middleware_runs_before_the_static_files_and_common_middleware():
    middleware = load_prod_middleware()
    # SecurityMiddleware redirige a HTTPS y añade cabeceras: debe ver también las peticiones de estáticos.
    assert middleware.index(SECURITY) < middleware.index(WHITENOISE) < middleware.index(COMMON)


def test_cors_headers_wrap_every_response_generator():
    middleware = load_prod_middleware()
    assert middleware[0] == CORS
    assert middleware.index(CORS) < middleware.index(SECURITY)


def test_hsts_starts_progressively_without_subdomains_or_preload():
    seconds, subdomains, preload = load_prod("SECURE_HSTS_SECONDS", "SECURE_HSTS_INCLUDE_SUBDOMAINS", "SECURE_HSTS_PRELOAD")
    # El dominio es un subdominio compartido de onrender.com: ni includeSubDomains ni preload tienen sentido.
    assert (seconds, subdomains, preload) == (3600, False, False)


def test_hsts_duration_can_be_raised_from_the_environment():
    assert load_prod("SECURE_HSTS_SECONDS", HSTS_SECONDS="31536000") == [31536000]


def test_an_invalid_hsts_duration_stops_the_start_instead_of_being_ignored():
    with pytest.raises(AssertionError, match="ValueError"):
        load_prod("SECURE_HSTS_SECONDS", HSTS_SECONDS="un-año")


def test_trusted_proxy_count_defaults_to_zero_and_comes_from_the_environment():
    assert load_prod("REST_FRAMEWORK")[0]["NUM_PROXIES"] == 0
    assert load_prod("REST_FRAMEWORK", TRUSTED_PROXY_COUNT="1")[0]["NUM_PROXIES"] == 1


@pytest.mark.parametrize(
    "variable, value",
    [
        ("SECRET_KEY", None),
        ("SECRET_KEY", ""),
        ("SECRET_KEY", "django-insecure-dummy-key"),
        ("SECRET_KEY", "demasiado-corta"),
        ("STRIPE_SECRET_KEY", None),
        ("STRIPE_SECRET_KEY", "sk_test_dummy"),
        ("STRIPE_SECRET_KEY", "no-es-una-clave"),
        ("STRIPE_WEBHOOK_SECRET", None),
        ("STRIPE_WEBHOOK_SECRET", "whsec_dummy"),
        ("STRIPE_WEBHOOK_SECRET", "no-es-un-secreto"),
    ],
)
def test_production_refuses_to_start_without_valid_secrets(variable, value):
    with pytest.raises(AssertionError, match=f"RuntimeError.*{variable}"):
        load_prod("SECRET_KEY", **{variable: value})


def test_production_starts_with_valid_secrets():
    assert load_prod("SECRET_KEY") == [VALID_SECRETS["SECRET_KEY"]]


def test_the_applications_have_a_console_logger():
    logging_config = load_prod("LOGGING")[0]
    for name in ("usuarios", "pedidos", "carrito", "productos", "operaciones"):
        assert logging_config["loggers"][name]["handlers"] == ["console"]


@pytest.mark.parametrize("value", [
    None, "http://vetshop.example", "localhost:5173", "https://vetshop.example/", "https://vetshop.example/tienda",
])
def test_production_requires_an_https_frontend_origin(value):
    with pytest.raises(AssertionError, match="RuntimeError.*FRONTEND_URL"):
        load_prod("FRONTEND_URL", FRONTEND_URL=value)


def test_cors_and_csrf_only_trust_the_frontend_url():
    assert load_prod("CORS_ALLOWED_ORIGINS", "CSRF_TRUSTED_ORIGINS") == [["https://vetshop.example"]] * 2


@pytest.mark.parametrize("value", [None, "admin/", "/admin/", "panel"])
def test_production_requires_a_non_default_admin_url(value):
    with pytest.raises(AssertionError, match="RuntimeError.*ADMIN_URL"):
        load_prod("ADMIN_URL", ADMIN_URL=value)


def test_production_uses_the_configured_admin_url():
    assert load_prod("ADMIN_URL", ADMIN_URL="gestion-7f3k/") == ["gestion-7f3k/"]
