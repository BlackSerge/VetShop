"""Orden global de bloqueos del flujo de pagos: Cart -> PaymentAttempt (id ascendente) -> Producto (id ascendente).

Ninguna llamada a Stripe se hace con estos bloqueos activos.
"""

from contextlib import contextmanager

from django.conf import settings
from django.db import OperationalError, connection, transaction
from django.db.models import Q

from carrito.models import Cart

from .exceptions import PaymentBusyError
from .models import PaymentAttempt

LOCK_TIMEOUT_SECONDS = 5.0
_LOCK_NOT_AVAILABLE = "55P03"
_DEADLOCK_DETECTED = "40P01"


def set_local_lock_timeout(lock_timeout: float = None) -> None:
    """`SET LOCAL lock_timeout` de la transacción en curso (solo PostgreSQL)."""
    if connection.vendor == "postgresql":
        seconds = LOCK_TIMEOUT_SECONDS if lock_timeout is None else lock_timeout
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('lock_timeout', %s, true)", [f"{max(int(seconds * 1000), 1)}ms"])


def ensure_no_open_transaction(operation: str) -> None:
    """Las llamadas a Stripe no se hacen con una transacción abierta: retendría bloqueos de Cart e intentos.

    Mismo ajuste que el cerrojo de la congelación (`VETSHOP_ALLOW_GATE_IN_ATOMIC`): solo las pruebas de SQLite, que
    corren dentro de una transacción, lo activan.
    """
    if connection.in_atomic_block and not getattr(settings, "VETSHOP_ALLOW_GATE_IN_ATOMIC", False):
        raise RuntimeError(f"{operation} llama a Stripe y no puede ejecutarse dentro de una transacción")


def is_lock_error(exc: Exception) -> bool:
    return getattr(exc.__cause__, "pgcode", None) in (_LOCK_NOT_AVAILABLE, _DEADLOCK_DETECTED)


@contextmanager
def translate_lock_errors():
    try:
        yield
    except OperationalError as exc:
        if is_lock_error(exc):
            raise PaymentBusyError() from exc
        raise


@contextmanager
def payment_transaction(lock_timeout: float = None):
    """Transacción con `lock_timeout`; una espera agotada o un interbloqueo la deshacen y se reintenta."""
    with translate_lock_errors():
        with transaction.atomic():
            set_local_lock_timeout(lock_timeout)
            yield


def lock_user_cart(user_id: int) -> Cart:
    """Primer bloqueo del orden global y único punto de serialización por usuario.

    Si el carrito no existe se crea vacío: `get_or_create` resuelve la carrera con la
    restricción OneToOne y todos los escritores bloquean la misma fila.
    """
    cart, _ = Cart.objects.get_or_create(user_id=user_id)
    return Cart.objects.select_for_update().get(pk=cart.pk)


def lock_user_attempts(user_id: int, extra_ids=()) -> list:
    """Intentos del usuario sin terminar o con cobro sin resolver, más `extra_ids`, por id ascendente."""
    condition = (
        Q(status__in=PaymentAttempt.UNFINISHED_STATUSES)
        | Q(resolution_status=PaymentAttempt.ResolutionStatus.OPEN)
        | Q(pk__in=list(extra_ids))
    )
    return list(
        PaymentAttempt.objects.select_for_update().filter(Q(user_id=user_id) & condition).order_by("id")
    )
