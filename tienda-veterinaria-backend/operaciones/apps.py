from django.apps import AppConfig


class OperacionesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "operaciones"
    verbose_name = "Operaciones y mantenimiento"

    def ready(self):
        from django.core.signals import request_finished

        from .freeze import release_advisory_locks_after_request

        # Red de seguridad: ningún cerrojo consultivo de sesión sobrevive a una
        # petición, aunque una ruta de error no lo haya liberado (CONN_MAX_AGE > 0).
        request_finished.connect(
            release_advisory_locks_after_request,
            dispatch_uid="operaciones.release_advisory_locks_after_request",
        )
