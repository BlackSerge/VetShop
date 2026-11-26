"""Acciones administrativas sobre pagos: decisiones registradas, sin reembolsos ni pedidos desde el panel (SQLite)."""

from datetime import timedelta

import pytest
from django.utils import timezone

from pedidos import resolution
from pedidos.exceptions import AdminActionError
from pedidos.models import Order, PaymentAttempt, PaymentIncident
from pedidos.test_fulfillment import abandoned_attempt, api, start_payment, webhook  # noqa: F401
from pedidos.test_support import api_client, fill_cart, make_product, make_user

Status = PaymentAttempt.Status
Kind = PaymentIncident.Kind
Resolution = PaymentAttempt.ResolutionKind
INLINE_MANAGEMENT = {  # datos del formulario de las líneas (solo lectura) que envía el navegador
    "items-TOTAL_FORMS": "0", "items-INITIAL_FORMS": "0", "items-MIN_NUM_FORMS": "0", "items-MAX_NUM_FORMS": "0",
}


@pytest.fixture
def user():
    return make_user("buyer")


@pytest.fixture
def product():
    return make_product("Pienso", price="100.00", offer="80.00", stock=50)


@pytest.fixture
def cart(user, product):
    return fill_cart(user, (product, 2))


@pytest.fixture
def root():
    admin = make_user("root")
    admin.is_superuser = True
    admin.is_staff = True
    admin.save()
    return admin


@pytest.fixture
def reconciling(api, user, cart):
    """Intento RECONCILING sin PaymentIntent conocido desde hace 25 h."""
    import stripe

    api.create_script.append(stripe.APIConnectionError("down"))
    api_client(user).post("/api/pedidos/create-payment-intent/", {}, format="json")
    attempt = PaymentAttempt.objects.get()
    PaymentAttempt.objects.filter(pk=attempt.pk).update(
        status=Status.RECONCILING, reconciling_since=timezone.now() - timedelta(hours=25)
    )
    attempt.refresh_from_db()
    return attempt


# ---------------------------------------------------------------------------
# Declarar abandonado (decisión administrativa excepcional)
# ---------------------------------------------------------------------------


def test_declare_abandoned_records_the_decision_with_residual_uncertainty(reconciling, root):
    attempt = resolution.declare_abandoned(reconciling.pk, "Stripe no responde desde ayer", True, root)
    attempt.refresh_from_db()
    assert attempt.status == Status.ABANDONED and not attempt.may_fulfill
    assert attempt.failure_reason == "admin_declared_abandoned"  # no `stripe_not_found`
    assert attempt.resolution_kind == Resolution.ADMIN_OVERRIDE and attempt.uncertainty_acknowledged
    assert attempt.resolution_status == "RESOLVED" and attempt.resolved_by == root and attempt.resolved_at
    assert attempt.resolution_note == "Stripe no responde desde ayer"
    incident = PaymentIncident.objects.get(kind=Kind.ADMIN_OVERRIDE_ABANDON)
    assert incident.status == "RESOLVED" and incident.resolved_by == root


@pytest.mark.parametrize(
    "note, acknowledged, message",
    [("", True, "nota"), ("   ", True, "nota"), ("motivo", False, "demostrado")],
)
def test_declare_abandoned_requires_note_and_acknowledgement(reconciling, root, note, acknowledged, message):
    with pytest.raises(AdminActionError, match=message):
        resolution.declare_abandoned(reconciling.pk, note, acknowledged, root)
    reconciling.refresh_from_db()
    assert reconciling.status == Status.RECONCILING


def test_declare_abandoned_requires_a_superuser(reconciling, user):
    staff = make_user("staff")
    staff.is_staff = True
    staff.save()
    for actor in (user, staff, None):
        with pytest.raises(AdminActionError, match="superusuario"):
            resolution.declare_abandoned(reconciling.pk, "motivo", True, actor)


def test_declare_abandoned_requires_more_than_24_hours_in_reconciling(reconciling, root):
    PaymentAttempt.objects.filter(pk=reconciling.pk).update(reconciling_since=timezone.now() - timedelta(hours=23))
    with pytest.raises(AdminActionError, match="24 h"):
        resolution.declare_abandoned(reconciling.pk, "motivo", True, root)
    PaymentAttempt.objects.filter(pk=reconciling.pk).update(reconciling_since=None)
    with pytest.raises(AdminActionError, match="24 h"):
        resolution.declare_abandoned(reconciling.pk, "motivo", True, root)


@pytest.mark.parametrize("status", [Status.CREATING, Status.PENDING, Status.CANCELLING, Status.COMPLETED])
def test_declare_abandoned_only_from_reconciling(reconciling, root, status):
    PaymentAttempt.objects.filter(pk=reconciling.pk).update(
        status=status, may_fulfill=status in PaymentAttempt.ACTIVE_STATUSES
    )
    with pytest.raises(AdminActionError, match="RECONCILING"):
        resolution.declare_abandoned(reconciling.pk, "motivo", True, root)


def test_declare_abandoned_is_refused_when_a_client_secret_may_have_been_delivered(reconciling, root):
    PaymentAttempt.objects.filter(pk=reconciling.pk).update(stripe_payment_intent_id="pi_known")
    with pytest.raises(AdminActionError, match="client_secret"):
        resolution.declare_abandoned(reconciling.pk, "motivo", True, root)
    PaymentAttempt.objects.filter(pk=reconciling.pk).update(stripe_payment_intent_id=None, stripe_calls_succeeded=1)
    with pytest.raises(AdminActionError, match="client_secret"):
        resolution.declare_abandoned(reconciling.pk, "motivo", True, root)
    assert PaymentAttempt.objects.get().status == Status.RECONCILING


def test_declare_abandoned_is_refused_with_unresolved_candidates(reconciling, root):
    PaymentIncident.objects.create(kind=Kind.RECONCILE_MULTIPLE_CANDIDATES, user=reconciling.user, attempt=reconciling)
    with pytest.raises(AdminActionError, match="candidatos"):
        resolution.declare_abandoned(reconciling.pk, "motivo", True, root)


def test_abandoned_attempt_allows_a_new_payment_and_a_late_charge_blocks_again(api, reconciling, root, cart):
    resolution.declare_abandoned(reconciling.pk, "motivo", True, root)
    response = api_client(reconciling.user).post("/api/pedidos/create-payment-intent/", {}, format="json")
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Registrar la resolución de un cobro sin pedido
# ---------------------------------------------------------------------------


@pytest.fixture
def paid_unfulfilled(api, settings, user, cart):
    attempt, intent = start_payment(api, user)
    assert webhook(settings, api.succeed(intent["id"], amount_received=1)).status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == Status.PAID_UNFULFILLED
    return attempt


@pytest.mark.parametrize("kind", [Resolution.REFUNDED, Resolution.FULFILLED_MANUALLY, Resolution.OTHER])
def test_resolve_paid_attempt_records_the_decision_and_unblocks_the_user(paid_unfulfilled, root, user, kind):
    client = api_client(user)
    assert client.post("/api/pedidos/create-payment-intent/", {}, format="json").status_code == 409
    resolution.resolve_paid_attempt(paid_unfulfilled.pk, kind, "re_123 reembolsado", root)
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "RESOLVED" and paid_unfulfilled.resolution_kind == kind
    assert paid_unfulfilled.resolution_note == "re_123 reembolsado"
    assert paid_unfulfilled.resolved_by == root and paid_unfulfilled.resolved_at
    assert not Order.objects.exists()  # solo se registra la decisión
    assert client.post("/api/pedidos/create-payment-intent/", {}, format="json").status_code == 200


def test_resolve_paid_attempt_validations(paid_unfulfilled, root, user):
    with pytest.raises(AdminActionError, match="nota"):
        resolution.resolve_paid_attempt(paid_unfulfilled.pk, Resolution.REFUNDED, "", root)
    with pytest.raises(AdminActionError, match="no válido"):
        resolution.resolve_paid_attempt(paid_unfulfilled.pk, Resolution.ADMIN_OVERRIDE, "x", root)
    with pytest.raises(AdminActionError, match="superusuario"):
        resolution.resolve_paid_attempt(paid_unfulfilled.pk, Resolution.REFUNDED, "x", user)
    resolution.resolve_paid_attempt(paid_unfulfilled.pk, Resolution.OTHER, "ok", root)
    with pytest.raises(AdminActionError, match="resolución abierta"):
        resolution.resolve_paid_attempt(paid_unfulfilled.pk, Resolution.OTHER, "otra vez", root)


def test_two_paid_attempts_are_resolved_together_through_the_group_incident(api, settings, user, cart, root):
    attempt_a, intent_a = abandoned_attempt(api, user)
    attempt_b, intent_b = start_payment(api, user)
    webhook(settings, api.succeed(intent_a["id"]))
    webhook(settings, api.succeed(intent_b["id"]))
    group = PaymentIncident.objects.get(kind=Kind.MULTIPLE_ATTEMPTS_PAID)
    assert group.status == "OPEN"
    with pytest.raises(AdminActionError, match="grupo"):
        resolution.resolve_incident_manually(group.pk, "x", root)
    resolution.resolve_paid_attempt(attempt_a.pk, Resolution.REFUNDED, "re_1", root)
    group.refresh_from_db()
    assert group.status == "RESOLVED"  # ya no queda ningún cobro sin resolver
    assert PaymentIncident.objects.get(kind=Kind.PAID_AFTER_ABANDON).status == "RESOLVED"
    assert Order.objects.count() == 1


def test_resolve_incident_manually(api, settings, root):
    orphan = api.orphan_intent(500, {"x": "y"})
    api.succeed(orphan["id"])
    webhook(settings, orphan)
    incident = PaymentIncident.objects.get()
    with pytest.raises(AdminActionError, match="nota"):
        resolution.resolve_incident_manually(incident.pk, " ", root)
    resolution.resolve_incident_manually(incident.pk, "revisado en el panel de Stripe", root)
    incident.refresh_from_db()
    assert incident.status == "RESOLVED" and incident.resolved_by == root and incident.resolved_at
    with pytest.raises(AdminActionError, match="ya está resuelta"):
        resolution.resolve_incident_manually(incident.pk, "otra vez", root)


def test_payment_incident_must_be_resolved_through_its_attempt(paid_unfulfilled, root):
    incident = PaymentIncident.objects.create(
        kind=Kind.PAID_AFTER_ABANDON, user=paid_unfulfilled.user, attempt=paid_unfulfilled
    )
    with pytest.raises(AdminActionError, match="desde el intento"):
        resolution.resolve_incident_manually(incident.pk, "x", root)


def test_retry_cancellation_and_reconcile_actions(api, user, cart, root):
    attempt, intent = start_payment(api, user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.CANCELLING)
    assert resolution.retry_cancellation(attempt.pk, root) == "cancelled"
    with pytest.raises(AdminActionError):
        resolution.reconcile(attempt.pk, root)
    with pytest.raises(AdminActionError, match="superusuario"):
        resolution.retry_cancellation(attempt.pk, user)


# ---------------------------------------------------------------------------
# Admin de Django
# ---------------------------------------------------------------------------


def test_payment_admin_is_superuser_only(client, user, root, reconciling):
    staff = make_user("staff2")
    staff.is_staff = True
    staff.save()
    url = f"/admin/pedidos/paymentattempt/{reconciling.pk}/change/"
    client.force_login(staff)
    assert client.get("/admin/pedidos/paymentattempt/").status_code == 403
    client.force_login(root)
    assert client.get("/admin/pedidos/paymentattempt/").status_code == 200
    assert client.get(url).status_code == 200
    assert client.post(f"/admin/pedidos/paymentattempt/{reconciling.pk}/delete/", {"post": "yes"}).status_code == 403
    assert PaymentAttempt.objects.filter(pk=reconciling.pk).exists()


def test_payment_admin_form_declares_abandoned_and_reports_errors(client, root, reconciling):
    client.force_login(root)
    url = f"/admin/pedidos/paymentattempt/{reconciling.pk}/change/"
    refused = client.post(url, {**INLINE_MANAGEMENT, "admin_action": "abandon", "note": "motivo"}, follow=True)
    assert "Debes confirmar que no está demostrado" in refused.content.decode()  # mensaje de error, no la etiqueta
    reconciling.refresh_from_db()
    assert reconciling.status == Status.RECONCILING
    client.post(
        url, {**INLINE_MANAGEMENT, "admin_action": "abandon", "note": "motivo", "confirm_uncertainty": "on"}, follow=True
    )
    reconciling.refresh_from_db()
    assert reconciling.status == Status.ABANDONED and reconciling.resolved_by == root


def test_payment_admin_form_resolves_a_paid_attempt(client, root, paid_unfulfilled):
    client.force_login(root)
    url = f"/admin/pedidos/paymentattempt/{paid_unfulfilled.pk}/change/"
    client.post(
        url, {**INLINE_MANAGEMENT, "admin_action": "resolve", "resolution_kind_choice": "REFUNDED", "note": "re_9"},
        follow=True,
    )
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "RESOLVED" and paid_unfulfilled.resolution_kind == "REFUNDED"


def test_incident_admin_form_resolves_an_incident(client, root, api, settings):
    orphan = api.orphan_intent(500, {"x": "y"})
    api.succeed(orphan["id"])
    webhook(settings, orphan)
    incident = PaymentIncident.objects.get()
    client.force_login(root)
    url = f"/admin/pedidos/paymentincident/{incident.pk}/change/"
    client.post(url, {"resolve": "on", "note": ""}, follow=True)
    incident.refresh_from_db()
    assert incident.status == "OPEN"
    client.post(url, {"resolve": "on", "note": "visto"}, follow=True)
    incident.refresh_from_db()
    assert incident.status == "RESOLVED"
