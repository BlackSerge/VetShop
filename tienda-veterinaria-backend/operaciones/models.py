from django.conf import settings
from django.db import models


class OperationsFreeze(models.Model):
    """Indicador único (fila id=1) de congelación de operaciones.

    OFF       -> operación normal.
    DRAINING  -> no se admiten operaciones nuevas; se espera a que terminen las
                 llamadas externas a Stripe ya iniciadas.
    FROZEN    -> drenaje demostrado: ninguna llamada `PaymentIntent.create` en curso.

    La fila la crea la migración 0001. Si falta, el sistema se comporta como
    congelado (fail-closed).
    """

    SINGLETON_ID = 1

    class State(models.TextChoices):
        OFF = "OFF", "Operativo"
        DRAINING = "DRAINING", "Drenando"
        FROZEN = "FROZEN", "Congelado"

    id = models.PositiveSmallIntegerField(primary_key=True, default=SINGLETON_ID, editable=False)
    state = models.CharField(max_length=10, choices=State.choices, default=State.OFF)
    reason = models.TextField(blank=True, default="")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    changed_at = models.DateTimeField(null=True, blank=True)
    drain_started_at = models.DateTimeField(null=True, blank=True)
    drained_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Congelación de operaciones"
        verbose_name_plural = "Congelación de operaciones"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1),
                name="operations_freeze_singleton",
            ),
        ]

    def __str__(self):
        return f"Operaciones: {self.get_state_display()}"
