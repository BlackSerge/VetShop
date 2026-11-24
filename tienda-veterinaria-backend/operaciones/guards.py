"""Protección de escrituras locales frente a la congelación (API DRF y admin de Django)."""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from .exceptions import OperationsFrozenAPIException, OperationsFrozenError
from .freeze import State, assert_writes_allowed, read_state

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class FreezeGuardedWriteMixin:
    """Para vistas DRF de administración: las peticiones de escritura se ejecutan en una
    transacción que comprueba la congelación con FOR SHARE antes de cualquier escritura.

    La comprobación va después de autenticación y permisos (un anónimo sigue recibiendo 401).
    """

    def dispatch(self, request, *args, **kwargs):
        if request.method.upper() not in SAFE_METHODS:
            with transaction.atomic():
                return super().dispatch(request, *args, **kwargs)
        return super().dispatch(request, *args, **kwargs)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method.upper() not in SAFE_METHODS:
            try:
                assert_writes_allowed()
            except OperationsFrozenError:
                raise OperationsFrozenAPIException()


def _assert_admin_write_allowed():
    try:
        assert_writes_allowed()
    except OperationsFrozenError:
        raise PermissionDenied("Operaciones congeladas por mantenimiento: no se admiten cambios.")


class FreezeGuardedAdminMixin:
    """Para ModelAdmin: sin permisos de escritura mientras no esté en OFF (interfaz) y
    comprobación transaccional en cada escritura real (garantía)."""

    def _writes_open(self):
        return read_state() == State.OFF

    def has_add_permission(self, request, *args, **kwargs):
        return self._writes_open() and super().has_add_permission(request, *args, **kwargs)

    def has_change_permission(self, request, obj=None):
        return self._writes_open() and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._writes_open() and super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            _assert_admin_write_allowed()
            super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):
        with transaction.atomic():
            _assert_admin_write_allowed()
            super().save_formset(request, form, formset, change)

    def delete_model(self, request, obj):
        with transaction.atomic():
            _assert_admin_write_allowed()
            super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        with transaction.atomic():
            _assert_admin_write_allowed()
            super().delete_queryset(request, queryset)


class FreezeGuardedInlineMixin:
    def _writes_open(self):
        return read_state() == State.OFF

    def has_add_permission(self, request, obj=None):
        return self._writes_open() and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return self._writes_open() and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._writes_open() and super().has_delete_permission(request, obj)
