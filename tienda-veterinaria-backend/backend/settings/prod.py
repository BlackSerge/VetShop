from .base import *
import dj_database_url
import cloudinary
import os

DEBUG = False

RENDER_EXTERNAL_HOSTNAME = os.getenv('RENDER_EXTERNAL_HOSTNAME')
ALLOWED_HOSTS = [RENDER_EXTERNAL_HOSTNAME] if RENDER_EXTERNAL_HOSTNAME else []

DATABASES = {
    'default': dj_database_url.config(conn_max_age=600, ssl_require=True)
}

CORS_ALLOWED_ORIGINS = [
    "https://vetshop-fullstack.vercel.app",
]
CSRF_TRUSTED_ORIGINS = [
    "https://vetshop-fullstack.vercel.app",
]

CLOUDINARY_STORAGE = {
    'CLOUD_NAME': os.getenv('CLOUDINARY_CLOUD_NAME'),
    'API_KEY': os.getenv('CLOUDINARY_API_KEY'),
    'API_SECRET': os.getenv('CLOUDINARY_API_SECRET'),
}

cloudinary.config(
    cloud_name=os.getenv('CLOUDINARY_CLOUD_NAME'),
    api_key=os.getenv('CLOUDINARY_API_KEY'),
    api_secret=os.getenv('CLOUDINARY_API_SECRET'),
    secure=True
)

# Django >= 5.1 ignora DEFAULT_FILE_STORAGE y STATICFILES_STORAGE: se usa STORAGES.
STORAGES = {
    'default': {'BACKEND': 'cloudinary_storage.storage.MediaCloudinaryStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}


# Tras SecurityMiddleware (redirección a HTTPS y cabeceras también para los estáticos) y tras CORS.
MIDDLEWARE.insert(2, "whitenoise.middleware.WhiteNoiseMiddleware")
# Compatibilidad: el comando collectstatic de django-cloudinary-storage lee
# settings.STATICFILES_STORAGE (Django ya no lo define). Debe coincidir con STORAGES['staticfiles'].
STATICFILES_STORAGE = STORAGES['staticfiles']['BACKEND']


SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# HSTS progresivo: empezar con 1 h y subir `HSTS_SECONDS` (p. ej. 31536000) cuando todo funcione bien por HTTPS.
# Sin includeSubDomains ni preload: el dominio es un subdominio compartido de onrender.com.
SECURE_HSTS_SECONDS = int(os.getenv('HSTS_SECONDS', '3600'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False


# --- Correo: en produccion las credenciales SMTP son obligatorias ---
# Sin esto Django arrancaria igual y el correo (p. ej. recuperacion de
# contrasena) fallaria en silencio o con errores de autenticacion en runtime.
# Se usa RuntimeError y no ImproperlyConfigured a proposito: manage.py
# (ManagementUtility) intercepta ImproperlyConfigured al cargar los settings y
# el arranque fallaba despues con un error confuso en collectstatic.
if not EMAIL_HOST_USER or not EMAIL_HOST_PASSWORD:
    raise RuntimeError(
        "Faltan EMAIL_HOST_USER y/o EMAIL_HOST_PASSWORD. Defínelas en las "
        "variables de entorno de Render (usa una contraseña de aplicación de Google)."
    )


# --- Secretos: en produccion los valores de ejemplo de base.py no son validos ---
# Sin esto, si falta SECRET_KEY (o se llama de otra forma, p. ej. DJANGO_SECRET_KEY) Django arrancaria con una clave
# publicada en el repositorio y cualquiera podria forjar tokens JWT y de restablecimiento de contrasena; con claves de
# Stripe de ejemplo los cobros y el webhook fallarian en silencio.
def _require(name, value, *, valid, hint):
    if not valid(value or ""):
        raise RuntimeError(f"{name} no es valido en produccion ({hint}). Defínela en las variables de entorno de Render.")


_require(
    "SECRET_KEY", SECRET_KEY,
    valid=lambda v: len(v) >= 50 and not v.startswith("django-insecure"),
    hint="faltante, de ejemplo o de menos de 50 caracteres",
)
_require(
    "STRIPE_SECRET_KEY", STRIPE_SECRET_KEY,
    valid=lambda v: v.startswith("sk_") and v != "sk_test_dummy",
    hint="debe empezar por sk_ y no ser la de ejemplo",
)
_require(
    "STRIPE_WEBHOOK_SECRET", STRIPE_WEBHOOK_SECRET,
    valid=lambda v: v.startswith("whsec_") and v != "whsec_dummy",
    hint="debe empezar por whsec_ y no ser la de ejemplo",
)
_require(
    "FRONTEND_URL", FRONTEND_URL,
    valid=lambda v: v.startswith("https://"),
    hint="debe empezar por https://; los enlaces de restablecimiento de contraseña la usan",
)
_require(
    "ADMIN_URL", ADMIN_URL,
    valid=lambda v: v.endswith("/") and not v.startswith("/") and v.strip("/") not in ("", "admin"),
    hint="ruta propia terminada en /, distinta de admin/",
)
