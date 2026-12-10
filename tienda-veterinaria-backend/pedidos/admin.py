"""Administración de pagos: fichas de solo lectura y acciones mediante vistas propias.

Django envuelve todo POST del formulario de cambio en `transaction.atomic`; ejecutar ahí `cancel`, `retrieve` o
`list` de Stripe mantendría bloqueos de Cart e intentos durante la llamada externa. Por eso el formulario estándar
ya no guarda nada (`has_change_permission` es siempre False) y cada acción es un POST a su propia vista, que no
abre ninguna transacción: las transacciones las abren los servicios de `pedidos.resolution`, que revalidan el
estado bajo bloqueo. Las vistas solo comprueban permisos, leen campos de formulario en una lista blanca y
delegan en un servicio; no contienen reglas de negocio ni tocan los modelos.
"""

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseNotAllowed, HttpResponseRedirect
from django.urls import path, reverse

from . import resolution
from .exceptions import AdminActionError, PaymentFlowError
from .models import PaymentAttempt, PaymentAttemptItem, PaymentIncident

_REMOTE_OUTCOMES = {
    "cancelled": "Stripe confirmó la cancelación: intento CANCELLED.",
    "paid": "El PaymentIntent resultó cobrado: se procesó el cobro.",
    "unresolved": "Sin certeza todavía: la cancelación sigue sin confirmarse.",
}


def _is_superuser(user) -> bool:
    return bool(user.is_active and user.is_superuser)


class _SuperuserActionAdmin(admin.ModelAdmin):
    """Solo lectura para superusuarios; las acciones se registran en `action_handlers()`."""

    def has_module_permission(self, request):
        return _is_superuser(request.user)

    def has_view_permission(self, request, obj=None):
        return _is_superuser(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    # -- acciones ---------------------------------------------------------------------------------
    def action_handlers(self) -> dict:
        raise NotImplementedError

    def available_actions(self, obj) -> list:
        """Solo para dibujar los formularios: el servidor vuelve a comprobarlo todo al recibir el POST."""
        raise NotImplementedError

    def get_urls(self):
        info = (self.opts.app_label, self.opts.model_name)
        action = path(
            "<int:object_id>/accion/<slug:action>/",
            self.admin_site.admin_view(self.action_view),  # autenticación de staff y CSRF
            name="%s_%s_action" % info,
        )
        return [action] + super().get_urls()

    def action_view(self, request, object_id, action):
        if not _is_superuser(request.user):
            raise PermissionDenied
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        handler = self.action_handlers().get(action)
        if handler is None:
            raise Http404
        obj = self.get_queryset(request).filter(pk=object_id).first()
        if obj is None:
            raise Http404
        try:
            self.message_user(request, handler(request, obj), messages.SUCCESS)
        except (AdminActionError, PaymentFlowError) as exc:
            self.message_user(request, str(exc), messages.ERROR)
        return HttpResponseRedirect(
            reverse("admin:%s_%s_change" % (self.opts.app_label, self.opts.model_name), args=[obj.pk])
        )

    def action_url(self, obj, name: str) -> str:
        return reverse("admin:%s_%s_action" % (self.opts.app_label, self.opts.model_name), args=[obj.pk, name])

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra = dict(extra_context or {})
        obj = self.get_queryset(request).filter(pk=object_id).first() if str(object_id).isdigit() else None
        extra["payment_actions"] = self.available_actions(obj) if obj is not None and _is_superuser(request.user) else []
        return super().change_view(request, object_id, form_url, extra)


class PaymentAttemptItemInline(admin.TabularInline):
    model = PaymentAttemptItem
    extra = 0
    can_delete = False
    readonly_fields = [f.name for f in PaymentAttemptItem._meta.fields]

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PaymentAttempt)
class PaymentAttemptAdmin(_SuperuserActionAdmin):
    list_display = ("public_id", "user", "status", "amount_cents", "failure_reason", "created_at")
    list_filter = ("status", "resolution_status")
    search_fields = ("public_id", "stripe_payment_intent_id", "user__username", "user__email")
    inlines = [PaymentAttemptItemInline]
    readonly_fields = [f.name for f in PaymentAttempt._meta.fields]
    change_form_template = "admin/pedidos/paymentattempt/change_form.html"

    def action_handlers(self):
        return {
            "refund": self._refund,
            "resolve": self._resolve,
            "abandon": self._abandon,
            "retry_cancel": self._retry_cancel,
            "reconcile": self._reconcile,
        }

    def _resolve(self, request, attempt):
        resolution.resolve_paid_attempt(
            attempt.pk, request.POST.get("resolution_kind", ""), request.POST.get("note", ""), request.user
        )
        return "Resolución del cobro registrada."

    def _refund(self, request, attempt):
        refund_id = resolution.refund_paid_attempt(
            attempt.pk, request.POST.get("note", ""), request.POST.get("confirm_refund") == "on", request.user
        )
        return f"Reembolso {refund_id} confirmado por Stripe y resolución registrada."

    def _abandon(self, request, attempt):
        resolution.declare_abandoned(
            attempt.pk, request.POST.get("note", ""), request.POST.get("confirm_uncertainty") == "on", request.user
        )
        return "Intento declarado abandonado (decisión administrativa con incertidumbre residual)."

    def _retry_cancel(self, request, attempt):
        return _REMOTE_OUTCOMES[resolution.retry_cancellation(attempt.pk, request.user)]

    def _reconcile(self, request, attempt):
        return f"Reconciliación hecha: el intento está ahora en {resolution.reconcile(attempt.pk, request.user)}."

    def available_actions(self, attempt):
        S, R = PaymentAttempt.Status, PaymentAttempt.ResolutionStatus
        note = {"name": "note", "label": "Nota (obligatoria)", "type": "textarea"}
        actions = []
        if attempt.status == S.PAID_UNFULFILLED and attempt.resolution_status == R.OPEN:
            if attempt.stripe_payment_intent_id:
                actions.append({
                    "name": "refund", "label": "Reembolsar en Stripe", "button": "Reembolsar",
                    "help": "Reembolsa el cobro completo en Stripe y registra la resolución cuando Stripe lo confirma.",
                    "fields": [
                        note,
                        {"name": "confirm_refund", "type": "checkbox",
                         "label": "Confirmo el reembolso total de este cobro"},
                    ],
                })
            actions.append({
                "name": "resolve", "label": "Registrar resolución del cobro (sin pedido)", "button": "Registrar",
                "help": "Solo registra una decisión ya hecha fuera de Stripe o del sistema (no reembolsa ni crea pedidos).",
                "fields": [
                    {"name": "resolution_kind", "label": "Tipo", "type": "select",
                     "choices": [(k.value, k.label) for k in resolution.RESOLUTION_KINDS]},
                    note,
                ],
            })
        if attempt.status == S.RECONCILING:
            actions.append({
                "name": "abandon", "label": "Declarar abandonado (decisión administrativa)", "button": "Declarar abandonado",
                "help": "Excepcional: exige más de 24 h en RECONCILING y que no se conozca ningún PaymentIntent.",
                "fields": [
                    note,
                    {"name": "confirm_uncertainty", "type": "checkbox",
                     "label": "Entiendo que no está demostrado que el PaymentIntent no exista"},
                ],
            })
        if attempt.status in (S.CANCELLING, S.CANCELLING_SUPERSEDED):
            actions.append({"name": "retry_cancel", "label": "Reintentar cancelación", "button": "Reintentar", "fields": []})
        if attempt.status == S.RECONCILING or (attempt.status == S.ABANDONED and attempt.cancel_on_discovery):
            actions.append({"name": "reconcile", "label": "Reconciliar con Stripe", "button": "Reconciliar", "fields": []})
        for action in actions:
            action["url"] = self.action_url(attempt, action["name"])
        return actions


@admin.register(PaymentIncident)
class PaymentIncidentAdmin(_SuperuserActionAdmin):
    list_display = ("kind", "status", "user", "stripe_payment_intent_id", "amount_cents", "created_at")
    list_filter = ("status", "kind")
    search_fields = ("stripe_payment_intent_id", "user__username")
    readonly_fields = [f.name for f in PaymentIncident._meta.fields]
    change_form_template = "admin/pedidos/paymentincident/change_form.html"

    def action_handlers(self):
        return {"resolve": self._resolve}

    def _resolve(self, request, incident):
        resolution.resolve_incident_manually(incident.pk, request.POST.get("note", ""), request.user)
        return "Incidencia resuelta."

    def available_actions(self, incident):
        if incident.status != PaymentIncident.Status.OPEN:
            return []
        return [{
            "name": "resolve", "label": "Marcar como resuelta", "button": "Resolver",
            "url": self.action_url(incident, "resolve"),
            "fields": [{"name": "note", "label": "Nota de resolución (obligatoria)", "type": "textarea"}],
        }]
