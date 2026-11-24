"""
Configuración exclusiva para la suite de tests (pytest.ini -> backend.settings.test).

Garantiza que los tests nunca usen servicios reales, aunque el .env local
contenga credenciales reales (base.py ejecuta load_dotenv()):

- Base de datos: SQLite en memoria. pytest-django crea y destruye la base de
  datos de test; nunca se toca la base de datos de DATABASE_URL (p. ej. Neon).
- Correo: backend en memoria (django.core.mail.outbox); no se envía nada.
- Stripe y Cloudinary: credenciales ficticias que sobrescriben las del .env.
- Archivos: almacenamiento en memoria; no se sube nada a Cloudinary.
"""

import cloudinary

from .dev import *  # noqa: F401,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

SECRET_KEY = "test-only-insecure-secret-key-not-used-anywhere-else"
# base.py calcula SIMPLE_JWT["SIGNING_KEY"] con el SECRET_KEY del entorno al importarse:
# se recalcula aquí para que los JWT de los tests se firmen con la clave de test.
SIMPLE_JWT = {**SIMPLE_JWT, "SIGNING_KEY": SECRET_KEY}  # noqa: F405

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
EMAIL_HOST_USER = "tests@example.invalid"
EMAIL_HOST_PASSWORD = "not-a-real-password"
DEFAULT_FROM_EMAIL = "VetShop Tests <tests@example.invalid>"
FRONTEND_URL = "http://testserver-frontend"

STRIPE_PUBLIC_KEY = "pk_test_fake_for_tests"
STRIPE_SECRET_KEY = "sk_test_fake_for_tests"
STRIPE_WEBHOOK_SECRET = "whsec_fake_for_tests"

CLOUDINARY_STORAGE = {
    "CLOUD_NAME": "fake-cloud-for-tests",
    "API_KEY": "000000000000000",
    "API_SECRET": "fake-secret-for-tests",
}
cloudinary.config(
    cloud_name=CLOUDINARY_STORAGE["CLOUD_NAME"],
    api_key=CLOUDINARY_STORAGE["API_KEY"],
    api_secret=CLOUDINARY_STORAGE["API_SECRET"],
)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Los tests de SQLite se ejecutan dentro de una transacción (pytest-django): se permite
# usar el cerrojo de congelación dentro de ella. En PostgreSQL (pg_concurrency) no.
VETSHOP_ALLOW_GATE_IN_ATOMIC = True

# Hasher rápido solo para tests (recomendación de la documentación de Django).
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
