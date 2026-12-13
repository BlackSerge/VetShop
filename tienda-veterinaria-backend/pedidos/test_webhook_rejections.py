import hashlib
import hmac
import logging
import time

import pytest
from django.urls import reverse

FAKE_SECRET = "whsec_test_only_not_real"
PAYLOAD = b'{"id": "evt_test", "type": "payment_intent.succeeded", "data": {"object": {}}}'


def _signature(timestamp: int, payload: bytes = PAYLOAD) -> str:
    signed = f"{timestamp}.".encode() + payload
    digest = hmac.new(FAKE_SECRET.encode(), signed, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


@pytest.mark.django_db
def test_a_late_signature_is_rejected_and_the_reason_is_logged(client, settings, caplog):
    """Un reloj desfasado deja la firma fuera de la tolerancia: el log debe decirlo, sin la cabecera ni el cuerpo."""
    settings.STRIPE_WEBHOOK_SECRET = FAKE_SECRET
    header = _signature(int(time.time()) - 3600)

    with caplog.at_level(logging.WARNING, logger="pedidos.payments"):
        response = client.post(
            reverse("pedidos:stripe_webhook"), data=PAYLOAD, content_type="application/json", HTTP_STRIPE_SIGNATURE=header
        )

    assert response.status_code == 400
    messages = [r.getMessage() for r in caplog.records if r.name == "pedidos.payments"]
    assert any("Webhook rechazado" in m and "tolerance" in m for m in messages)
    assert all(header not in m and "payment_intent.succeeded" not in m for m in messages)


@pytest.mark.django_db
def test_a_valid_signature_is_not_rejected(client, settings, caplog):
    settings.STRIPE_WEBHOOK_SECRET = FAKE_SECRET

    payload = b'{"id": "evt_test", "type": "charge.updated", "data": {"object": {}}}'

    with caplog.at_level(logging.WARNING, logger="pedidos.payments"):
        response = client.post(
            reverse("pedidos:stripe_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=_signature(int(time.time()), payload),
        )

    assert response.status_code == 200
    assert not any("Webhook rechazado" in r.getMessage() for r in caplog.records)
