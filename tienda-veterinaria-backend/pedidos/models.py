from django.db import models
from django.conf import settings
from productos.models import Producto

class Order(models.Model):
    STATUS_CHOICES = (
        ('PENDING', 'Pendiente'),
        ('PAID', 'Pagado'),
        ('SHIPPED', 'Enviado'),
        ('CANCELLED', 'Cancelado'),
    )

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='orders')
    full_name = models.CharField(max_length=100)
    email = models.EmailField()
    address = models.CharField(max_length=250)
    city = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=20)
    stripe_payment_intent_id = models.CharField(max_length=100, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    total = models.DecimalField(max_digits=10, decimal_places=2)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Order {self.id} - {self.user.username}"

class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Producto, related_name='order_items', on_delete=models.CASCADE)
    price = models.DecimalField(max_digits=10, decimal_places=2) 
    quantity = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.id}"
    
    def get_cost(self):
        return self.price * self.quantity

class ExternalPaymentCall(models.Model):
    """Ticket de una llamada externa a Stripe que puede crear un cobro.

    Se inserta y confirma ANTES de la petición HTTP y se cierra después. Si el
    proceso muere en medio, queda en IN_FLIGHT: su resultado es indeterminado y
    nunca se interpreta como un fallo seguro. `db_backend_pid` permite detectar
    tickets huérfanos (abiertos sin sesión que mantenga el cerrojo consultivo).
    """

    class Kind(models.TextChoices):
        PAYMENT_INTENT_CREATE = "payment_intent.create", "PaymentIntent.create"

    class Outcome(models.TextChoices):
        IN_FLIGHT = "in_flight", "En curso"
        SUCCEEDED = "succeeded", "Correcta"
        REJECTED_PRE_EXECUTION = "rejected_pre_execution", "Rechazada sin ejecutarse"
        INDETERMINATE = "indeterminate", "Resultado indeterminado"

    kind = models.CharField(max_length=40, choices=Kind.choices)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    cart_id = models.PositiveBigIntegerField(null=True, blank=True)
    outcome = models.CharField(max_length=30, choices=Outcome.choices, default=Outcome.IN_FLIGHT)
    stripe_object_id = models.CharField(max_length=255, blank=True, default="")
    error_class = models.CharField(max_length=120, blank=True, default="")
    db_backend_pid = models.IntegerField(null=True, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["outcome"], name="extpaycall_outcome_idx")]

    def __str__(self):
        return f"{self.kind} #{self.pk} ({self.outcome})"
