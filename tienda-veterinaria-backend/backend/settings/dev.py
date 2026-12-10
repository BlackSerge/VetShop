from .base import *
import dj_database_url
import cloudinary
import os

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "*"]

DATABASES = {
    'default': dj_database_url.config(
        default=os.getenv("DATABASE_URL"),
        conn_max_age=600,
        conn_health_checks=True,
    )
}

# Solo la subida de imágenes desde el panel de administración usa Cloudinary (CloudinaryField); sin estas variables
# el resto de la aplicación funciona y el catálogo de ejemplo usa imágenes locales.
cloudinary.config(
    cloud_name=os.getenv('CLOUDINARY_CLOUD_NAME'),
    api_key=os.getenv('CLOUDINARY_API_KEY'),
    api_secret=os.getenv('CLOUDINARY_API_SECRET'),
    secure=True,
)

# Django >= 5.1 ignora DEFAULT_FILE_STORAGE: se usa STORAGES. Ningún modelo usa el almacenamiento por defecto: las
# imágenes de productos van a Cloudinary a través de CloudinaryField.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


# En desarrollo los correos (restablecimiento de contraseña, confirmación de pedido) se escriben en la consola del
# servidor (con los enlaces completos) en lugar de enviarse por SMTP.
EMAIL_BACKEND = 'backend.dev_email.ReadableConsoleEmailBackend'

CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:5176",
    "http://127.0.0.1:5176",
    "http://localhost:3000",
]
CORS_ALLOW_CREDENTIALS = True

CORS_ALLOW_METHODS = [
    "DELETE",
    "GET",
    "OPTIONS",
    "PATCH",
    "POST",
    "PUT",
]