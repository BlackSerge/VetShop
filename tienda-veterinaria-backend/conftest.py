"""
Fixtures globales de pytest.

pytest-django configura Django con DJANGO_SETTINGS_MODULE de pytest.ini
(backend.settings.test) y crea una base de datos de test aislada (SQLite en
memoria) para cada ejecución. No se sobrescribe django_db_setup: hacerlo
desactiva la creación de esa base de datos y los tests acabarían ejecutándose
contra la base de datos configurada en DATABASE_URL.
"""

import pytest


@pytest.fixture(autouse=True)
def enable_db_access_for_all_tests(db):
    pass


@pytest.fixture
def clear_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()
