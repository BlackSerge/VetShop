from rest_framework.permissions import SAFE_METHODS, BasePermission


class CanManageAccount(BasePermission):
    """Solo un superusuario modifica o borra cuentas privilegiadas (staff o superusuario); el staff gestiona clientes.

    Sin esta regla, un staff podía cambiar el email de un superusuario y restablecer su contraseña.
    """

    message = "Solo un superusuario puede gestionar cuentas de staff o de superusuario."

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS or request.user.is_superuser:
            return True
        return not (obj.is_staff or obj.is_superuser)
