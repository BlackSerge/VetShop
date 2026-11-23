"""
Fixtures globales de pytest.

pytest-django configura Django con --ds=backend.settings.test (addopts de
pytest.ini, que tiene prioridad sobre la variable de entorno
DJANGO_SETTINGS_MODULE) y crea una base de datos de test aislada (SQLite en
memoria) para cada ejecución. No se sobrescribe django_db_setup: hacerlo
desactiva la creación de esa base de datos y los tests acabarían ejecutándose
contra la base de datos configurada en DATABASE_URL.
"""

import pytest


def _unsafe_database_reason(settings):
    """Motivo por el que la configuración de BD no es segura, o None si lo es.

    Solo lee settings.DATABASES: no abre ninguna conexión.
    """
    if not settings.configured:
        return "Django no está configurado (¿se desactivó pytest-django?)."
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
            "aislada backend.settings.test (SQLite en memoria). "
            f"Motivo: {reason}. Settings en uso: {module!r}. "
            "No pases --ds con otra configuración ni desactives addopts de pytest.ini."
        )


@pytest.fixture(autouse=True)
def enable_db_access_for_all_tests(db):
    pass


@pytest.fixture
def clear_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()
