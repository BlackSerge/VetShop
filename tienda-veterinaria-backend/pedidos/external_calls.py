"""
Envoltura de las llamadas a Stripe que pueden crear un cobro.

Garantías:
- Mantiene el cerrojo consultivo compartido de la congelación durante toda la
  llamada (operaciones.freeze.external_operation_gate).
- El ticket ExternalPaymentCall se confirma ANTES de la petición HTTP.
- Excepción normal -> ticket cerrado como REJECTED_PRE_EXECUTION o INDETERMINATE
  y la excepción se propaga.
- Si Stripe ya respondió con éxito (`mark_succeeded`), el ticket se cierra como
  SUCCEEDED con el identificador aunque después falle otra cosa (`error_class`).
- Interrupción del proceso (BaseException que no es Exception, o muerte real)
  -> el ticket queda IN_FLIGHT: resultado indeterminado, nunca "fallo seguro".
- Si la base de datos no permite cerrar el ticket, queda IN_FLIGHT y el log
  registra el ticket, la sesión y el identificador de Stripe conocido: es la
  única constancia para la reconciliación, no una garantía de persistencia.
"""

import logging
from contextlib import contextmanager

import stripe
from django.db import transaction
from django.utils import timezone

from operaciones.freeze import current_backend_pid, external_operation_gate

from .models import ExternalPaymentCall

logger = logging.getLogger("pedidos.external_calls")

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
        self.stripe_object_id = ""

    def mark_succeeded(self, stripe_object_id: str) -> None:
        self.stripe_object_id = stripe_object_id or ""


def _close(call: ExternalPaymentCall, outcome: str, stripe_object_id: str = "", error_class: str = "") -> None:
    ExternalPaymentCall.objects.filter(pk=call.pk).update(
        outcome=outcome,
        stripe_object_id=stripe_object_id,
        error_class=error_class[:120],
        finished_at=timezone.now(),
    )


def _log_left_in_flight(call: ExternalPaymentCall, recorder: _CallRecorder, cause: str) -> None:
    logger.error(
        "ExternalPaymentCall %s queda IN_FLIGHT (%s): kind=%s user_id=%s cart_id=%s db_backend_pid=%s "
        "stripe_object_id=%s",
        call.pk, cause, call.kind, call.user_id, call.cart_id, call.db_backend_pid,
        recorder.stripe_object_id or "desconocido",
    )


@contextmanager
def external_payment_call(
    kind=ExternalPaymentCall.Kind.PAYMENT_INTENT_CREATE, user_id=None, cart_id=None, attempt_id=None, on_start=None
):
    """`on_start(call)` se ejecuta en la misma transacción que inserta el ticket (contadores del intento).

    Si lanza una excepción, el ticket se deshace y no se llama a Stripe.
    """
    with external_operation_gate():
        with transaction.atomic():
            call = ExternalPaymentCall.objects.create(
                kind=kind,
                user_id=user_id,
                cart_id=cart_id,
                attempt_id=attempt_id,
                db_backend_pid=current_backend_pid(),
            )
            if on_start is not None:
                on_start(call)
        recorder = _CallRecorder(call)
        try:
            yield recorder
        except Exception as exc:
            if recorder.stripe_object_id:
                outcome = ExternalPaymentCall.Outcome.SUCCEEDED
            else:
                outcome = classify_stripe_exception(exc)
            try:
                _close(call, outcome, stripe_object_id=recorder.stripe_object_id, error_class=type(exc).__name__)
            except Exception:
                logger.exception("No se pudo cerrar el ticket ExternalPaymentCall %s", call.pk)
                _log_left_in_flight(call, recorder, f"{type(exc).__name__} y fallo al cerrar el ticket")
            raise
        except BaseException as exc:
            _log_left_in_flight(call, recorder, f"interrupción {type(exc).__name__}")
            raise
        try:
            _close(call, ExternalPaymentCall.Outcome.SUCCEEDED, stripe_object_id=recorder.stripe_object_id)
        except Exception:
            _log_left_in_flight(call, recorder, "fallo al cerrar el ticket tras el éxito de Stripe")
            raise
