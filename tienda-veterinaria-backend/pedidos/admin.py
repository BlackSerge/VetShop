from django import forms
from django.contrib import admin, messages
from django.http import HttpResponseRedirect

from . import resolution
from .exceptions import AdminActionError
from .models import PaymentAttempt, PaymentAttemptItem, PaymentIncident

_ATTEMPT_ACTIONS = [
    ("", "— Sin acción —"),
    ("resolve", "Registrar resolución del cobro (sin pedido)"),
    ("abandon", "Declarar abandonado (decisión administrativa)"),
    ("retry_cancel", "Reintentar cancelación"),
    ("reconcile", "Reconciliar con Stripe"),
]


class _SuperuserOnlyAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def response_change(self, request, obj):
        if getattr(request, "_payment_action_failed", False):
            return HttpResponseRedirect(request.path)
        return super().response_change(request, obj)


class PaymentAttemptActionForm(forms.ModelForm):
    admin_action = forms.ChoiceField(choices=_ATTEMPT_ACTIONS, required=False, label="Acción")
    resolution_kind_choice = forms.ChoiceField(
        choices=[("", "—")] + [(k, k.label) for k in resolution.RESOLUTION_KINDS], required=False,
        label="Tipo de resolución",
    )
    note = forms.CharField(widget=forms.Textarea, required=False, label="Nota (obligatoria al resolver o abandonar)")
    confirm_uncertainty = forms.BooleanField(
        required=False, label="Entiendo que no está demostrado que el PaymentIntent no exista"
    )

    class Meta:
        model = PaymentAttempt
        fields = []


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
class PaymentAttemptAdmin(_SuperuserOnlyAdmin):
    form = PaymentAttemptActionForm
    list_display = ("public_id", "user", "status", "amount_cents", "failure_reason", "created_at")
    list_filter = ("status", "resolution_status")
    search_fields = ("public_id", "stripe_payment_intent_id", "user__username", "user__email")
    inlines = [PaymentAttemptItemInline]
    readonly_fields = [f.name for f in PaymentAttempt._meta.fields]

    def save_model(self, request, obj, form, change):
        action = form.cleaned_data.get("admin_action")
        if not action:
            return
        note = form.cleaned_data.get("note")
        try:
            if action == "resolve":
                resolution.resolve_paid_attempt(obj.pk, form.cleaned_data.get("resolution_kind_choice"), note, request.user)
            elif action == "abandon":
                resolution.declare_abandoned(obj.pk, note, form.cleaned_data.get("confirm_uncertainty"), request.user)
            elif action == "retry_cancel":
                self.message_user(request, f"Resultado: {resolution.retry_cancellation(obj.pk, request.user)}")
            elif action == "reconcile":
                self.message_user(request, f"Estado tras reconciliar: {resolution.reconcile(obj.pk, request.user)}")
        except AdminActionError as exc:
            request._payment_action_failed = True
            self.message_user(request, str(exc), messages.ERROR)


class PaymentIncidentActionForm(forms.ModelForm):
    resolve = forms.BooleanField(required=False, label="Marcar como resuelta")
    note = forms.CharField(widget=forms.Textarea, required=False, label="Nota de resolución (obligatoria)")

    class Meta:
        model = PaymentIncident
        fields = []


@admin.register(PaymentIncident)
class PaymentIncidentAdmin(_SuperuserOnlyAdmin):
    form = PaymentIncidentActionForm
    list_display = ("kind", "status", "user", "stripe_payment_intent_id", "amount_cents", "created_at")
    list_filter = ("status", "kind")
    search_fields = ("stripe_payment_intent_id", "user__username")
    readonly_fields = [f.name for f in PaymentIncident._meta.fields]

    def save_model(self, request, obj, form, change):
        if not form.cleaned_data.get("resolve"):
            return
        try:
            resolution.resolve_incident_manually(obj.pk, form.cleaned_data.get("note"), request.user)
        except AdminActionError as exc:
            request._payment_action_failed = True
            self.message_user(request, str(exc), messages.ERROR)
