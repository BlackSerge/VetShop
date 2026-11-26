

class OrderServiceError(Exception):
 

    def __init__(self, message: str, code: str = "ORDER_ERROR"):
        self.message = message
        self.code = code
        super().__init__(self.message)


class OrderNotFoundError(OrderServiceError):
   

    def __init__(self, order_id: int):
        message = f"Orden con id={order_id} no encontrada"
        super().__init__(message, "ORDER_NOT_FOUND")


class CartEmptyError(OrderServiceError):


    def __init__(self):
        message = "El carrito está vacío"
        super().__init__(message, "CART_EMPTY")


class CartNotFoundError(OrderServiceError):
  

    def __init__(self, user_id: int):
        message = f"Carrito no encontrado para usuario id={user_id}"
        super().__init__(message, "CART_NOT_FOUND")


class InsufficientStockError(OrderServiceError):
  

    def __init__(self, product_name: str):
        message = f"Stock insuficiente para '{product_name}'"
        super().__init__(message, "INSUFFICIENT_STOCK")


class InvalidAddressError(OrderServiceError):
   
    def __init__(self, missing_fields: list):
        message = f"Dirección incompleta. Campos faltantes: {', '.join(missing_fields)}"
        super().__init__(message, "INVALID_ADDRESS")


class StripePaymentError(OrderServiceError):
   

    def __init__(self, error_message: str):
        message = f"Error de pago Stripe: {error_message}"
        super().__init__(message, "STRIPE_PAYMENT_ERROR")


class StripeWebhookError(OrderServiceError):
   

    def __init__(self, reason: str):
        message = f"Error en webhook: {reason}"
        super().__init__(message, "STRIPE_WEBHOOK_ERROR")


class PaymentIntentNotFoundError(OrderServiceError):


    def __init__(self, intent_id: str):
        message = f"PaymentIntent '{intent_id}' no encontrado en Stripe"
        super().__init__(message, "PAYMENT_INTENT_NOT_FOUND")


class DuplicateOrderError(OrderServiceError):
    

    def __init__(self, payment_intent_id: str):
        message = f"Orden para PaymentIntent '{payment_intent_id}' ya existe"
        super().__init__(message, "DUPLICATE_ORDER")


class InvalidOrderStatusError(OrderServiceError):
   

    def __init__(self, current_status: str, operation: str):
        message = f"Operación '{operation}' no permitida para orden en estado '{current_status}'"
        super().__init__(message, "INVALID_ORDER_STATUS")


class EmailNotificationError(OrderServiceError):
    

    def __init__(self, recipient: str):
        message = f"Error al enviar email a '{recipient}'"
        super().__init__(message, "EMAIL_NOTIFICATION_ERROR")


class PaymentFlowError(OrderServiceError):
    """Error del flujo de pago con respuesta HTTP definida. `public_message` nunca contiene texto de Stripe."""

    http_status = 400
    public_message = "No se pudo iniciar el pago."

    def __init__(self, message: str = "", code: str = "PAYMENT_FLOW_ERROR"):
        super().__init__(message or self.public_message, code)


class PaymentBlockedError(PaymentFlowError):
    http_status = 409
    public_message = "Tienes un pago pendiente o sin resolver. No se puede iniciar otro todavía."

    def __init__(self, message: str = ""):
        super().__init__(message, "PAYMENT_BLOCKED")


class PaymentBusyError(PaymentFlowError):
    http_status = 409
    public_message = "El pago está siendo procesado por otra petición. Reintenta en unos segundos."

    def __init__(self, message: str = ""):
        super().__init__(message, "PAYMENT_BUSY")


class PaymentAlreadyCompletedError(PaymentFlowError):
    http_status = 409
    public_message = "Este pago ya se completó."

    def __init__(self):
        super().__init__("", "PAYMENT_ALREADY_COMPLETED")


class ProductNotAvailableError(PaymentFlowError):
    http_status = 409

    def __init__(self, product_name: str):
        super().__init__(f"El producto '{product_name}' ya no está disponible.", "PRODUCT_NOT_AVAILABLE")


class InvalidPaymentAmountError(PaymentFlowError):
    http_status = 400
    public_message = "El importe del pedido es inferior al mínimo admitido para el pago."

    def __init__(self):
        super().__init__("", "INVALID_PAYMENT_AMOUNT")


class StripeUnavailableError(PaymentFlowError):
    http_status = 503
    public_message = "El servicio de pagos no está disponible temporalmente. Reintenta en unos segundos."

    def __init__(self):
        super().__init__("", "STRIPE_UNAVAILABLE")


class StripeRequestRejectedError(PaymentFlowError):
    http_status = 502
    public_message = "No se pudo crear el pago. Contacta con soporte si el problema persiste."

    def __init__(self):
        super().__init__("", "STRIPE_REQUEST_REJECTED")


class PaymentUnexpectedError(PaymentFlowError):
    http_status = 500
    public_message = "Error inesperado al iniciar el pago."

    def __init__(self):
        super().__init__("", "PAYMENT_UNEXPECTED")


class AdminActionError(Exception):
    """Acción administrativa rechazada: el mensaje se muestra al superusuario."""
