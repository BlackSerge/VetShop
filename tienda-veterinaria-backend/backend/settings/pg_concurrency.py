"""
Configuración para las pruebas de concurrencia en PostgreSQL (solo local y aislado).

Uso (ver docs/fases/FASE-3-B0-congelacion.md):
    VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 \
    VETSHOP_CONCURRENCY_DB_URL=postgres://<usuario>:<clave>@vetshop-concurrency-pg:5432/vetshop_concurrency \
    pytest --ds=backend.settings.pg_concurrency -m postgres

conftest.py solo admite esta configuración si TODAS estas condiciones se cumplen:
variable VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1, host en una lista cerrada de hosts
locales y nombre de base que empiece por "vetshop_concurrency". pytest-django crea y
destruye su propia base "test_vetshop_concurrency..." en ese servidor.
"""

import os

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from .test import *  # noqa: F401,F403

_url = os.environ.get("VETSHOP_CONCURRENCY_DB_URL", "")
if not _url:
    raise ImproperlyConfigured("Falta VETSHOP_CONCURRENCY_DB_URL para backend.settings.pg_concurrency")

_db = dj_database_url.parse(_url)
_db["CONN_MAX_AGE"] = 600  # igual que producción: conexiones persistentes
_db["TEST"] = {"NAME": f"test_{_db['NAME']}"}
DATABASES = {"default": _db}

# En PostgreSQL el cerrojo de congelación nunca se usa dentro de una transacción.
VETSHOP_ALLOW_GATE_IN_ATOMIC = False
