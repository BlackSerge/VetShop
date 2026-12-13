
import logging
from typing import Optional
from rest_framework import generics, status, filters
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated, IsAdminUser
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from django.contrib.auth import get_user_model
from django.conf import settings
from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema

from .models import CustomUser
from .serializers import (
    CustomUserSerializer,
    UserRegistrationSerializer,
    UserProfileUpdateSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    LogoutSerializer,
    MessageResponseSerializer,
    PasswordChangeSerializer,
    AdminUserSerializer,
    AdminUserDetailSerializer,
)
from .permissions import CanManageAccount
from .throttles import CurrentPasswordThrottle
from .services import UserService
from .exceptions import (
    UserAlreadyExistsError,
    UserNotFoundError,
    InvalidPasswordError,
    PasswordMismatchError,
    InvalidCredentialsError,
    PasswordResetTokenExpiredError,
    PasswordResetTokenInvalidError,
    UserInactiveError,
)
from . import selectors
from carrito import services as cart_services
from carrito.exceptions import CartNotFoundError
from carrito.models import Cart, CartItem
from carrito.serializers import CartSerializer
from carrito.views import CART_SESSION_KEY_HEADER

import uuid

logger = logging.getLogger("usuarios")


def _merge_anonymous_cart(request, user: CustomUser) -> Optional[dict]:
    anon_session_key_str = request.headers.get(CART_SESSION_KEY_HEADER)
    if not anon_session_key_str:
        return None

    try:
        anon_session_uuid = uuid.UUID(anon_session_key_str)
    except ValueError:
        return None

    try:
        # Toda la fusión es atómica: si algo falla no queda ninguna escritura parcial.
        with transaction.atomic():
            anonymous_cart = Cart.objects.get(session_key=anon_session_uuid, user__isnull=True)
            user_cart, _ = Cart.objects.get_or_create(user=user)

            # Ambos carritos, por id ascendente, antes de tocar ninguna línea. Si otra petición ya
            # fusionó y borró el anónimo mientras se esperaba, el bloqueo no lo encuentra.
            locked = cart_services.lock_carts([anonymous_cart.pk, user_cart.pk])
            if locked[anonymous_cart.pk].user_id is not None:
                return None

            for anon_item in anonymous_cart.items.all():
                existing_item = user_cart.items.filter(product=anon_item.product).first()

                if existing_item:
                    new_quantity = existing_item.quantity + anon_item.quantity
                    if new_quantity <= anon_item.product.stock:
                        existing_item.quantity = new_quantity
                        existing_item.price = anon_item.product.get_precio_actual
                        existing_item.save()
                    else:
                        existing_item.quantity = anon_item.product.stock
                        existing_item.price = anon_item.product.get_precio_actual
                        existing_item.save()
                else:
                    if anon_item.quantity <= anon_item.product.stock:
                        CartItem.objects.create(
                            cart=user_cart,
                            product=anon_item.product,
                            quantity=anon_item.quantity,
                            price=anon_item.product.get_precio_actual,
                        )

            anonymous_cart.delete()
    except (Cart.DoesNotExist, CartNotFoundError):
        return None

    return CartSerializer(user_cart, context={"request": request}).data


def _get_client_ip(request) -> str:
 
    return UserService.get_user_ip(request)

class UserRegistrationView(generics.CreateAPIView):
    queryset = CustomUser.objects.all()
    permission_classes = (AllowAny,)
    throttle_scope = "register"
    serializer_class = UserRegistrationSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            user = UserService.register_user(
                ip_address=_get_client_ip(request),
                username=serializer.validated_data["username"],
                email=serializer.validated_data["email"],
                password=serializer.validated_data["password"],
                password_confirm=serializer.validated_data["password2"],
                first_name=serializer.validated_data.get("first_name", ""),
                last_name=serializer.validated_data.get("last_name", ""),
            )

            tokens = UserService.generate_tokens(user)

            merged_cart_data = _merge_anonymous_cart(request, user)

            response_data = {
                "message": "Registro exitoso",
                "user": CustomUserSerializer(user).data,
                "refresh": tokens["refresh"],
                "access": tokens["access"],
            }
            if merged_cart_data:
                response_data["cart"] = merged_cart_data

            return Response(response_data, status=status.HTTP_201_CREATED)

        except UserAlreadyExistsError as e:
            return Response(
                {"detail": e.message},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except (PasswordMismatchError, InvalidPasswordError) as e:
            return Response(
                {"detail": e.message},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception:
            logger.exception("Error al registrar usuario")
            return Response(
                {"detail": "Error al registrar usuario"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class CustomTokenObtainPairView(TokenObtainPairView):
    throttle_scope = "login"

    def post(self, request, *args, **kwargs):
        # Una sola autenticación: la del serializer de SimpleJWT, que ya conoce al usuario.
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise InvalidToken(exc.args[0])

        user = serializer.user
        ip_address = _get_client_ip(request)
        UserService.log_activity(user, "LOGIN", f"Login exitoso desde IP: {ip_address}", ip_address=ip_address)

        data = dict(serializer.validated_data)
        data["user"] = CustomUserSerializer(user).data
        try:
            merged_cart_data = _merge_anonymous_cart(request, user)
        except Exception:
            # Un fallo al fusionar el carrito no debe impedir el acceso, pero no se puede perder en silencio.
            logger.exception("Login de %s: no se pudo fusionar el carrito anónimo", user.pk)
            merged_cart_data = None
        if merged_cart_data:
            data["cart"] = merged_cart_data
        return Response(data, status=status.HTTP_200_OK)


class UserProfileView(generics.RetrieveUpdateDestroyAPIView):

    serializer_class = CustomUserSerializer
    permission_classes = (IsAuthenticated,)

    def get_throttles(self):
        return [*super().get_throttles(), CurrentPasswordThrottle()]

    def get_object(self) -> CustomUser:
        return self.request.user

    def put(self, request, *args, **kwargs):
        serializer = UserProfileUpdateSerializer(
            self.get_object(),
            data=request.data,
            partial=False,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        UserService.log_activity(
            request.user,
            "PROFILE_UPDATE",
            "Perfil actualizado",
            ip_address=_get_client_ip(request),
        )

        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, *args, **kwargs):
        serializer = UserProfileUpdateSerializer(
            self.get_object(),
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        UserService.log_activity(
            request.user,
            "PROFILE_UPDATE",
            "Perfil actualizado parcialmente",
            ip_address=_get_client_ip(request),
        )

        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, *args, **kwargs):
        user = self.get_object()
        if not user.check_password(request.data.get("current_password") or ""):
            return Response(
                {"current_password": "Para eliminar la cuenta hay que indicar la contraseña actual."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        UserService.log_activity(
            user,
            "ACCOUNT_DELETED",
            "Cuenta eliminada por el usuario",
            ip_address=_get_client_ip(request),
        )
        user.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ChangePasswordView(APIView):

    permission_classes = (IsAuthenticated,)
    throttle_scope = "password_change"
    serializer_class = PasswordChangeSerializer

    @extend_schema(
        request=PasswordChangeSerializer,
        responses={200: MessageResponseSerializer},
    )

    def post(self, request):
        serializer = PasswordChangeSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        try:
            UserService.change_password(
                user=request.user,
                old_password=serializer.validated_data["old_password"],
                new_password=serializer.validated_data["new_password"],
                new_password_confirm=serializer.validated_data["new_password_confirm"],
            )

            UserService.log_activity(
                request.user,
                "PASSWORD_CHANGE",
                "Contraseña actualizada",
                ip_address=_get_client_ip(request),
            )

            return Response(
                {"message": "Contraseña actualizada con éxito"},
                status=status.HTTP_200_OK,
            )

        except (InvalidPasswordError, PasswordMismatchError) as e:
            return Response(
                {"detail": e.message},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception:
            logger.exception("Error al cambiar contraseña")
            return Response(
                {"detail": "Error al cambiar contraseña"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class RequestPasswordResetAPIView(APIView):

    permission_classes = (AllowAny,)
    throttle_scope = "password_reset"
    serializer_class = PasswordResetRequestSerializer

    @extend_schema(
        request=PasswordResetRequestSerializer,
        responses={200: MessageResponseSerializer},
    )

    def post(self, request, *args, **kwargs):
        email = request.data.get("email")
        if not email:
            return Response(
                {"email": "Este campo es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            UserService.request_password_reset(email)
            return Response(
                {
                    "message": "Si el email existe en nuestro sistema, "
                    "recibirás un enlace de restablecimiento"
                },
                status=status.HTTP_200_OK,
            )
        except UserNotFoundError:
            return Response(
                {
                    "message": "Si el email existe en nuestro sistema, "
                    "recibirás un enlace de restablecimiento"
                },
                status=status.HTTP_200_OK,
            )
        except Exception:
            # Responder 500 solo cuando falla el envío revelaría qué cuentas existen: se registra y se responde igual.
            logger.exception("Restablecimiento de contraseña: no se pudo procesar la solicitud")
            return Response(
                {
                    "message": "Si el email existe en nuestro sistema, "
                    "recibirás un enlace de restablecimiento"
                },
                status=status.HTTP_200_OK,
            )


class ConfirmPasswordResetAPIView(APIView):

    permission_classes = (AllowAny,)
    throttle_scope = "password_reset_confirm"
    serializer_class = PasswordResetConfirmSerializer

    @extend_schema(
        request=PasswordResetConfirmSerializer,
        responses={200: MessageResponseSerializer},
    )

    def post(self, request, *args, **kwargs):
        uidb64 = request.data.get("uidb64")
        token = request.data.get("token")
        new_password = request.data.get("new_password")
        new_password_confirm = request.data.get("new_password_confirm")

        if not all([uidb64, token, new_password, new_password_confirm]):
            return Response(
                {"detail": "Faltan parámetros requeridos"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = UserService.confirm_password_reset(
                uidb64=uidb64,
                token=token,
                new_password=new_password,
                new_password_confirm=new_password_confirm,
            )

            UserService.log_activity(
                user,
                "PASSWORD_RESET_CONFIRMED",
                "Contraseña restablecida",
                ip_address=_get_client_ip(request),
            )

            return Response(
                {"message": "Contraseña restablecida con éxito"},
                status=status.HTTP_200_OK,
            )

        except PasswordResetTokenInvalidError:
            return Response(
                {"detail": "Token de restablecimiento inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PasswordResetTokenExpiredError:
            return Response(
                {"detail": "Token de restablecimiento expirado"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except (PasswordMismatchError, InvalidPasswordError) as e:
            return Response(
                {"detail": e.message},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception:
            logger.exception("Error al restablecimiento de contraseña")
            return Response(
                {"detail": "Error al restablecimiento de contraseña"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class UserAdminListAPIView(generics.ListCreateAPIView):
  
    permission_classes = [IsAdminUser]
    serializer_class = AdminUserSerializer
    pagination_class = None
    filter_backends = [filters.SearchFilter]
    search_fields = ["username", "email", "first_name", "last_name"]

    def get_queryset(self):
        return selectors.get_all_users()


class UserAdminRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
  
    permission_classes = [IsAdminUser, CanManageAccount]
    lookup_field = "pk"

    def get_queryset(self):
        return CustomUser.objects.all()

    def get_serializer_class(self):
        if self.request.method == "GET":
            return AdminUserDetailSerializer
        return AdminUserSerializer

    def perform_update(self, serializer):
        # Desde el panel nadie se bloquea a sí mismo: quitarse el acceso o el staff dejaría la cuenta fuera del panel.
        if serializer.instance.pk == self.request.user.pk and (
            serializer.validated_data.get("is_active") is False or serializer.validated_data.get("is_staff") is False
        ):
            raise ValidationError({"detail": "No puedes desactivar tu propia cuenta ni retirarte el acceso de staff."})
        # Solo los nombres de los campos: el registro no debe copiar datos personales ni contraseñas.
        fields = ", ".join(sorted(serializer.validated_data)) or "ninguno"
        super().perform_update(serializer)
        UserService.log_activity(
            serializer.instance,
            "ADMIN_UPDATE",
            f"Cuenta editada por el administrador {self.request.user.pk} (campos: {fields})",
            ip_address=_get_client_ip(self.request),
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.pk == request.user.pk:
            return Response(
                {"detail": "No puedes eliminar tu propia cuenta desde el panel."}, status=status.HTTP_400_BAD_REQUEST
            )
        UserService.log_activity(
            instance,
            "ACCOUNT_DELETED",
            "Cuenta eliminada por administrador",
            ip_address=_get_client_ip(request),
        )
        return super().destroy(request, *args, **kwargs)


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_scope = "refresh"


class LogoutView(APIView):

    permission_classes = (IsAuthenticated,)
    serializer_class = LogoutSerializer

    @extend_schema(
        request=LogoutSerializer,
        responses={200: MessageResponseSerializer},
    )

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
        except TokenError:
            return Response({"detail": "Refresh token inválido."}, status=status.HTTP_400_BAD_REQUEST)
        # Solo el propio usuario puede cerrar su sesión: el refresh debe ser suyo.
        if str(token.get(settings.SIMPLE_JWT["USER_ID_CLAIM"])) != str(request.user.pk):
            return Response({"detail": "Refresh token inválido."}, status=status.HTTP_400_BAD_REQUEST)
        token.blacklist()
        UserService.log_activity(
            request.user,
            "LOGOUT",
            "Cierre de sesión",
            ip_address=_get_client_ip(request),
        )
        return Response(
            {"message": "Logout registrado"},
            status=status.HTTP_200_OK,
        
        )