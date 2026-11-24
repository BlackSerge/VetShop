"""
Congelación de operaciones (B0, Fase 3).

Dos mecanismos complementarios:

1. Escrituras locales (productos, categorías, imágenes, stock desde el admin):
   `assert_writes_allowed()` lee la fila de OperationsFreeze con `FOR SHARE`
   dentro de la transacción de la escritura. `FreezeService.begin()` toma la
   misma fila con `FOR UPDATE`, así que espera a las escrituras en curso: una
   escritura se confirma antes que la congelación o la ve y se rechaza.

2. Llamadas externas que pueden crear un cobro (`PaymentIntent.create`):
   `external_operation_gate()` toma un cerrojo consultivo de sesión COMPARTIDO
   antes de leer el estado y lo mantiene durante toda la llamada HTTP.
   `FreezeService.complete()` toma el cerrojo EXCLUSIVO, que solo se concede
   cuando ninguna llamada iniciada con estado OFF sigue en curso. Si un proceso
   muere, PostgreSQL cierra su sesión y libera el cerrojo.

En SQLite (tests) los cerrojos consultivos no existen: el cerrojo es una
operación vacía y la concurrencia se verifica en la suite de PostgreSQL.
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Optional

from django.conf import settings
from django.db import connection, connections, transaction
from django.utils import timezone

from .exceptions import InvalidFreezeTransition, OperationsFrozenError
from .models import OperationsFreeze

logger = logging.getLogger("operaciones.freeze")

# Clave del cerrojo consultivo (< 2**31: en pg_locks aparece con classid=0, objid=clave).
ADVISORY_LOCK_KEY = 734100201

State = OperationsFreeze.State


def _is_postgres(conn=None) -> bool:
    return (conn or connection).vendor == "postgresql"


def _freeze_table() -> str:
    return connection.ops.quote_name(OperationsFreeze._meta.db_table)


# ---------------------------------------------------------------------------
# Lectura del estado
# ---------------------------------------------------------------------------


def read_state() -> str:
    """Estado actual sin bloqueos. Si la fila no existe, se considera congelado."""
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT state FROM {_freeze_table()} WHERE id = %s", [OperationsFreeze.SINGLETON_ID])
        row = cursor.fetchone()
    if row is None:
        logger.error("Falta la fila de OperationsFreeze: se trata como FROZEN (fail-closed)")
        return State.FROZEN
    return row[0]


def read_state_for_write() -> str:
    """Estado leído con FOR SHARE. Debe llamarse dentro de la transacción de la escritura."""
    if not connection.in_atomic_block:
        raise RuntimeError("read_state_for_write() debe ejecutarse dentro de transaction.atomic()")
    lock_clause = " FOR SHARE" if _is_postgres() else ""
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT state FROM {_freeze_table()} WHERE id = %s{lock_clause}",
            [OperationsFreeze.SINGLETON_ID],
        )
        row = cursor.fetchone()
    if row is None:
        logger.error("Falta la fila de OperationsFreeze: escritura rechazada (fail-closed)")
        return State.FROZEN
    return row[0]


def assert_writes_allowed() -> None:
    """Rechaza la escritura local si las operaciones no están en OFF."""
    state = read_state_for_write()
    if state != State.OFF:
        raise OperationsFrozenError(state)


# ---------------------------------------------------------------------------
# Cerrojo consultivo para llamadas externas
# ---------------------------------------------------------------------------


def _try_shared_lock(cursor) -> bool:
    cursor.execute("SELECT pg_try_advisory_lock_shared(%s)", [ADVISORY_LOCK_KEY])
    return bool(cursor.fetchone()[0])


@contextmanager
def external_operation_gate(acquire_timeout: float = 5.0):
    """Mantiene el cerrojo compartido durante toda la operación externa.

    El estado se lee DESPUÉS de obtener el cerrojo: una operación que lee OFF
    impide que `complete()` alcance FROZEN hasta que termine.
    """
    if connection.in_atomic_block and not getattr(settings, "VETSHOP_ALLOW_GATE_IN_ATOMIC", False):
        raise RuntimeError(
            "external_operation_gate() no puede usarse dentro de una transacción: "
            "el registro previo a la llamada debe confirmarse antes de la petición HTTP"
        )

    postgres = _is_postgres()
    acquired = False
    if postgres:
        deadline = time.monotonic() + acquire_timeout
        with connection.cursor() as cursor:
            while True:
                if _try_shared_lock(cursor):
                    acquired = True
                    break
                if time.monotonic() >= deadline:
                    # El exclusivo solo se mantiene un instante al pasar a FROZEN:
                    # si no se obtiene, se trata como congelado.
                    raise OperationsFrozenError(State.DRAINING)
                time.sleep(0.05)
    try:
        state = read_state()
        if state != State.OFF:
            raise OperationsFrozenError(state)
        yield
    finally:
        if acquired:
            _release_shared_lock()


def _release_shared_lock() -> None:
    if connection.connection is None:
        return  # La conexión se cerró: PostgreSQL ya liberó el cerrojo.
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock_shared(%s)", [ADVISORY_LOCK_KEY])
    except Exception:
        logger.exception("No se pudo liberar el cerrojo consultivo compartido")


def release_advisory_locks_after_request(sender=None, **kwargs) -> None:
    """Receptor de request_finished: libera cualquier cerrojo consultivo de sesión."""
    for conn in connections.all(initialized_only=True):
        if conn.vendor != "postgresql" or conn.connection is None or conn.in_atomic_block:
            continue
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock_all()")
        except Exception:
            logger.exception("No se pudieron liberar los cerrojos consultivos al terminar la petición")


def current_backend_pid() -> Optional[int]:
    if not _is_postgres():
        return None
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        return cursor.fetchone()[0]


def advisory_lock_holders() -> Optional[list[dict]]:
    """Sesiones que tienen (o esperan) el cerrojo. None si la BD no es PostgreSQL."""
    if not _is_postgres():
        return None
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pid, mode, granted FROM pg_locks "
            "WHERE locktype = 'advisory' AND classid = 0 AND objid = %s::oid AND objsubid = 1 "
            "ORDER BY pid",
            [ADVISORY_LOCK_KEY],
        )
        return [{"pid": pid, "mode": mode, "granted": granted} for pid, mode, granted in cursor.fetchall()]


# ---------------------------------------------------------------------------
# Transiciones
# ---------------------------------------------------------------------------


@dataclass
class CompleteResult:
    frozen: bool
    state: str
    holders: Optional[list[dict]] = field(default=None)
    message: str = ""


def _actor_id(actor) -> Optional[int]:
    if actor is not None and getattr(actor, "is_authenticated", False):
        return actor.pk
    return None


class FreezeService:
    @staticmethod
    def get() -> OperationsFreeze:
        return OperationsFreeze.objects.get(pk=OperationsFreeze.SINGLETON_ID)

    @staticmethod
    def begin(actor=None, reason: str = "") -> OperationsFreeze:
        """OFF -> DRAINING. Idempotente si ya está en DRAINING o FROZEN.

        `FOR UPDATE` sobre la fila espera a las escrituras locales que la tienen con FOR SHARE.
        """
        with transaction.atomic():
            obj = OperationsFreeze.objects.select_for_update().get(pk=OperationsFreeze.SINGLETON_ID)
            if obj.state == State.OFF:
                now = timezone.now()
                obj.state = State.DRAINING
                obj.reason = reason
                obj.changed_by_id = _actor_id(actor)
                obj.changed_at = now
                obj.drain_started_at = now
                obj.drained_at = None
                obj.save()
                logger.warning("Congelación iniciada (DRAINING) por %s: %s", obj.changed_by_id or "cli", reason)
            return obj

    @staticmethod
    def complete(actor=None, timeout: float = 20.0, poll_interval: float = 0.25) -> CompleteResult:
        """DRAINING -> FROZEN, solo tras obtener el cerrojo exclusivo (drenaje demostrado).

        No cambia nada si no se obtiene el cerrojo dentro de `timeout`: el estado
        sigue en DRAINING (que ya bloquea todo lo nuevo) y se informa de quién lo tiene.
        """
        if connection.in_atomic_block and _is_postgres():
            raise RuntimeError("FreezeService.complete() no puede ejecutarse dentro de una transacción")

        state = read_state()
        if state == State.FROZEN:
            return CompleteResult(frozen=True, state=state, message="Ya estaba congelado")
        if state == State.OFF:
            raise InvalidFreezeTransition("Primero hay que iniciar la congelación (estado OFF)")

        postgres = _is_postgres()
        acquired = False
        if postgres:
            deadline = time.monotonic() + timeout
            with connection.cursor() as cursor:
                while True:
                    cursor.execute("SELECT pg_try_advisory_lock(%s)", [ADVISORY_LOCK_KEY])
                    if cursor.fetchone()[0]:
                        acquired = True
                        break
                    if time.monotonic() >= deadline:
                        holders = advisory_lock_holders()
                        logger.warning("Drenaje incompleto tras %ss; cerrojo en poder de %s", timeout, holders)
                        return CompleteResult(
                            frozen=False,
                            state=State.DRAINING,
                            holders=holders,
                            message="Siguen en curso llamadas externas iniciadas antes de la congelación",
                        )
                    time.sleep(poll_interval)
        try:
            with transaction.atomic():
                obj = OperationsFreeze.objects.select_for_update().get(pk=OperationsFreeze.SINGLETON_ID)
                if obj.state != State.DRAINING:
                    return CompleteResult(frozen=obj.state == State.FROZEN, state=obj.state,
                                          message="El estado cambió durante el drenaje")
                obj.state = State.FROZEN
                obj.drained_at = timezone.now()
                if _actor_id(actor):
                    obj.changed_by_id = _actor_id(actor)
                obj.changed_at = obj.drained_at
                obj.save()
                logger.warning("Congelación completada (FROZEN): drenaje demostrado")
                return CompleteResult(frozen=True, state=obj.state, message="Drenaje completado")
        finally:
            if acquired:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [ADVISORY_LOCK_KEY])

    @staticmethod
    def unfreeze(actor=None, reason: str = "") -> OperationsFreeze:
        """DRAINING/FROZEN -> OFF."""
        with transaction.atomic():
            obj = OperationsFreeze.objects.select_for_update().get(pk=OperationsFreeze.SINGLETON_ID)
            if obj.state != State.OFF:
                obj.state = State.OFF
                obj.reason = reason
                obj.changed_by_id = _actor_id(actor)
                obj.changed_at = timezone.now()
                obj.save()
                logger.warning("Operaciones reanudadas (OFF) por %s: %s", obj.changed_by_id or "cli", reason)
            return obj
