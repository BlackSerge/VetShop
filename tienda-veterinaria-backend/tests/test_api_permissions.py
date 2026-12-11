"""Permisos de la API: el valor por defecto es privado y la superficie pública es una lista cerrada."""

import pytest
from django.conf import settings
from django.urls import get_resolver
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.test import APIClient
from rest_framework.views import APIView

# Rutas que se pueden usar sin autenticación (incluye los endpoints de SimpleJWT, que declaran `permission_classes = ()`).
PUBLIC_ROUTES = {
    "api/carrito/cart/",
    "api/carrito/cart/items/<int:item_id>/",
    "api/cuentas/registro/",
    "api/cuentas/restablecer-contrasena/confirmar/",
    "api/cuentas/restablecer-contrasena/solicitar/",
    "api/cuentas/token/",
    "api/cuentas/token/refresh/",
    "api/cuentas/token/verify/",
    "api/docs/",
    "api/ops/maintenance/",  # sin JWT: exige su propio token (MAINTENANCE_TOKEN) y responde 404 sin él
    "api/schema/",
    "api/pedidos/webhook/",
    "api/productos/brands/",
    "api/productos/categorias/",
    "api/productos/categorias/<slug:slug>/",
    "api/productos/items/",
    "api/productos/items/<slug:slug>/",
}


def routed_api_views():
    found = {}

    def walk(patterns, prefix=""):
        for pattern in patterns:
            if hasattr(pattern, "url_patterns"):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
                continue
            cls = getattr(pattern.callback, "cls", None) or getattr(pattern.callback, "view_class", None)
            if cls is not None and issubclass(cls, APIView):
                found[prefix + str(pattern.pattern)] = cls

    walk(get_resolver().url_patterns)
    return found


def declares_permissions(cls):
    """True si alguna clase de la jerarquía fuera de DRF define `permission_classes` (no se hereda el valor por defecto)."""
    return any(
        "permission_classes" in base.__dict__ and not base.__module__.startswith("rest_framework.views")
        for base in cls.__mro__
    )


def test_default_permission_is_authenticated():
    assert settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] == ("rest_framework.permissions.IsAuthenticated",)


def test_a_view_without_its_own_permissions_is_private():
    class NewView(APIView):
        pass

    assert NewView.permission_classes == [IsAuthenticated]


def test_every_routed_api_view_declares_its_permissions():
    undeclared = sorted(route for route, cls in routed_api_views().items() if not declares_permissions(cls))
    assert undeclared == []


def test_public_surface_is_a_closed_list():
    public = {
        route
        for route, cls in routed_api_views().items()
        if not cls.permission_classes or any(issubclass(p, AllowAny) for p in cls.permission_classes)
    }
    assert public == PUBLIC_ROUTES


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path", ["/api/productos/items/", "/api/productos/categorias/", "/api/productos/brands/", "/api/docs/", "/api/schema/"]
)
def test_public_endpoints_answer_without_authentication(path):
    assert APIClient().get(path).status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path", ["/api/cuentas/registro/", "/api/cuentas/token/", "/api/cuentas/restablecer-contrasena/solicitar/"]
)
def test_public_post_endpoints_reach_their_validation_without_authentication(path):
    response = APIClient().post(path, {}, format="json")
    assert response.status_code in (400, 401) and response.status_code != 403


@pytest.mark.django_db
@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/api/pedidos/my-orders/"),
        ("get", "/api/cuentas/perfil/"),
        ("post", "/api/pedidos/create-payment-intent/"),
        ("get", "/api/pedidos/admin/orders/"),
        ("get", "/api/ops/status/"),
        ("get", "/api/cuentas/admin/users/"),
    ],
)
def test_private_endpoints_reject_anonymous_requests(method, path):
    assert getattr(APIClient(), method)(path).status_code in (401, 403)
