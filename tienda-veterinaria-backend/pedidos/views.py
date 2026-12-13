
import logging

from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.http import HttpResponse
from rest_framework import generics, status, permissions
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, inline_serializer 
from rest_framework import serializers
from .serializers import OrderSerializer
from .services import PaymentService
from .fulfillment import process_payment_succeeded
from .exceptions import (
    CartEmptyError,
    CartNotFoundError,
    InsufficientStockError,
    PaymentFlowError,
    StripeWebhookError,
)
from . import selectors
from usuarios.models import CustomUser
from operaciones.exceptions import OperationsFrozenError
from productos import selectors as product_selectors

logger = logging.getLogger("pedidos.payments")


class CreatePaymentIntentView(APIView):

    permission_classes = [permissions.IsAuthenticated]

    serializer_class = inline_serializer(
        name='CreatePaymentIntentRequest',
        fields={'cart_id': serializers.IntegerField(required=False)},
    )

    @extend_schema(
        request=serializer_class,
        responses={
            200: inline_serializer(
                name='CreatePaymentIntentResponse',
                fields={'clientSecret': serializers.CharField()},
            )
        },
    )

    def post(self, request, *args, **kwargs):
        try:
            data = request.data if isinstance(request.data, dict) else {}
            client_secret = PaymentService.create_payment_intent(request.user.id, data.get("cart_id"))
            return Response({"clientSecret": client_secret})
        except OperationsFrozenError:
            return Response(
                {"error": "Pagos no disponibles temporalmente por mantenimiento."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except CartNotFoundError:
            return Response(
                {"error": "Carrito no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except CartEmptyError:
            return Response(
                {"error": "El carrito está vacío."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except InsufficientStockError as e:
            return Response(
                {"error": f"Stock insuficiente: {e.message}"},
                status=status.HTTP_409_CONFLICT,
            )
        except PaymentFlowError as e:
            return Response({"error": e.message, "code": e.code}, status=e.http_status)


@method_decorator(csrf_exempt, name="dispatch")
class StripeWebhookView(APIView):
  
    permission_classes = [permissions.AllowAny]
    throttle_classes = []  # Stripe reintenta: un 429 retrasaría o perdería eventos de cobro.
    
    @extend_schema(
        request=inline_serializer(
            name='StripeWebhookPayload',
            fields={
                'id': serializers.CharField(required=False),
                'type': serializers.CharField(required=True),
                'data': serializers.DictField(required=True),
            },
        ),
        responses={200: None, 400: None},
        description='Endpoint de webhook de Stripe para procesar eventos de pago.',
    )

    @extend_schema(
        request=inline_serializer(
            name='StripeWebhookPayload',
            fields={
                'id': serializers.CharField(required=False),
                'type': serializers.CharField(required=True),
                'data': serializers.DictField(required=True),
            },
        ),
        responses={200: None, 400: None},
        description='Endpoint de webhook de Stripe para procesar eventos de pago.',
    )

    def post(self, request, *args, **kwargs):
        try:
            event = PaymentService.verify_webhook_signature(
                request.body, request.META.get("HTTP_STRIPE_SIGNATURE")
            )
        except StripeWebhookError as exc:
            # Solo el motivo y el tipo de error: ni el cuerpo ni la cabecera de firma.
            logger.warning("Webhook rechazado: %s (%s: %s)", exc, type(exc.__cause__).__name__, exc.__cause__)
            return HttpResponse(status=400)

        if event["type"] != "payment_intent.succeeded":
            return HttpResponse(status=200)
        try:
            process_payment_succeeded(event["data"]["object"])
        except Exception:
            # Sin un estado final registrado se responde 500 para que Stripe reintente.
            logger.exception("Webhook %s: no se pudo registrar el resultado del pago", event.get("id"))
            return HttpResponse(status=500)
        return HttpResponse(status=200)


class OrderListAPIView(generics.ListAPIView):

    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAdminUser]
    pagination_class = None

    def get_queryset(self):
        status_filter = self.request.query_params.get("status")
        user_id = self._user_id_filter()

        if user_id is not None:
            return selectors.get_user_orders(user_id, status=status_filter)
        return selectors.get_all_orders(status=status_filter)

    def _user_id_filter(self):
        raw = self.request.query_params.get("user_id")
        if not raw:
            return None
        if not raw.isascii() or not raw.isdigit() or not 0 < int(raw) < 2**63:
            raise ValidationError({"user_id": "Debe ser un identificador numérico válido."})
        return int(raw)


class MyOrderListAPIView(generics.ListAPIView):
   
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        status_filter = self.request.query_params.get("status")

        if status_filter:
            return selectors.get_user_orders(self.request.user.id, status=status_filter)
        else:
            return selectors.get_user_orders(self.request.user.id)


class AdminDashboardStatsView(APIView):
   
    permission_classes = [permissions.IsAdminUser]
    serializer_class = inline_serializer(
        name='AdminDashboardStatsQuery',
        fields={'period': serializers.CharField(required=False)},
    )

    @extend_schema(
        responses={
            200: inline_serializer(
                name='AdminDashboardStatsResponse',
                fields={
                    'total_sales': serializers.FloatField(),
                    'total_orders': serializers.IntegerField(),
                    'total_users': serializers.IntegerField(),
                    'total_products': serializers.IntegerField(),
                    'period_sales': serializers.FloatField(),
                    'period_orders': serializers.IntegerField(),
                    'period_avg_value': serializers.FloatField(),
                    'active_customers': serializers.IntegerField(),
                    'trends': serializers.DictField(),
                    'top_products': serializers.ListField(),
                    'chart_data': serializers.DictField(),
                    'orders_by_status': serializers.ListField(),
                    'sales_by_category': serializers.ListField(),
                    'period_days': serializers.IntegerField(),
                },
            )
        }
    )

    def get(self, request):
        period = request.query_params.get("period", "30d")
 
        period_map = {
            "7d": 7,
            "30d": 30,
            "90d": 90,
            "1y": 365
        }
        days = period_map.get(period, 30)
        analytics = selectors.get_dashboard_analytics(days)
        trends = selectors.get_dashboard_trends(days)
        
        return Response(
            {
                "total_sales": selectors.get_total_sales(),
                "total_orders": selectors.get_total_orders_count(),
                "total_users": CustomUser.objects.count(),
                "total_products": product_selectors.get_filtered_products().count(),
                "period_sales": analytics["period_sales"],
                "period_orders": analytics["period_orders"],
                "period_avg_value": analytics["period_avg_value"],
                "active_customers": analytics["total_users_active"],
                "trends": trends,
                "top_products": list(
                    selectors.get_top_products_sold_period(days, 5).values(
                        "product__nombre", "total_quantity", "total_revenue"
                    )
                ),
                "chart_data": selectors.get_dynamic_chart_data(days),
                "orders_by_status": selectors.get_order_summary_by_status(days),
                "sales_by_category": selectors.get_sales_by_category_period(days),
                "period_days": days
            }
        
        )