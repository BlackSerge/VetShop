"""
Congelación de operaciones.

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
from django.db import IntegrityError, OperationalError, connection, connections, transaction
from django.utils import timezone

from .exceptions import FreezeLockTimeout, FreezeRowMissing, InvalidFreezeTransition, OperationsFrozenError
from .models import OperationsFreeze

logger = logging.getLogger("operaciones.freeze")

# Clave del cerrojo consultivo (< 2**31: en pg_locks aparece con classid=0, objid=clave).
ADVISORY_LOCK_KEY = 734100201

# Espera máxima por la fila en begin() y unfreeze(): por debajo del límite de 30 s de Gunicorn.
ROW_LOCK_TIMEOUT = 10.0
# complete() y repair() esperan la fila como mucho el tiempo que les queda de `timeout`, y
# nunca menos que esto: su duración total queda acotada por timeout + MIN_ROW_LOCK_WAIT.
MIN_ROW_LOCK_WAIT = 1.0

_LOCK_NOT_AVAILABLE = "55P03"  # SQLSTATE de PostgreSQL al agotarse lock_timeout
_HELD_LOCKS_ATTR = "_vetshop_freeze_advisory_locks"
_ROW_MISSING = "Falta la fila de congelación: el sistema sigue cerrado. Ejecuta `manage.py ops_freeze repair`."

State = OperationsFreeze.State


def _is_postgres(conn=None) -> bool:
    return (conn or connection).vendor == "postgresql"


def _freeze_table() -> str:
    return connection.ops.quote_name(OperationsFreeze._meta.db_table)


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
    state = read_state_for_write()
    if state != State.OFF:
        raise OperationsFrozenError(state)


def _held_locks(conn) -> dict:
    """Cerrojos de la congelación que tiene la sesión actual de `conn`.

    Solo se liberan los cerrojos anotados aquí, nunca otros cerrojos consultivos de la sesión.
    """
    held = getattr(conn, _HELD_LOCKS_ATTR, None)
    if held is None or held["session"] is not conn.connection:
        # Sesión nueva: al cerrar la anterior, PostgreSQL ya liberó sus cerrojos.
        held = {"session": conn.connection, "shared": 0, "exclusive": 0}
        setattr(conn, _HELD_LOCKS_ATTR, held)
    return held


def _try_lock(cursor, mode: str) -> bool:
    function = "pg_try_advisory_lock_shared" if mode == "shared" else "pg_try_advisory_lock"
    cursor.execute(f"SELECT {function}(%s)", [ADVISORY_LOCK_KEY])
    acquired = bool(cursor.fetchone()[0])
    if acquired:
        _held_locks(connection)[mode] += 1
    return acquired


def _release_lock(conn, mode: str) -> None:
    held = getattr(conn, _HELD_LOCKS_ATTR, None)
    if not held or not held[mode]:
        return
    if conn.connection is None or held["session"] is not conn.connection:
        setattr(conn, _HELD_LOCKS_ATTR, None)  # La sesión se cerró: PostgreSQL ya liberó el cerrojo.
        return
    function = "pg_advisory_unlock_shared" if mode == "shared" else "pg_advisory_unlock"
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT {function}(%s)", [ADVISORY_LOCK_KEY])
            released = cursor.fetchone()[0]
    except Exception:
        # Sigue anotado: lo reintenta el receptor de request_finished.
        logger.exception("No se pudo liberar el cerrojo consultivo (%s)", mode)
        return
    held[mode] -= 1
    if not released:
        logger.error("El cerrojo consultivo (%s) anotado no estaba en poder de la sesión", mode)


def _release_shared_lock() -> None:
    _release_lock(connection, "shared")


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
                if _try_lock(cursor, "shared"):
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


def release_advisory_locks_after_request(sender=None, **kwargs) -> None:
    for conn in connections.all(initialized_only=True):
        held = getattr(conn, _HELD_LOCKS_ATTR, None)
        if not held or not (held["shared"] or held["exclusive"]):
            continue
        logger.error("Cerrojo consultivo de la congelación sin liberar al terminar la petición: %s", held)
        for mode in ("shared", "exclusive"):
            for _ in range(held[mode]):
                _release_lock(conn, mode)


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


@dataclass
class CompleteResult:
    frozen: bool
    state: str
    holders: Optional[list[dict]] = field(default=None)
    message: str = ""


@dataclass
class RepairResult:
    created: bool
    state: Optional[str]
    holders: Optional[list[dict]] = field(default=None)
    message: str = ""


def _actor_id(actor) -> Optional[int]:
    if actor is not None and getattr(actor, "is_authenticated", False):
        return actor.pk
    return None


def _require_outside_transaction(operation: str) -> None:
    # En PostgreSQL el cambio debe confirmarse al salir, y SET LOCAL no debe
    # extenderse a la transacción de quien llama.
    if connection.in_atomic_block and _is_postgres():
        raise RuntimeError(f"FreezeService.{operation}() no puede ejecutarse dentro de una transacción")


@contextmanager
def _freeze_row_transaction(lock_timeout: float):
    """Transacción cuya espera por bloqueos de fila no supera `lock_timeout` segundos."""
    try:
        with transaction.atomic():
            if _is_postgres():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT set_config('lock_timeout', %s, true)",
                        [f"{max(int(lock_timeout * 1000), 1)}ms"],  # 0 desactivaría el límite
                    )
            yield
    except OperationalError as exc:
        if getattr(exc.__cause__, "pgcode", None) == _LOCK_NOT_AVAILABLE:
            logger.warning("Fila de congelación bloqueada más de %.1f s: no se cambió nada", lock_timeout)
            raise FreezeLockTimeout(
                f"La fila de congelación sigue bloqueada tras {lock_timeout:.1f} s "
                "(hay una escritura en curso). No se cambió nada: reintenta."
            ) from exc
        raise


def _select_row_for_update() -> OperationsFreeze:
    try:
        return OperationsFreeze.objects.select_for_update().get(pk=OperationsFreeze.SINGLETON_ID)
    except OperationsFreeze.DoesNotExist:
        raise FreezeRowMissing(_ROW_MISSING) from None


def _row_state() -> Optional[str]:
    return OperationsFreeze.objects.filter(pk=OperationsFreeze.SINGLETON_ID).values_list("state", flat=True).first()


def _acquire_exclusive(deadline: float, poll_interval: float) -> bool:
    with connection.cursor() as cursor:
        while True:
            if _try_lock(cursor, "exclusive"):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(poll_interval)


def _remaining_row_wait(deadline: float) -> float:
    return max(deadline - time.monotonic(), MIN_ROW_LOCK_WAIT)


class FreezeService:
    @staticmethod
    def get() -> OperationsFreeze:
        return OperationsFreeze.objects.get(pk=OperationsFreeze.SINGLETON_ID)

    @staticmethod
    def begin(actor=None, reason: str = "", lock_timeout: float = ROW_LOCK_TIMEOUT) -> OperationsFreeze:
        """OFF -> DRAINING. Idempotente si ya está en DRAINING o FROZEN.

        `FOR UPDATE` sobre la fila espera a las escrituras locales que la tienen con FOR SHARE,
        como mucho `lock_timeout` segundos (después, FreezeLockTimeout sin cambios).
        """
        _require_outside_transaction("begin")
        with _freeze_row_transaction(lock_timeout):
            obj = _select_row_for_update()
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
        _require_outside_transaction("complete")
        deadline = time.monotonic() + timeout
        state = _row_state()
        if state is None:
            raise FreezeRowMissing(_ROW_MISSING)
        if state == State.FROZEN:
            return CompleteResult(frozen=True, state=state, message="Ya estaba congelado")
        if state == State.OFF:
            raise InvalidFreezeTransition("Primero hay que iniciar la congelación (estado OFF)")

        acquired = False
        if _is_postgres():
            acquired = _acquire_exclusive(deadline, poll_interval)
            if not acquired:
                holders = advisory_lock_holders()
                logger.warning("Drenaje incompleto tras %ss; cerrojo en poder de %s", timeout, holders)
                return CompleteResult(
                    frozen=False,
                    state=State.DRAINING,
                    holders=holders,
                    message="Siguen en curso llamadas externas iniciadas antes de la congelación",
                )
        try:
            with _freeze_row_transaction(_remaining_row_wait(deadline)):
                obj = _select_row_for_update()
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
                _release_lock(connection, "exclusive")

    @staticmethod
    def unfreeze(actor=None, reason: str = "", lock_timeout: float = ROW_LOCK_TIMEOUT) -> OperationsFreeze:
        """DRAINING/FROZEN -> OFF."""
        _require_outside_transaction("unfreeze")
        with _freeze_row_transaction(lock_timeout):
            obj = _select_row_for_update()
            if obj.state != State.OFF:
                obj.state = State.OFF
                obj.reason = reason
                obj.changed_by_id = _actor_id(actor)
                obj.changed_at = timezone.now()
                obj.save()
                logger.warning("Operaciones reanudadas (OFF) por %s: %s", obj.changed_by_id or "cli", reason)
            return obj

    @staticmethod
    def repair(actor=None, reason: str = "", timeout: float = 20.0, poll_interval: float = 0.25) -> RepairResult:
        """Recrea la fila si falta, siempre en FROZEN. Nunca modifica una fila existente.

        Antes de crearla obtiene el cerrojo exclusivo, como complete(): FROZEN sigue
        significando que no hay ninguna llamada externa en curso. Si no lo obtiene, no
        crea nada y el sistema sigue cerrado (sin fila se comporta como congelado).
        Para reanudar hace falta después un `unfreeze()` explícito.
        """
        _require_outside_transaction("repair")
        deadline = time.monotonic() + timeout
        existing = _row_state()
        if existing is not None:
            return RepairResult(created=False, state=existing, message="La fila existe: no se modifica")

        acquired = False
        if _is_postgres():
            acquired = _acquire_exclusive(deadline, poll_interval)
            if not acquired:
                holders = advisory_lock_holders()
                logger.error("repair: drenaje no demostrado tras %ss (cerrojo en poder de %s); fila sin crear",
                             timeout, holders)
                return RepairResult(
                    created=False,
                    state=None,
                    holders=holders,
                    message="Siguen en curso llamadas externas: no se recrea la fila y el sistema sigue cerrado",
                )
        try:
            with _freeze_row_transaction(_remaining_row_wait(deadline)):
                existing = _row_state()
                if existing is not None:
                    return RepairResult(created=False, state=existing, message="La fila existe: no se modifica")
                now = timezone.now()
                OperationsFreeze.objects.create(
                    id=OperationsFreeze.SINGLETON_ID,
                    state=State.FROZEN,
                    reason=reason,
                    changed_by_id=_actor_id(actor),
                    changed_at=now,
                    drained_at=now,
                )
            logger.critical("Fila de OperationsFreeze recreada en FROZEN por %s: %s", _actor_id(actor) or "cli", reason)
            return RepairResult(created=True, state=State.FROZEN, message="Fila recreada en FROZEN")
        except IntegrityError:
            return RepairResult(created=False, state=_row_state(), message="La fila existe: no se modifica")
        finally:
            if acquired:
                _release_lock(connection, "exclusive")
