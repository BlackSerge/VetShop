from rest_framework.throttling import UserRateThrottle


class CurrentPasswordThrottle(UserRateThrottle):
    """Limita los intentos con la contraseña actual (cambiar el email, borrar la cuenta) como el cambio de contraseña.

    Comparte contador con ese endpoint; las peticiones sin `current_password` no cuentan.
    """

    scope = "password_change"

    def allow_request(self, request, view):
        if "current_password" not in request.data:
            return True
        return super().allow_request(request, view)
