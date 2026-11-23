"""
Validación de contraseñas (AUTH_PASSWORD_VALIDATORS) en la configuración,
en UserService y en los flujos HTTP de registro, cambio y restablecimiento.

Sin mocks: usa la base de datos de test y el backend de correo en memoria.
"""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import (
    get_default_password_validators,
    validate_password,
)
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.exceptions import ValidationError
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APIClient

from usuarios.exceptions import InvalidPasswordError
from usuarios.services import UserService

User = get_user_model()

STRONG_PASSWORD = "MyStr0ng!Pass"
OTHER_STRONG_PASSWORD = "Vet$hop2026Ok"


def _error_codes(password, user=None):
    with pytest.raises(ValidationError) as exc:
        validate_password(password, user=user)
    return {error.code for error in exc.value.error_list}, " ".join(exc.value.messages)


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------


def test_password_validators_are_configured():
    names = {type(v).__name__ for v in get_default_password_validators()}
    assert names == {
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
        "ComplexPasswordValidator",
    }


@pytest.mark.parametrize(
    "password, expected_code",
    [
        ("Ab1defg", "password_too_short"),
        ("Password123", "password_too_common"),
        ("12345678901", "password_entirely_numeric"),
    ],
)
def test_weak_password_rejected_by_django_validators(password, expected_code):
    codes, _ = _error_codes(password)
    assert expected_code in codes


@pytest.mark.parametrize(
    "password, expected_message",
    [
        ("mystr0ng!pass", "mayúscula"),
        ("MyStrong!Pass", "número"),
    ],
)
def test_weak_password_rejected_by_complex_validator(password, expected_message):
    _, messages = _error_codes(password)
    assert expected_message in messages


def test_password_similar_to_user_attributes_rejected():
    user = User(username="carlosmendez", email="carlos@example.com")
    codes, _ = _error_codes("Carlosmendez9", user=user)
    assert "password_too_similar" in codes


@pytest.mark.parametrize("password", [STRONG_PASSWORD, OTHER_STRONG_PASSWORD])
def test_strong_password_accepted(password):
    validate_password(password, user=User(username="someone", email="someone@example.com"))


# ---------------------------------------------------------------------------
# UserService
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("password", ["Ab1defg", "Password123", "12345678901", "mystr0ng!pass"])
def test_register_user_rejects_weak_password_and_creates_nothing(password):
    with pytest.raises(InvalidPasswordError):
        UserService.register_user(
            username="weakuser",
            email="weak@example.com",
            password=password,
            password_confirm=password,
        )
    assert not User.objects.filter(username="weakuser").exists()


@pytest.mark.django_db
def test_register_user_rejects_password_similar_to_username():
    with pytest.raises(InvalidPasswordError):
        UserService.register_user(
            username="carlosmendez",
            email="carlos@example.com",
            password="Carlosmendez9",
            password_confirm="Carlosmendez9",
        )
    assert not User.objects.filter(username="carlosmendez").exists()


@pytest.mark.django_db
def test_change_password_rejects_weak_password_and_keeps_old_one():
    user = User.objects.create_user(username="changer", email="c@example.com", password=STRONG_PASSWORD)
    with pytest.raises(InvalidPasswordError):
        UserService.change_password(
            user=user,
            old_password=STRONG_PASSWORD,
            new_password="12345678",
            new_password_confirm="12345678",
        )
    user.refresh_from_db()
    assert user.check_password(STRONG_PASSWORD)


@pytest.mark.django_db
def test_confirm_password_reset_rejects_weak_password_and_keeps_old_one():
    user = User.objects.create_user(username="resetter", email="r@example.com", password=STRONG_PASSWORD)
    with pytest.raises(InvalidPasswordError):
        UserService.confirm_password_reset(
            uidb64=urlsafe_base64_encode(force_bytes(user.pk)),
            token=default_token_generator.make_token(user),
            new_password="password",
            new_password_confirm="password",
        )
    user.refresh_from_db()
    assert user.check_password(STRONG_PASSWORD)


# ---------------------------------------------------------------------------
# Flujos HTTP
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_registration_api_rejects_weak_password():
    response = APIClient().post(
        "/api/cuentas/registro/",
        {"username": "apiweak", "email": "apiweak@example.com", "password": "12345678", "password2": "12345678"},
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    # El frontend (utils/errorHandler.ts) muestra el primer error del campo.
    assert "password" in response.data
    assert not User.objects.filter(username="apiweak").exists()


@pytest.mark.django_db
def test_registration_api_accepts_strong_password():
    response = APIClient().post(
        "/api/cuentas/registro/",
        {"username": "apistrong", "email": "apistrong@example.com", "password": STRONG_PASSWORD, "password2": STRONG_PASSWORD},
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert User.objects.get(username="apistrong").check_password(STRONG_PASSWORD)


@pytest.mark.django_db
def test_change_password_api_rejects_weak_and_accepts_strong():
    user = User.objects.create_user(username="apichanger", email="ac@example.com", password=STRONG_PASSWORD)
    client = APIClient()
    client.force_authenticate(user=user)

    weak = client.post(
        "/api/cuentas/cambiar-contrasena/",
        {"old_password": STRONG_PASSWORD, "new_password": "abcdefgh", "new_password_confirm": "abcdefgh"},
    )
    assert weak.status_code == status.HTTP_400_BAD_REQUEST
    user.refresh_from_db()
    assert user.check_password(STRONG_PASSWORD)

    strong = client.post(
        "/api/cuentas/cambiar-contrasena/",
        {"old_password": STRONG_PASSWORD, "new_password": OTHER_STRONG_PASSWORD, "new_password_confirm": OTHER_STRONG_PASSWORD},
    )
    assert strong.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.check_password(OTHER_STRONG_PASSWORD)


@pytest.mark.django_db
def test_password_reset_flow_rejects_weak_and_accepts_strong():
    user = User.objects.create_user(username="apireset", email="areset@example.com", password=STRONG_PASSWORD)
    client = APIClient()

    # Solicitud: el correo va al backend en memoria, nunca a Gmail.
    request = client.post("/api/cuentas/restablecer-contrasena/solicitar/", {"email": "areset@example.com"})
    assert request.status_code == status.HTTP_200_OK
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["areset@example.com"]

    payload = {
        "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": default_token_generator.make_token(user),
    }

    weak = client.post(
        "/api/cuentas/restablecer-contrasena/confirmar/",
        {**payload, "new_password": "qwertyui", "new_password_confirm": "qwertyui"},
    )
    assert weak.status_code == status.HTTP_400_BAD_REQUEST
    user.refresh_from_db()
    assert user.check_password(STRONG_PASSWORD)

    strong = client.post(
        "/api/cuentas/restablecer-contrasena/confirmar/",
        {**payload, "new_password": OTHER_STRONG_PASSWORD, "new_password_confirm": OTHER_STRONG_PASSWORD},
    )
    assert strong.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.check_password(OTHER_STRONG_PASSWORD)
