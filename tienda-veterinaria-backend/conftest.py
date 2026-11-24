"""
Fixtures globales de pytest.

pytest-django configura Django con --ds=backend.settings.test (addopts de
pytest.ini, que tiene prioridad sobre la variable de entorno
DJANGO_SETTINGS_MODULE) y crea una base de datos de test aislada (SQLite en
memoria) para cada ejecución. No se sobrescribe django_db_setup: hacerlo
desactiva la creación de esa base de datos y los tests acabarían ejecutándose
contra la base de datos configurada en DATABASE_URL.
"""

import os

import pytest

# Excepción estricta (Fase 3): PostgreSQL local y aislado solo para las pruebas de
# concurrencia. Cualquier otra configuración sigue exigiendo SQLite en memoria.
_PG_TEST_SETTINGS = "backend.settings.pg_concurrency"
_PG_ALLOWED_HOSTS = {"vetshop-concurrency-pg", "localhost", "127.0.0.1"}
_PG_NAME_PREFIX = "vetshop_concurrency"


def _postgres_exception_reason(settings):
    """None si la configuración cumple TODAS las condiciones de la excepción PostgreSQL."""
    if os.environ.get("VETSHOP_ALLOW_PG_CONCURRENCY_TESTS") != "1":
        return "PostgreSQL requiere VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1"
    for alias, db in settings.DATABASES.items():
        engine = db.get("ENGINE")
        host = db.get("HOST")
        name = db.get("NAME") or ""
        test_name = (db.get("TEST") or {}).get("NAME") or ""
        if engine != "django.db.backends.postgresql":
            return f"la base de datos '{alias}' usa ENGINE={engine!r}"
        if host not in _PG_ALLOWED_HOSTS:
            return f"la base de datos '{alias}' usa HOST={host!r}, fuera de la lista local permitida"
        if not name.startswith(_PG_NAME_PREFIX):
            return f"la base de datos '{alias}' usa NAME={name!r}; debe empezar por {_PG_NAME_PREFIX!r}"
        if not test_name.startswith("test_" + _PG_NAME_PREFIX):
            return f"la base de datos '{alias}' usa TEST NAME={test_name!r}"
    return None


def _unsafe_database_reason(settings):
    """Motivo por el que la configuración de BD no es segura, o None si lo es.

    Solo lee settings.DATABASES: no abre ninguna conexión.
    """
    if not settings.configured:
        return "Django no está configurado (¿se desactivó pytest-django?)."
    if getattr(settings, "SETTINGS_MODULE", None) == _PG_TEST_SETTINGS:
        return _postgres_exception_reason(settings)
    for alias, db in settings.DATABASES.items():
        engine = db.get("ENGINE")
        name = db.get("NAME")
        test_name = (db.get("TEST") or {}).get("NAME")
        if engine != "django.db.backends.sqlite3":
            return f"la base de datos '{alias}' usa ENGINE={engine!r}"
        if name != ":memory:":
            return f"la base de datos '{alias}' usa NAME={name!r}"
        if test_name not in (None, ":memory:"):
            return f"la base de datos '{alias}' usa TEST NAME={test_name!r}"
    return None


def pytest_configure(config):
    """Barrera de seguridad: aborta antes de recoger o ejecutar ningún test.

    Se ejecuta después de que pytest-django configure Django y antes de la
    recolección y de cualquier fixture que cree o use una base de datos.
    """
    from django.conf import settings

    reason = _unsafe_database_reason(settings)
    if reason:
        module = getattr(settings, "SETTINGS_MODULE", None) if settings.configured else None
        raise pytest.UsageError(
            "Ejecución de tests bloqueada: solo pueden ejecutarse con la configuración "
            "aislada backend.settings.test (SQLite en memoria) o con la excepción "
            "PostgreSQL local de backend.settings.pg_concurrency. "
            f"Motivo: {reason}. Settings en uso: {module!r}. "
            "No pases --ds con otra configuración ni desactives addopts de pytest.ini."
        )


def pytest_collection_modifyitems(config, items):
    """Las pruebas marcadas `postgres` solo se ejecutan con la excepción PostgreSQL."""
    from django.conf import settings

    if settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql":
        return
    skip = pytest.mark.skip(reason="Requiere backend.settings.pg_concurrency (PostgreSQL local aislado)")
    for item in items:
        if "postgres" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def enable_db_access_for_all_tests(db):
    # La fila de congelación la crea una migración; los tests transaccionales vacían
    # las tablas entre pruebas, así que se recrea en estado OFF.
    from operaciones.models import OperationsFreeze

    OperationsFreeze.objects.get_or_create(pk=OperationsFreeze.SINGLETON_ID, defaults={"state": "OFF"})


@pytest.fixture
def clear_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()
