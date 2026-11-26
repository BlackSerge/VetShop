"""Registro de incidencias de pago. Siempre se llama con el bloqueo del Cart del usuario tomado.

`details` solo contiene identificadores, estados e importes: nunca `client_secret` ni datos personales.
"""

from django.utils import timezone

from .models import PaymentIncident


def open_incident(kind, *, user_id=None, attempt=None, payment_intent_id=None, amount_cents=None, currency="",
                  details=None, reopen=False) -> PaymentIncident:
    """Crea la incidencia o devuelve la existente. Única por (PaymentIntent, tipo) y, sin PaymentIntent,
    por (intento, tipo) abierta: un webhook repetido no la duplica."""
    defaults = {
        "user_id": user_id if user_id is not None else getattr(attempt, "user_id", None),
        "attempt": attempt,
        "amount_cents": amount_cents,
        "currency": currency or "",
        "details": details or {},
    }
    if payment_intent_id:
        incident, created = PaymentIncident.objects.get_or_create(
            stripe_payment_intent_id=payment_intent_id, kind=kind, defaults=defaults
        )
    elif attempt is not None:
        incident, created = PaymentIncident.objects.get_or_create(
            attempt=attempt, kind=kind, status=PaymentIncident.Status.OPEN, defaults=defaults
        )
    else:
        incident, created = PaymentIncident.objects.create(kind=kind, **defaults), True
    if not created and reopen and incident.status == PaymentIncident.Status.RESOLVED:
        incident.status = PaymentIncident.Status.OPEN
        incident.details = {**incident.details, **(details or {})}
        incident.save(update_fields=["status", "details"])
    return incident


def resolve_incident(incident: PaymentIncident, note: str, actor=None) -> PaymentIncident:
    incident.status = PaymentIncident.Status.RESOLVED
    incident.resolution_note = note
    incident.resolved_by = actor
    incident.resolved_at = timezone.now()
    incident.save(update_fields=["status", "resolution_note", "resolved_by", "resolved_at"])
    return incident
