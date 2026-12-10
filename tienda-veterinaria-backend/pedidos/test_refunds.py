"""Reembolso desde el admin de un cobro sin pedido (SQLite): Stripe simulado, sin red."""

import pytest
import stripe

from pedidos import resolution
from pedidos.exceptions import AdminActionError
from pedidos.models import PaymentAttempt, PaymentIncident
from pedidos.test_resolution import cart, paid_unfulfilled, product, root, user  # noqa: F401
from pedidos.test_fulfillment import api  # noqa: F401
from pedidos.test_support import api_client

Status = PaymentAttempt.Status


def refund(attempt, actor, note="Sin stock: se devuelve el importe", confirmed=True):
    return resolution.refund_paid_attempt(attempt.pk, note, confirmed, actor)


def test_refund_creates_one_full_refund_and_records_the_resolution(api, paid_unfulfilled, root, user):
    client = api_client(user)
    assert client.post("/api/pedidos/create-payment-intent/", {}, format="json").status_code == 409

    refund_id = refund(paid_unfulfilled, root)

    pi_id = paid_unfulfilled.stripe_payment_intent_id
    assert api.refund_calls() == [("refund", pi_id)]
    assert [r["id"] for r in api.refunds[pi_id]] == [refund_id]
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "RESOLVED"
    assert paid_unfulfilled.resolution_kind == PaymentAttempt.ResolutionKind.REFUNDED
    assert refund_id in paid_unfulfilled.resolution_note and paid_unfulfilled.resolved_by == root
    assert not PaymentIncident.objects.filter(attempt=paid_unfulfilled, status=PaymentIncident.Status.OPEN).exists()
    assert client.post("/api/pedidos/create-payment-intent/", {}, format="json").status_code == 200


def test_the_refund_uses_a_fixed_idempotency_key_per_attempt(api, paid_unfulfilled, root, monkeypatch):
    seen = []
    original = api.create_refund

    def spy(**kwargs):
        seen.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(stripe.Refund, "create", spy)
    refund(paid_unfulfilled, root)
    assert seen[0]["idempotency_key"] == f"vetshop-refund-{paid_unfulfilled.public_id}"
    assert seen[0]["payment_intent"] == paid_unfulfilled.stripe_payment_intent_id
    assert "amount" not in seen[0]  # reembolso total


@pytest.mark.parametrize("error", [stripe.APIConnectionError("down"), stripe.APIError("500")])
def test_an_uncertain_refund_records_nothing_and_a_retry_does_not_refund_twice(api, paid_unfulfilled, root, error):
    api.refund_script.append(error)
    with pytest.raises(AdminActionError, match="no se ha registrado nada"):
        refund(paid_unfulfilled, root)
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "OPEN"

    refund(paid_unfulfilled, root)
    assert len(api.refunds[paid_unfulfilled.stripe_payment_intent_id]) == 1
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "RESOLVED"


def test_a_lost_response_is_recovered_by_the_retry_with_the_same_refund(api, paid_unfulfilled, root):
    api.refund_script.append("lose_response")
    with pytest.raises(AdminActionError):
        refund(paid_unfulfilled, root)
    refund_id = refund(paid_unfulfilled, root)
    refunds = api.refunds[paid_unfulfilled.stripe_payment_intent_id]
    assert len(refunds) == 1 and refunds[0]["id"] == refund_id


def test_a_charge_refunded_outside_the_system_is_recorded_with_that_refund(api, paid_unfulfilled, root):
    pi_id = paid_unfulfilled.stripe_payment_intent_id
    api.refunds[pi_id] = [{"id": "re_panel", "status": "succeeded"}]

    assert refund(paid_unfulfilled, root) == "re_panel"
    paid_unfulfilled.refresh_from_db()
    assert "re_panel" in paid_unfulfilled.resolution_note


@pytest.mark.parametrize("status", ["failed", "canceled", "requires_action"])
def test_a_refund_that_stripe_does_not_confirm_is_not_recorded(api, paid_unfulfilled, root, status):
    api.refund_status = status
    with pytest.raises(AdminActionError, match=status):
        refund(paid_unfulfilled, root)
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "OPEN"


def test_a_pending_refund_is_recorded_with_its_status(api, paid_unfulfilled, root):
    api.refund_status = "pending"
    refund(paid_unfulfilled, root)
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "RESOLVED" and "pending" in paid_unfulfilled.resolution_note


def test_stripe_rejecting_the_refund_is_reported_and_nothing_is_recorded(api, paid_unfulfilled, root):
    api.refund_script.append(stripe.InvalidRequestError("No such payment_intent", "payment_intent", code="resource_missing"))
    with pytest.raises(AdminActionError, match="rechazó"):
        refund(paid_unfulfilled, root)
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "OPEN"


def test_refund_validations_happen_before_calling_stripe(api, paid_unfulfilled, root, user):
    with pytest.raises(AdminActionError, match="superusuario"):
        refund(paid_unfulfilled, user)
    with pytest.raises(AdminActionError, match="nota"):
        refund(paid_unfulfilled, root, note=" ")
    with pytest.raises(AdminActionError, match="confirmar"):
        refund(paid_unfulfilled, root, confirmed=False)
    resolution.resolve_paid_attempt(paid_unfulfilled.pk, PaymentAttempt.ResolutionKind.OTHER, "ya resuelto", root)
    with pytest.raises(AdminActionError, match="resolución abierta"):
        refund(paid_unfulfilled, root)
    assert api.refund_calls() == []


def test_an_attempt_without_payment_intent_cannot_be_refunded_from_the_admin(api, paid_unfulfilled, root):
    PaymentAttempt.objects.filter(pk=paid_unfulfilled.pk).update(stripe_payment_intent_id=None)
    with pytest.raises(AdminActionError, match="PaymentIntent"):
        refund(paid_unfulfilled, root)
    assert api.refund_calls() == []


def test_a_resolution_recorded_while_refunding_keeps_the_refund_visible(api, paid_unfulfilled, root, monkeypatch):
    original = api.create_refund

    def resolved_meanwhile(**kwargs):
        result = original(**kwargs)
        resolution.resolve_paid_attempt(paid_unfulfilled.pk, PaymentAttempt.ResolutionKind.OTHER, "otra decisión", root)
        return result

    monkeypatch.setattr(stripe.Refund, "create", resolved_meanwhile)
    with pytest.raises(AdminActionError, match="re_fake_1 hecho en Stripe"):
        refund(paid_unfulfilled, root)
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_kind == "OTHER"  # la otra decisión no se pisa


def test_admin_refund_action(client, api, paid_unfulfilled, root):
    client.force_login(root)
    change = client.get(f"/admin/pedidos/paymentattempt/{paid_unfulfilled.pk}/change/")
    assert b"Reembolsar en Stripe" in change.content

    url = f"/admin/pedidos/paymentattempt/{paid_unfulfilled.pk}/accion/refund/"
    assert client.get(url).status_code == 405
    client.post(url, {"note": "sin stock"}, follow=True)  # sin la casilla de confirmación
    assert api.refund_calls() == []

    response = client.post(url, {"note": "sin stock", "confirm_refund": "on"}, follow=True)
    assert "confirmado por Stripe" in response.content.decode()
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_kind == PaymentAttempt.ResolutionKind.REFUNDED
