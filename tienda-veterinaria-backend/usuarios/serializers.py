from datetime import datetime
from decimal import Decimal
from typing import Optional
from django.contrib.auth.validators import UnicodeUsernameValidator
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from .models import CustomUser , UserActivityLog
from django.contrib.auth.password_validation import validate_password 
from .validators import validate_no_numeric_only
from django.db.models import Sum


class CustomUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomUser
        fields = ('id', 'username', 'email', 'first_name', 'last_name', 'date_joined','is_staff', 
            'is_superuser', 'is_vip')
        read_only_fields = ('username', 'date_joined', 'email' ,'is_staff', 'is_superuser', 'is_vip')
class UserRegistrationSerializer(serializers.ModelSerializer):
    # Declarado a mano: DRF no añade los validadores del modelo, así que se incluyen aquí (caracteres y longitud).
    username = serializers.CharField(max_length=150, validators=[validate_no_numeric_only, UnicodeUsernameValidator()])
    first_name = serializers.CharField(validators=[validate_no_numeric_only], required=False)
    last_name = serializers.CharField(validators=[validate_no_numeric_only], required=False)
    password = serializers.CharField(write_only=True, required=True, validators=[validate_password], style={'input_type': 'password'})
    password2 = serializers.CharField(write_only=True, required=True, style={'input_type': 'password'})

    class Meta:
        model = CustomUser
        fields = ('username', 'email', 'password', 'password2', 'first_name', 'last_name') 
        extra_kwargs = {'password': {'write_only': True}}

    def validate(self, data):
        if data['password'] != data['password2']:
            raise serializers.ValidationError({"password": "Las contraseñas no coinciden."})
        return data

    def create(self, validated_data):
        validated_data.pop('password2')
        user = CustomUser.objects.create_user(**validated_data)
        return user
    
class UserProfileUpdateSerializer(serializers.ModelSerializer):
    # DRF ignora read_only_fields en los campos declarados: hay que marcarlo aquí.
    username = serializers.CharField(read_only=True)
    first_name = serializers.CharField(validators=[validate_no_numeric_only], required=False)
    last_name = serializers.CharField(validators=[validate_no_numeric_only], required=False)
    # Con una sesión robada, cambiar el email y restablecer la contraseña daría la cuenta de forma permanente.
    current_password = serializers.CharField(write_only=True, required=False, style={'input_type': 'password'})

    class Meta:
        model = CustomUser
        fields = ('id', 'username', 'email', 'first_name', 'last_name', 'is_staff', 'is_vip', 'current_password')
        read_only_fields = ('id', 'username', 'is_staff', 'is_vip')

    def validate(self, attrs):
        current_password = attrs.pop('current_password', None)
        new_email = attrs.get('email')
        if new_email is not None and new_email.lower() != (self.instance.email or '').lower():
            if not current_password or not self.instance.check_password(current_password):
                raise serializers.ValidationError(
                    {'current_password': 'Para cambiar el email hay que indicar la contraseña actual.'}
                )
        return attrs

        
class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(required=True, style={'input_type': 'password'})
    new_password = serializers.CharField(required=True, validators=[validate_password], style={'input_type': 'password'})
    new_password_confirm = serializers.CharField(required=True, style={'input_type': 'password'})

    def validate_old_password(self, value):
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError("La contraseña anterior es incorrecta.")
        return value

    def validate(self, data):
        if data['new_password'] != data['new_password_confirm']:
            raise serializers.ValidationError({"new_password_confirm": "Las nuevas contraseñas no coinciden."})
        return data
    

class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uidb64 = serializers.CharField(required=True)
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, validators=[validate_password], style={'input_type': 'password'})
    new_password_confirm = serializers.CharField(required=True, style={'input_type': 'password'})


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class MessageResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    

class AdminUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomUser
        fields = ('id', 'username', 'email', 'first_name', 'last_name', 'is_staff', 'is_superuser', 'is_active', 'date_joined', 'is_vip')
        read_only_fields = ('date_joined', 'is_superuser')

    def create(self, validated_data):
        # Sin contraseña no se puede iniciar sesión: la persona la establece con el restablecimiento.
        user = CustomUser(**validated_data)
        user.set_unusable_password()
        user.save()
        return user

    def validate_is_staff(self, value):
        request = self.context.get('request')
        current = self.instance.is_staff if self.instance is not None else False
        if value != current and not (request and request.user.is_superuser):
            raise PermissionDenied("Solo un superusuario puede conceder o retirar el acceso de staff.")
        return value

class UserActivityLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserActivityLog
        fields = ('id', 'action', 'details', 'ip_address', 'timestamp')

class AdminUserDetailSerializer(serializers.ModelSerializer):
    activity_logs = UserActivityLogSerializer(many=True, read_only=True)
    total_orders = serializers.SerializerMethodField()
    total_spent = serializers.SerializerMethodField()
    last_order_date = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = (
            'id', 'username', 'email', 'first_name', 'last_name', 
            'is_staff', 'is_superuser', 'is_active', 'is_vip', 'date_joined', 'last_login',
            'activity_logs', 
            'total_orders', 'total_spent', 'last_order_date' # <--- NUEVOS
        )
        read_only_fields = ('date_joined', 'last_login', 'activity_logs', 'is_superuser')

    def get_total_orders(self, obj) -> int:
        return obj.orders.count()

    def get_total_spent(self, obj) -> Decimal:
        total = obj.orders.filter(status='PAID').aggregate(Sum('total'))['total__sum']
        return total or 0.00 

    def get_last_order_date(self, obj) -> Optional[datetime]:
        last_order = obj.orders.order_by('-created_at').first()
        return last_order.created_at if last_order else None