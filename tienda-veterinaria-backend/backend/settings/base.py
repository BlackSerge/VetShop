import os
from pathlib import Path
from dotenv import load_dotenv
from datetime import timedelta

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-dummy-key')

INSTALLED_APPS = [
    "corsheaders",
    "rest_framework",
    'rest_framework_simplejwt',
    # Sin esta app, BLACKLIST_AFTER_ROTATION no tiene efecto y un refresh rotado o cerrado sigue sirviendo.
    'rest_framework_simplejwt.token_blacklist',
    "drf_spectacular",
    "cloudinary",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "usuarios",
    "carrito",
    "pedidos",
    'productos.apps.ProductosConfig',
    'operaciones.apps.OperacionesConfig',
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    'django.middleware.locale.LocaleMiddleware',
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

AUTH_USER_MODEL = 'usuarios.CustomUser'

# Validación de contraseñas: se aplica en registro, cambio y restablecimiento de
# contraseña (serializers y UserService.validate_password_strength) y en
# createsuperuser/changepassword. No afecta al login de contraseñas existentes.
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 8},
    },
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
    # Al menos un número y una letra mayúscula (validador propio del proyecto).
    {'NAME': 'usuarios.validators.ComplexPasswordValidator'},
]
LOGIN_URL = '/cuentas/iniciar-sesion/'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    # Privado por defecto: cada endpoint público declara su permiso (ver tests/test_api_permissions.py).
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 12,
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
        'rest_framework.throttling.ScopedRateThrottle',
    ],
    # Protección básica contra abuso (no contra ataques distribuidos). Los throttles de DRF no son atómicos:
    # bajo concurrencia pueden pasar algunas peticiones de más.
    'DEFAULT_THROTTLE_RATES': {
        'anon': '300/hour',
        'user': '1000/hour',
        'login': '5/min',
        'register': '10/hour',
        'password_reset': '5/hour',
        'password_reset_confirm': '10/hour',
        'refresh': '30/min',
        'password_change': '10/hour',
        'maintenance': '12/hour',
    },
    # Proxies de confianza delante de Django: 0 usa la IP de la conexión. Detrás de Render hay que verificar la
    # cabecera X-Forwarded-For y fijar TRUSTED_PROXY_COUNT; si no, todos los clientes comparten la IP del proxy.
    'NUM_PROXIES': int(os.getenv('TRUSTED_PROXY_COUNT', '0')),
}

# Caché compartida entre workers y reinicios (contadores de los límites de peticiones); la tabla la crea la
# migración operaciones/0002. Al llenarse elimina 1/CULL_FREQUENCY de las entradas más antiguas.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'vetshop_cache',
        'OPTIONS': {'MAX_ENTRIES': 50000, 'CULL_FREQUENCY': 10},
    }
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id', 
    'TOKEN_TYPE_CLAIM': 'token_type', 
}

# Registro mínimo para las aplicaciones propias (login, pagos, restablecimiento de contraseña): a la consola, que es
# donde Render recoge los logs. El resto de loggers conserva el comportamiento por defecto de Django.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'},
    },
    'loggers': {
        'usuarios': {'handlers': ['console'], 'level': 'INFO'},
        'pedidos.payments': {'handlers': ['console'], 'level': 'INFO'},
    },
}

CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [
    'accept', 'accept-encoding', 'authorization', 'content-type',
    'dnt', 'origin', 'user-agent', 'x-csrftoken', 'x-requested-with', 'x-cart-session',
    'x-cart-id', 
]
CORS_EXPOSE_HEADERS = ['X-Cart-Session', 'X-Cart-Id']

ROOT_URLCONF = "backend.urls"
WSGI_APPLICATION = "backend.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        'DIRS': [BASE_DIR / 'templates'],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                'django.template.context_processors.debug',
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

LANGUAGE_CODE = "es"
TIME_ZONE = "America/Havana"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')


MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Correo (SMTP). Valores por defecto pensados para Gmail. ---
# EMAIL_HOST_USER / EMAIL_HOST_PASSWORD no tienen valor por defecto: en
# produccion prod.py exige ambos (usar una "contrasena de aplicacion" de Google).
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True').strip().lower() in ('1', 'true', 'yes', 'on')
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
# Remitente: "VetShop <correo@dominio>". Si no se define, se usa EMAIL_HOST_USER
# (Gmail reescribe el remitente a la cuenta autenticada de todos modos).
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL') or (
    f'VetShop <{EMAIL_HOST_USER}>' if EMAIL_HOST_USER else 'VetShop <webmaster@localhost>'
)

STRIPE_PUBLIC_KEY = os.getenv('STRIPE_PUBLIC_KEY', 'pk_test_dummy')
STRIPE_SECRET_KEY = os.getenv('STRIPE_SECRET_KEY', 'sk_test_dummy')
STRIPE_WEBHOOK_SECRET = os.getenv('STRIPE_WEBHOOK_SECRET', 'whsec_dummy')

FRONTEND_URL = os.getenv('FRONTEND_URL', 'http://localhost:5173')
# Token del disparador externo del mantenimiento periódico (api/ops/maintenance/); vacío = desactivado.
MAINTENANCE_TOKEN = os.getenv('MAINTENANCE_TOKEN', '')
# Ruta del admin de Django. En producción es obligatoria y distinta de admin/ (evita los ataques automáticos).
ADMIN_URL = os.getenv('ADMIN_URL', 'admin/')


SPECTACULAR_SETTINGS = {
    'TITLE': 'Tienda Veterinaria API',
    'DESCRIPTION': (
        'API para e-commerce veterinario integral con catálogo de productos, '
        'carrito, checkout y procesamiento de pagos con Stripe (incluyendo webhooks).'
    ),
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
}
