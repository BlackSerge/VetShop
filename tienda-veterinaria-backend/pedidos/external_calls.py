"""
Envoltura de las llamadas a Stripe que pueden crear un cobro (B0, Fase 3).

    with external_payment_call(user_id=..., cart_id=...) as call:
        intent = stripe.PaymentIntent.create(...)
        call.mark_succeeded(intent.id)

Garantías:
- Mantiene el cerrojo consultivo compartido de la congelación durante toda la
  llamada (operaciones.freeze.external_operation_gate).
- El ticket ExternalPaymentCall se confirma ANTES de la petición HTTP.
- Excepción normal -> ticket cerrado como REJECTED_PRE_EXECUTION o INDETERMINATE
  y la excepción se propaga.
- Interrupción del proceso (BaseException que no es Exception, o muerte real)
  -> el ticket queda IN_FLIGHT: resultado indeterminado, nunca "fallo seguro".
"""

from contextlib import contextmanager

import stripe
from django.utils import timezone

from operaciones.freeze import current_backend_pid, external_operation_gate

from .models import ExternalPaymentCall

# Errores que Stripe documenta como rechazados antes de ejecutarse (no guardan resultado).
_REJECTED_PRE_EXECUTION = (
    stripe.InvalidRequestError,
    stripe.AuthenticationError,
    stripe.PermissionError,
)


def classify_stripe_exception(exc: BaseException) -> str:
    if isinstance(exc, _REJECTED_PRE_EXECUTION):
        return ExternalPaymentCall.Outcome.REJECTED_PRE_EXECUTION
    return ExternalPaymentCall.Outcome.INDETERMINATE


class _CallRecorder:
    def __init__(self, call: ExternalPaymentCall):
        self.call = call
        self._stripe_object_id = ""

    def mark_succeeded(self, stripe_object_id: str) -> None:
        self._stripe_object_id = stripe_object_id or ""


def _close(call: ExternalPaymentCall, outcome: str, stripe_object_id: str = "", error_class: str = "") -> None:
    ExternalPaymentCall.objects.filter(pk=call.pk).update(
        outcome=outcome,
        stripe_object_id=stripe_object_id,
        error_class=error_class[:120],
        finished_at=timezone.now(),
    )


@contextmanager
def external_payment_call(kind=ExternalPaymentCall.Kind.PAYMENT_INTENT_CREATE, user_id=None, cart_id=None):
    with external_operation_gate():
        call = ExternalPaymentCall.objects.create(
            kind=kind,
            user_id=user_id,
            cart_id=cart_id,
            db_backend_pid=current_backend_pid(),
        )
        recorder = _CallRecorder(call)
        try:
            yield recorder
        except Exception as exc:
            _close(call, classify_stripe_exception(exc), error_class=type(exc).__name__)
            raise
        # Sin excepción: la llamada respondió.
        _close(call, ExternalPaymentCall.Outcome.SUCCEEDED, stripe_object_id=recorder._stripe_object_id)
