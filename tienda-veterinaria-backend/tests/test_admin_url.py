"""La ruta del admin de Django sale de la configuración (ADMIN_URL)."""

from django.conf import settings
from django.urls import reverse


def test_the_admin_is_served_from_the_configured_path():
    assert reverse("admin:index") == f"/{settings.ADMIN_URL}"
