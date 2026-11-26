from django.contrib import admin, messages

from .exceptions import FreezeLockTimeout, FreezeRowMissing, InvalidFreezeTransition
from .freeze import FreezeService
from .models import OperationsFreeze


@admin.register(OperationsFreeze)
class OperationsFreezeAdmin(admin.ModelAdmin):
    """Solo superusuarios. Los cambios se hacen con las acciones, nunca editando la fila."""

    list_display = ("state", "changed_at", "changed_by", "drain_started_at", "drained_at", "reason")
    readonly_fields = ("state", "reason", "changed_by", "changed_at", "drain_started_at", "drained_at")
    actions = ["iniciar_congelacion", "completar_congelacion", "descongelar"]

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        if not (request.user.is_active and request.user.is_superuser):
            return {}
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    @admin.action(description="1. Iniciar congelación (DRAINING)")
    def iniciar_congelacion(self, request, queryset):
        try:
            obj = FreezeService.begin(actor=request.user, reason=f"Acción del admin por {request.user.username}")
        except (FreezeLockTimeout, FreezeRowMissing) as exc:
            self.message_user(request, str(exc), messages.ERROR)
            return
        self.message_user(request, f"Estado: {obj.state}. Ahora ejecuta «Completar congelación».", messages.WARNING)

    @admin.action(description="2. Completar congelación (FROZEN tras drenar)")
    def completar_congelacion(self, request, queryset):
        try:
            # timeout + MIN_ROW_LOCK_WAIT queda por debajo del límite de Gunicorn (30 s). Repetible e idempotente.
            result = FreezeService.complete(actor=request.user, timeout=20.0)
        except (InvalidFreezeTransition, FreezeLockTimeout, FreezeRowMissing) as exc:
            self.message_user(request, str(exc), messages.ERROR)
            return
        if result.frozen:
            self.message_user(request, "FROZEN: drenaje demostrado (cerrojo exclusivo obtenido).", messages.SUCCESS)
        else:
            self.message_user(
                request,
                f"Sigue en DRAINING: {result.message}. Sesiones con el cerrojo: {result.holders}. Repite la acción.",
                messages.ERROR,
            )

    @admin.action(description="3. Descongelar (OFF)")
    def descongelar(self, request, queryset):
        try:
            obj = FreezeService.unfreeze(actor=request.user, reason=f"Acción del admin por {request.user.username}")
        except (FreezeLockTimeout, FreezeRowMissing) as exc:
            self.message_user(request, str(exc), messages.ERROR)
            return
        self.message_user(request, f"Estado: {obj.state}.", messages.SUCCESS)
