from rest_framework import status
from rest_framework.exceptions import APIException


class OperationsFrozenError(Exception):
    def __init__(self, state):
        self.state = state
        super().__init__(f"Operaciones congeladas (estado: {state})")


class InvalidFreezeTransition(Exception):
    pass


class FreezeLockTimeout(Exception):
    """La fila de congelación sigue bloqueada tras el plazo: no se cambió nada, se puede reintentar."""


class FreezeRowMissing(Exception):
    """Falta la fila de congelación: el sistema sigue cerrado hasta `ops_freeze repair`."""


class OperationsFrozenAPIException(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Operación no disponible temporalmente por mantenimiento."
    default_code = "operations_frozen"
