from rest_framework import status
from rest_framework.exceptions import APIException


class OperationsFrozenError(Exception):
    """La operación se rechaza porque las operaciones no están en estado OFF."""

    def __init__(self, state):
        self.state = state
        super().__init__(f"Operaciones congeladas (estado: {state})")


class InvalidFreezeTransition(Exception):
    pass


class OperationsFrozenAPIException(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Operación no disponible temporalmente por mantenimiento."
    default_code = "operations_frozen"
