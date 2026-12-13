import uuid

from django.db import models
from django.conf import settings
from django.utils import timezone
from productos.models import Producto

class Order(models.Model):
    STATUS_CHOICES = (
        ('PENDING', 'Pendiente'),
        ('PAID', 'Pagado'),
        ('SHIPPED', 'Enviado'),
        ('CANCELLED', 'Cancelado'),
    )

    # PROTECT: una cuenta con pedidos no se borra, se anonimiza (UserService.anonymize_account).
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='orders')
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
    # PROTECT: las líneas de pedido son el historial de compras; un producto vendido se desactiva, no se borra.
    product = models.ForeignKey(Producto, related_name='order_items', on_delete=models.PROTECT)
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
    attempt = models.ForeignKey(
        "pedidos.PaymentAttempt", null=True, blank=True, on_delete=models.SET_NULL, related_name="external_calls"
    )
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


class PaymentAttempt(models.Model):
    """Intento de pago con instantánea inmutable del carrito.

    El pedido se crea siempre desde `items` (PaymentAttemptItem), nunca desde el carrito.
    Invariante: por usuario, como mucho un intento con `may_fulfill=True` sin terminar
    (restricción única condicional); `may_fulfill` es verdadero exactamente en los
    estados activos (restricción de comprobación).
    """

    class Status(models.TextChoices):
        CREATING = "CREATING", "Creando"
        PENDING = "PENDING", "Pendiente de pago"
        RECONCILING = "RECONCILING", "Reconciliando"
        CANCELLING = "CANCELLING", "Cancelación solicitada"
        CANCELLING_SUPERSEDED = "CANCELLING_SUPERSEDED", "Cancelación solicitada (pedido ya generado)"
        ABANDONED = "ABANDONED", "Abandonado (decisión administrativa)"
        COMPLETED = "COMPLETED", "Completado"
        CANCELLED = "CANCELLED", "Cancelado"
        FAILED = "FAILED", "Fallido"
        PAID_UNFULFILLED = "PAID_UNFULFILLED", "Cobrado sin pedido"

    ACTIVE_STATUSES = (Status.CREATING, Status.PENDING, Status.RECONCILING, Status.CANCELLING)
    # Estados que pueden cobrarse todavía o cuyo cobro sigue sin resolver.
    UNFINISHED_STATUSES = ACTIVE_STATUSES + (Status.CANCELLING_SUPERSEDED, Status.ABANDONED)

    class ResolutionStatus(models.TextChoices):
        NONE = "", "—"
        OPEN = "OPEN", "Abierta"
        RESOLVED = "RESOLVED", "Resuelta"

    class ResolutionKind(models.TextChoices):
        REFUNDED = "REFUNDED", "Reembolsado en Stripe"
        FULFILLED_MANUALLY = "FULFILLED_MANUALLY", "Pedido gestionado a mano"
        OTHER = "OTHER", "Otra"
        ADMIN_OVERRIDE = "ADMIN_OVERRIDE", "Decisión administrativa excepcional"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payment_attempts")
    cart = models.ForeignKey("carrito.Cart", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    stripe_payment_intent_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    amount_cents = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, default="usd")
    total = models.DecimalField(max_digits=10, decimal_places=2)
    items_signature = models.CharField(max_length=64)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.CREATING)
    may_fulfill = models.BooleanField(default=True)
    failure_reason = models.CharField(max_length=60, blank=True, default="")
    cancel_requested_reason = models.CharField(max_length=60, blank=True, default="")
    superseded_by_order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cancel_on_discovery = models.BooleanField(default=False)
    order = models.OneToOneField(Order, null=True, blank=True, on_delete=models.SET_NULL, related_name="payment_attempt")

    reconciling_since = models.DateTimeField(null=True, blank=True)
    stripe_first_call_at = models.DateTimeField(null=True, blank=True)
    stripe_last_call_at = models.DateTimeField(null=True, blank=True)
    stripe_calls_started = models.PositiveIntegerField(default=0)
    stripe_calls_rejected_pre_execution = models.PositiveIntegerField(default=0)
    stripe_calls_indeterminate = models.PositiveIntegerField(default=0)
    stripe_calls_succeeded = models.PositiveIntegerField(default=0)

    paid_amount_cents = models.PositiveBigIntegerField(null=True, blank=True)
    paid_currency = models.CharField(max_length=3, blank=True, default="")
    paid_at = models.DateTimeField(null=True, blank=True)

    resolution_status = models.CharField(
        max_length=10, choices=ResolutionStatus.choices, blank=True, default=ResolutionStatus.NONE
    )
    resolution_kind = models.CharField(max_length=20, choices=ResolutionKind.choices, blank=True, default="")
    resolution_note = models.TextField(blank=True, default="")
    uncertainty_acknowledged = models.BooleanField(default=False)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(may_fulfill=True, status__in=["CREATING", "PENDING", "RECONCILING", "CANCELLING"]),
                name="paymentattempt_one_fulfillable_per_user",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status__in=["CREATING", "PENDING", "RECONCILING", "CANCELLING"], may_fulfill=True)
                    | (
                        ~models.Q(status__in=["CREATING", "PENDING", "RECONCILING", "CANCELLING"])
                        & models.Q(may_fulfill=False)
                    )
                ),
                name="paymentattempt_may_fulfill_matches_status",
            ),
            models.CheckConstraint(condition=models.Q(amount_cents__gt=0), name="paymentattempt_amount_positive"),
            models.CheckConstraint(
                condition=(
                    models.Q(resolution_status="RESOLVED", resolved_at__isnull=False) & ~models.Q(resolution_kind="")
                    | (
                        ~models.Q(resolution_status="RESOLVED")
                        & models.Q(resolved_at__isnull=True, resolved_by__isnull=True, resolution_kind="")
                    )
                ),
                name="paymentattempt_resolution_coherent",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "CREATING", "PENDING", "RECONCILING", "CANCELLING", "CANCELLING_SUPERSEDED",
                        "ABANDONED", "COMPLETED", "CANCELLED", "FAILED", "PAID_UNFULFILLED",
                    ]
                ),
                name="paymentattempt_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "status"], name="paymentattempt_user_status_idx"),
            models.Index(fields=["status"], name="paymentattempt_status_idx"),
        ]

    def __str__(self):
        return f"PaymentAttempt {self.public_id} ({self.status})"

    @property
    def idempotency_key(self) -> str:
        return f"vetshop-attempt-{self.public_id}"

    @property
    def unrecorded_stripe_calls(self) -> int:
        """Llamadas iniciadas sin desenlace registrado (el proceso murió a mitad): cuentan como indeterminadas."""
        recorded = (
            self.stripe_calls_rejected_pre_execution + self.stripe_calls_indeterminate + self.stripe_calls_succeeded
        )
        return max(self.stripe_calls_started - recorded, 0)

    @property
    def stripe_outcome_certain_absent(self) -> bool:
        """Solo hay certeza de que no existe PaymentIntent si Stripe nunca fue llamado o rechazó todo sin ejecutar."""
        return self.stripe_calls_started == self.stripe_calls_rejected_pre_execution


class PaymentAttemptItem(models.Model):
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Producto, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Sin clave foránea: no cambia aunque `product` pase a nulo.
    product_id_snapshot = models.PositiveBigIntegerField()
    product_name = models.CharField(max_length=255)
    sku = models.CharField(max_length=50, blank=True, default="")
    regular_price = models.DecimalField(max_digits=10, decimal_places=2)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()
    line_total = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["product_id_snapshot"]
        constraints = [
            models.UniqueConstraint(fields=["attempt", "product_id_snapshot"], name="paymentattemptitem_unique_product"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="paymentattemptitem_quantity_positive"),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"


class PaymentIncident(models.Model):
    """Anomalía de un cobro o de la reconciliación que requiere revisión manual."""

    class Kind(models.TextChoices):
        PAID_AFTER_ABANDON = "paid_after_abandon", "Cobrado tras abandonar"
        PAID_AFTER_CANCEL = "paid_after_cancel", "Cobrado tras cancelar"
        PAID_AFTER_SUPERSEDED = "paid_after_superseded", "Cobrado tras generar otro pedido"
        PAID_AFTER_FAILED = "paid_after_failed", "Cobrado en un intento fallido"
        DUPLICATE_PAYMENT_INTENT = "duplicate_payment_intent", "PaymentIntent duplicado"
        UNKNOWN_PAYMENT_INTENT = "unknown_payment_intent", "PaymentIntent desconocido"
        CANDIDATE_PAID = "candidate_paid", "Candidato cobrado"
        MULTIPLE_ATTEMPTS_PAID = "multiple_attempts_paid", "Varios intentos cobrados"
        CANCEL_UNCONFIRMED = "cancel_unconfirmed", "Cancelación sin confirmar"
        RECONCILE_AMOUNT_MISMATCH = "reconcile_amount_mismatch", "Reconciliación: importe distinto"
        RECONCILE_MULTIPLE_CANDIDATES = "reconcile_multiple_candidates", "Reconciliación: varios candidatos"
        RECONCILE_INCOMPLETE_SEARCH = "reconcile_incomplete_search", "Reconciliación: búsqueda incompleta"
        UNEXPECTED_PI_STATUS = "unexpected_pi_status", "Estado de PaymentIntent inesperado"
        ADMIN_OVERRIDE_ABANDON = "admin_override_abandon", "Abandono por decisión administrativa"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Abierta"
        RESOLVED = "RESOLVED", "Resuelta"

    # Incidencias abiertas que bloquean nuevos pagos del usuario.
    BLOCKING_KINDS = (
        Kind.PAID_AFTER_ABANDON,
        Kind.PAID_AFTER_CANCEL,
        Kind.PAID_AFTER_SUPERSEDED,
        Kind.PAID_AFTER_FAILED,
        Kind.DUPLICATE_PAYMENT_INTENT,
        Kind.CANDIDATE_PAID,
        Kind.MULTIPLE_ATTEMPTS_PAID,
        Kind.CANCEL_UNCONFIRMED,
        Kind.UNEXPECTED_PI_STATUS,
    )

    kind = models.CharField(max_length=40, choices=Kind.choices)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    attempt = models.ForeignKey(PaymentAttempt, null=True, blank=True, on_delete=models.SET_NULL, related_name="incidents")
    stripe_payment_intent_id = models.CharField(max_length=100, null=True, blank=True)
    amount_cents = models.PositiveBigIntegerField(null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True, default="")
    details = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    resolution_note = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["stripe_payment_intent_id", "kind"],
                condition=models.Q(stripe_payment_intent_id__isnull=False),
                name="paymentincident_unique_pi_kind",
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(kind="multiple_attempts_paid", status="OPEN"),
                name="paymentincident_one_open_group_per_user",
            ),
        ]
        indexes = [models.Index(fields=["status", "kind"], name="payincident_status_kind_idx")]

    def __str__(self):
        return f"{self.kind} ({self.status})"


class OrderNotification(models.Model):
    """Evento de una Outbox transaccional: se crea en la misma transacción que el pedido.

    Entrega at-least-once. PENDING -> SENDING (reclamación atómica con lease) -> SENT; un fallo vuelve a
    PENDING con backoff o, agotados los intentos, pasa a FAILED. Un lease vencido permite recuperar el
    evento de un proceso que murió; si SMTP aceptó el correo antes de guardar SENT, se reenviará.
    """

    class Kind(models.TextChoices):
        ORDER_CONFIRMATION = "order_confirmation", "Confirmación de pedido"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendiente"
        SENDING = "SENDING", "Enviando (reclamada)"
        SENT = "SENT", "Enviada"
        FAILED = "FAILED", "Fallida (intentos agotados)"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=40, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True, default="")
    lease_token = models.UUIDField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["order", "kind"], name="ordernotification_unique_order_kind"),
            models.CheckConstraint(
                condition=models.Q(status__in=["PENDING", "SENDING", "SENT", "FAILED"]),
                name="ordernotification_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="SENDING", lease_token__isnull=False, lease_expires_at__isnull=False)
                    | (
                        ~models.Q(status="SENDING")
                        & models.Q(lease_token__isnull=True, lease_expires_at__isnull=True)
                    )
                ),
                name="ordernotification_lease_matches_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="SENT", sent_at__isnull=False)
                    | (~models.Q(status="SENT") & models.Q(sent_at__isnull=True))
                ),
                name="ordernotification_sent_at_matches_status",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="ordernotif_status_next_idx"),
            models.Index(fields=["status", "lease_expires_at"], name="ordernotif_status_lease_idx"),
        ]

    def __str__(self):
        return f"{self.kind} del pedido {self.order_id} ({self.status})"

