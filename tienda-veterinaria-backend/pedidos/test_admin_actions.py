"""Acciones administrativas de pagos mediante vistas propias (SQLite).

La ausencia de transacción abierta durante las llamadas a Stripe y la concurrencia entre administradores se
prueban en PostgreSQL en pedidos/test_admin_actions_postgres.py.
"""

import ast
import re
from datetime import timedelta
from pathlib import Path

import pytest
import stripe
from django.core.exceptions import PermissionDenied  # noqa: F401
from django.test import Client, override_settings
from django.utils import timezone

import pedidos
from pedidos import payment_recovery, resolution
from pedidos.exceptions import PaymentBusyError
from pedidos.fulfillment import process_payment_succeeded
from pedidos.models import Order, PaymentAttempt, PaymentIncident
from pedidos.test_fulfillment import abandoned_attempt, api, cart, product, start_payment, user, webhook  # noqa: F401
from pedidos.test_resolution import paid_unfulfilled, reconciling, root  # noqa: F401
from pedidos.test_support import api_client, make_user
from productos.models import Producto

Status = PaymentAttempt.Status
Kind = PaymentIncident.Kind
SERVICES = ("resolve_paid_attempt", "declare_abandoned", "resolve_incident_manually", "retry_cancellation", "reconcile")
ATTEMPT_ACTIONS = ("resolve", "abandon", "retry_cancel", "reconcile")


def attempt_url(attempt, action):
    return f"/admin/pedidos/paymentattempt/{attempt.pk}/accion/{action}/"


def incident_url(incident, action="resolve"):
    return f"/admin/pedidos/paymentincident/{incident.pk}/accion/{action}/"


def forbid_services(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("se invocó un servicio sin autorización")

    for name in SERVICES:
        monkeypatch.setattr(resolution, name, boom)


def snapshot(attempt):
    attempt.refresh_from_db()
    return (
        attempt.status, attempt.may_fulfill, attempt.resolution_status, attempt.resolution_kind,
        attempt.resolution_note, attempt.resolved_by_id, attempt.resolved_at, attempt.stripe_payment_intent_id,
    )


def page(response):
    return response.content.decode()


def attempt_in(status, **extra):
    """Intento creado directamente (otro usuario) para comprobar la interfaz en distintos estados."""
    data = dict(
        user=make_user(f"owner_{status.lower()}_{PaymentAttempt.objects.count()}"), amount_cents=100, total=1,
        items_signature="x", status=status, may_fulfill=status in PaymentAttempt.ACTIVE_STATUSES,
    )
    if status == Status.PAID_UNFULFILLED:
        data["resolution_status"] = PaymentAttempt.ResolutionStatus.OPEN
    return PaymentAttempt.objects.create(**{**data, **extra})


@pytest.fixture
def staff():
    account = make_user("staffonly")
    account.is_staff = True
    account.save()
    return account


@pytest.fixture
def cancelling(api, user, cart):
    attempt, intent = start_payment(api, user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.CANCELLING)
    attempt.refresh_from_db()
    return attempt, intent


@pytest.fixture
def adoptable(api, user, cart):
    """Intento RECONCILING cuyo PaymentIntent existe en Stripe (se perdió la respuesta de `create`)."""
    api.create_script.append("lose_response")
    api_client(user).post("/api/pedidos/create-payment-intent/", {}, format="json")
    attempt = PaymentAttempt.objects.get()
    PaymentAttempt.objects.filter(pk=attempt.pk).update(status=Status.RECONCILING, reconciling_since=timezone.now())
    attempt.refresh_from_db()
    return attempt


@pytest.fixture
def open_incident(api, settings):
    orphan = api.orphan_intent(500, {"x": "y"})
    api.succeed(orphan["id"])
    webhook(settings, orphan)
    return PaymentIncident.objects.get()


# ---------------------------------------------------------------------------
# Permisos: matriz usuario x acción
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("action", ATTEMPT_ACTIONS)
def test_anonymous_and_non_staff_are_sent_to_login_and_no_service_runs(client, monkeypatch, reconciling, user, action):
    forbid_services(monkeypatch)
    before = snapshot(reconciling)
    response = client.post(attempt_url(reconciling, action), {"note": "x", "resolution_kind": "REFUNDED"})
    assert response.status_code == 302 and response["Location"].startswith("/admin/login/")
    client.force_login(user)  # autenticado, pero no es staff
    response = client.post(attempt_url(reconciling, action), {"note": "x", "resolution_kind": "REFUNDED"})
    assert response.status_code == 302 and response["Location"].startswith("/admin/login/")
    assert snapshot(reconciling) == before


@pytest.mark.parametrize("action", ATTEMPT_ACTIONS)
def test_staff_without_superuser_gets_403_and_no_service_runs(client, monkeypatch, reconciling, staff, action):
    forbid_services(monkeypatch)
    before = snapshot(reconciling)
    client.force_login(staff)
    assert client.post(attempt_url(reconciling, action), {"note": "x"}).status_code == 403
    assert client.get(attempt_url(reconciling, action)).status_code == 403
    assert client.get(f"/admin/pedidos/paymentattempt/{reconciling.pk}/change/").status_code == 403
    assert snapshot(reconciling) == before


def test_inactive_superuser_cannot_act(client, monkeypatch, reconciling, root):
    forbid_services(monkeypatch)
    root.is_active = False
    root.save()
    client.force_login(root)  # el backend rechaza a los usuarios inactivos: queda anónimo
    response = client.post(attempt_url(reconciling, "abandon"), {"note": "x", "confirm_uncertainty": "on"})
    assert response.status_code == 302 and response["Location"].startswith("/admin/login/")


def test_incident_actions_follow_the_same_matrix(client, monkeypatch, open_incident, user, staff, root):
    forbid_services(monkeypatch)
    for account, expected in ((None, 302), (user, 302), (staff, 403)):
        if account is not None:
            client.force_login(account)
        response = client.post(incident_url(open_incident), {"note": "x"})
        assert response.status_code == expected
    open_incident.refresh_from_db()
    assert open_incident.status == "OPEN"


# ---------------------------------------------------------------------------
# El superusuario puede, a través de los servicios reales
# ---------------------------------------------------------------------------


def test_superuser_resolves_a_paid_attempt_and_the_incident_history_is_preserved(client, root, paid_unfulfilled):
    late = PaymentIncident.objects.create(
        kind=Kind.PAID_AFTER_ABANDON, user=paid_unfulfilled.user, attempt=paid_unfulfilled
    )
    before_ids = set(PaymentIncident.objects.values_list("pk", flat=True))
    client.force_login(root)
    response = client.post(
        attempt_url(paid_unfulfilled, "resolve"), {"resolution_kind": "REFUNDED", "note": "re_1"}, follow=True
    )
    assert "Resolución del cobro registrada." in page(response)
    paid_unfulfilled.refresh_from_db()
    assert (paid_unfulfilled.resolution_status, paid_unfulfilled.resolution_kind) == ("RESOLVED", "REFUNDED")
    assert paid_unfulfilled.resolved_by == root and paid_unfulfilled.resolution_note == "re_1"
    late.refresh_from_db()
    assert late.status == "RESOLVED" and late.resolution_note == "re_1"  # la incidencia se cierra, no se borra
    assert set(PaymentIncident.objects.values_list("pk", flat=True)) == before_ids
    assert not Order.objects.exists()


def test_superuser_declares_an_attempt_abandoned_with_the_audit_trail(client, root, reconciling):
    client.force_login(root)
    response = client.post(
        attempt_url(reconciling, "abandon"), {"note": "Stripe sin respuesta", "confirm_uncertainty": "on"}, follow=True
    )
    assert "decisión administrativa" in page(response)
    reconciling.refresh_from_db()
    assert reconciling.status == Status.ABANDONED and reconciling.failure_reason == "admin_declared_abandoned"
    assert PaymentIncident.objects.get(kind=Kind.ADMIN_OVERRIDE_ABANDON).status == "RESOLVED"


def test_superuser_retries_a_cancellation_through_the_service(client, root, api, cancelling):
    attempt, intent = cancelling
    client.force_login(root)
    response = client.post(attempt_url(attempt, "retry_cancel"), follow=True)
    assert "Stripe confirmó la cancelación" in page(response)
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLED and intent["status"] == "canceled"


def test_superuser_reconciles_an_attempt_and_adopts_the_single_positive_candidate(client, root, api, adoptable):
    client.force_login(root)
    response = client.post(attempt_url(adoptable, "reconcile"), follow=True)
    assert "PENDING" in page(response)
    adoptable.refresh_from_db()
    assert adoptable.status == Status.PENDING and adoptable.stripe_payment_intent_id == api.last_intent["id"]


def test_superuser_resolves_an_incident(client, root, open_incident):
    client.force_login(root)
    client.post(incident_url(open_incident), {"note": "revisado en Stripe"}, follow=True)
    open_incident.refresh_from_db()
    assert (open_incident.status, open_incident.resolved_by) == ("RESOLVED", root)


def test_actions_are_available_while_operations_are_frozen(client, root, paid_unfulfilled):
    from operaciones.models import OperationsFreeze

    OperationsFreeze.objects.filter(pk=1).update(state="FROZEN")  # la congelación afecta a pagos y catálogo, no a la resolución
    client.force_login(root)
    client.post(attempt_url(paid_unfulfilled, "resolve"), {"resolution_kind": "OTHER", "note": "ok"})
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "RESOLVED"


# ---------------------------------------------------------------------------
# GET no modifica, solo POST, CSRF
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["get", "put", "patch", "delete"])
def test_only_post_is_accepted_and_nothing_runs(client, monkeypatch, root, reconciling, method):
    forbid_services(monkeypatch)
    before = snapshot(reconciling)
    client.force_login(root)
    response = getattr(client, method)(attempt_url(reconciling, "abandon"))
    assert response.status_code == 405 and response["Allow"] == "POST"
    assert snapshot(reconciling) == before


def test_viewing_the_record_does_not_modify_data(client, monkeypatch, root, paid_unfulfilled):
    forbid_services(monkeypatch)
    before = snapshot(paid_unfulfilled)
    client.force_login(root)
    assert client.get(f"/admin/pedidos/paymentattempt/{paid_unfulfilled.pk}/change/").status_code == 200
    assert client.get("/admin/pedidos/paymentattempt/").status_code == 200
    assert snapshot(paid_unfulfilled) == before


def test_post_without_csrf_token_is_rejected_and_the_rendered_form_carries_a_valid_one(monkeypatch, root, paid_unfulfilled):
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(root)
    before = snapshot(paid_unfulfilled)
    forbid_services(monkeypatch)
    assert strict.post(attempt_url(paid_unfulfilled, "resolve"), {"resolution_kind": "REFUNDED", "note": "x"}).status_code == 403
    assert snapshot(paid_unfulfilled) == before
    monkeypatch.undo()

    html = page(strict.get(f"/admin/pedidos/paymentattempt/{paid_unfulfilled.pk}/change/"))
    assert f'action="{attempt_url(paid_unfulfilled, "resolve")}"' in html  # el formulario de la acción se dibuja
    token = re.findall(r'name="csrfmiddlewaretoken" value="([^"]+)"', html)[-1]
    response = strict.post(
        attempt_url(paid_unfulfilled, "resolve"),
        {"resolution_kind": "REFUNDED", "note": "con token", "csrfmiddlewaretoken": token},
    )
    assert response.status_code == 302
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "RESOLVED"


# ---------------------------------------------------------------------------
# Datos manipulados, identificadores y estados incompatibles
# ---------------------------------------------------------------------------


def test_unknown_action_and_unknown_or_malformed_ids_are_404(client, monkeypatch, root, reconciling):
    forbid_services(monkeypatch)
    client.force_login(root)
    assert client.post(attempt_url(reconciling, "delete_everything")).status_code == 404
    assert client.post("/admin/pedidos/paymentattempt/999999/accion/abandon/").status_code == 404
    malformed = client.post("/admin/pedidos/paymentattempt/abc/accion/abandon/")
    assert malformed.status_code == 302 and malformed["Location"].endswith("/abc/accion/abandon/change/")
    missing = client.get(malformed["Location"])  # Django lo trata como una ficha inexistente
    assert missing.status_code == 302 and missing["Location"] == "/admin/"
    assert client.post("/admin/pedidos/paymentincident/999999/accion/resolve/").status_code == 404
    assert client.post(incident_url(reconciling, "reconcile")).status_code == 404  # el incidente no tiene esa acción


@pytest.mark.parametrize("kind", ["", "ADMIN_OVERRIDE", "refunded", "<script>"])
def test_invalid_resolution_kind_is_rejected_without_changes(client, root, paid_unfulfilled, kind):
    before = snapshot(paid_unfulfilled)
    client.force_login(root)
    response = client.post(attempt_url(paid_unfulfilled, "resolve"), {"resolution_kind": kind, "note": "x"}, follow=True)
    assert "Tipo de resolución no válido." in page(response)
    assert snapshot(paid_unfulfilled) == before


def test_missing_note_is_rejected_when_resolving(client, root, paid_unfulfilled):
    client.force_login(root)
    url = attempt_url(paid_unfulfilled, "resolve")
    assert "La nota es obligatoria." in page(client.post(url, {"resolution_kind": "REFUNDED", "note": "  "}, follow=True))
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.resolution_status == "OPEN"


def test_missing_note_is_rejected_when_abandoning(client, root, reconciling):
    client.force_login(root)
    url = attempt_url(reconciling, "abandon")
    assert "La nota es obligatoria." in page(client.post(url, {"confirm_uncertainty": "on"}, follow=True))
    reconciling.refresh_from_db()
    assert reconciling.status == Status.RECONCILING


def test_fields_that_are_not_part_of_the_action_are_ignored(client, root, paid_unfulfilled):
    paid_before = (paid_unfulfilled.stripe_payment_intent_id, paid_unfulfilled.paid_amount_cents)
    client.force_login(root)
    client.post(
        attempt_url(paid_unfulfilled, "resolve"),
        {
            "resolution_kind": "OTHER", "note": "ok", "status": "COMPLETED", "may_fulfill": "on", "order": "1",
            "resolved_by": "999", "stripe_payment_intent_id": "pi_manipulado", "paid_amount_cents": "1",
        },
    )
    paid_unfulfilled.refresh_from_db()
    assert paid_unfulfilled.status == Status.PAID_UNFULFILLED and not paid_unfulfilled.may_fulfill
    assert paid_unfulfilled.order is None and paid_unfulfilled.resolved_by == root
    assert (paid_unfulfilled.stripe_payment_intent_id, paid_unfulfilled.paid_amount_cents) == paid_before


def test_actions_on_an_incompatible_state_are_refused_without_changes(client, root, api, user, cart, paid_unfulfilled):
    pending_attempt = PaymentAttempt.objects.create(
        user=make_user("other"), amount_cents=100, total=1, items_signature="x", status=Status.PENDING
    )
    client.force_login(root)
    api.calls.clear()  # las fixtures ya llamaron a `create`
    expectations = (
        (paid_unfulfilled, "abandon", "Solo se puede abandonar un intento en RECONCILING."),
        (paid_unfulfilled, "retry_cancel", "El intento no tiene una cancelación pendiente."),
        (paid_unfulfilled, "reconcile", "El intento no necesita reconciliación."),
        (pending_attempt, "resolve", "resolución abierta"),
        (pending_attempt, "abandon", "Solo se puede abandonar un intento en RECONCILING."),
        (pending_attempt, "retry_cancel", "El intento no tiene una cancelación pendiente."),
        (pending_attempt, "reconcile", "El intento no necesita reconciliación."),
    )
    for attempt, action, message in expectations:
        before = snapshot(attempt)
        response = client.post(attempt_url(attempt, action), {"resolution_kind": "REFUNDED", "note": "x", "confirm_uncertainty": "on"}, follow=True)
        assert message in page(response), (attempt.status, action)
        assert snapshot(attempt) == before
    assert api.calls == []  # un estado incompatible nunca llega a Stripe


def test_incident_rules_still_apply_through_the_view(client, root, paid_unfulfilled):
    group = PaymentIncident.objects.create(kind=Kind.MULTIPLE_ATTEMPTS_PAID, user=paid_unfulfilled.user)
    bound = PaymentIncident.objects.create(kind=Kind.PAID_AFTER_ABANDON, user=paid_unfulfilled.user, attempt=paid_unfulfilled)
    client.force_login(root)
    assert "grupo" in page(client.post(incident_url(group), {"note": "x"}, follow=True))
    assert "desde el intento" in page(client.post(incident_url(bound), {"note": "x"}, follow=True))
    group.refresh_from_db()
    bound.refresh_from_db()
    assert group.status == bound.status == "OPEN"


# ---------------------------------------------------------------------------
# Solicitudes repetidas
# ---------------------------------------------------------------------------


def test_repeating_a_resolution_does_not_change_the_recorded_decision(client, root, paid_unfulfilled):
    client.force_login(root)
    first = {"resolution_kind": "REFUNDED", "note": "primera decisión"}
    assert "Resolución del cobro registrada." in page(client.post(attempt_url(paid_unfulfilled, "resolve"), first, follow=True))
    recorded = snapshot(paid_unfulfilled)
    again = client.post(
        attempt_url(paid_unfulfilled, "resolve"), {"resolution_kind": "OTHER", "note": "segunda"}, follow=True
    )
    assert "resolución abierta" in page(again) and snapshot(paid_unfulfilled) == recorded


def test_repeating_an_abandon_creates_a_single_override_incident(client, root, reconciling):
    client.force_login(root)
    data = {"note": "motivo", "confirm_uncertainty": "on"}
    client.post(attempt_url(reconciling, "abandon"), data)
    assert "Solo se puede abandonar" in page(client.post(attempt_url(reconciling, "abandon"), data, follow=True))
    assert PaymentIncident.objects.filter(kind=Kind.ADMIN_OVERRIDE_ABANDON).count() == 1


def test_repeating_a_cancellation_retry_after_it_is_confirmed_is_refused(client, root, cancelling):
    attempt, _ = cancelling
    client.force_login(root)
    client.post(attempt_url(attempt, "retry_cancel"))
    assert "no tiene una cancelación pendiente" in page(client.post(attempt_url(attempt, "retry_cancel"), follow=True))


# ---------------------------------------------------------------------------
# Errores de servicio sin corrupción parcial
# ---------------------------------------------------------------------------


def test_an_unexpected_service_error_rolls_back_and_is_not_swallowed(client, monkeypatch, root, paid_unfulfilled):
    incident = PaymentIncident.objects.create(kind=Kind.PAID_AFTER_ABANDON, user=paid_unfulfilled.user, attempt=paid_unfulfilled)
    before = snapshot(paid_unfulfilled)

    def boom(*args, **kwargs):
        raise RuntimeError("fallo al cerrar la incidencia")

    monkeypatch.setattr(resolution, "resolve_incident", boom)  # tras escribir el intento, dentro de la transacción del servicio
    client.force_login(root)
    with pytest.raises(RuntimeError):
        client.post(attempt_url(paid_unfulfilled, "resolve"), {"resolution_kind": "REFUNDED", "note": "x"})
    assert snapshot(paid_unfulfilled) == before and PaymentIncident.objects.get(pk=incident.pk).status == "OPEN"


def test_a_retryable_payment_error_is_shown_as_a_message_not_a_server_error(client, monkeypatch, root, paid_unfulfilled):
    def busy(*args, **kwargs):
        raise PaymentBusyError()

    monkeypatch.setattr(resolution, "resolve_paid_attempt", busy)
    client.force_login(root)
    response = client.post(attempt_url(paid_unfulfilled, "resolve"), {"resolution_kind": "REFUNDED", "note": "x"}, follow=True)
    assert response.status_code == 200 and "Reintenta en unos segundos" in page(response)


# ---------------------------------------------------------------------------
# Reglas de negocio: las acciones no crean pedidos ni mueven inventario por su cuenta
# ---------------------------------------------------------------------------


def test_resolving_abandoning_and_cancelling_never_create_orders_or_move_stock(client, root, api, cancelling, paid_unfulfilled):
    attempt, _ = cancelling
    stock = Producto.objects.get().stock
    client.force_login(root)
    client.post(attempt_url(attempt, "retry_cancel"))
    client.post(attempt_url(paid_unfulfilled, "resolve"), {"resolution_kind": "FULFILLED_MANUALLY", "note": "a mano"})
    assert not Order.objects.exists() and Producto.objects.get().stock == stock


def test_reconcile_with_several_candidates_chooses_none_and_creates_no_order(client, root, api, adoptable):
    api.orphan_intent(16000, {"payment_attempt": str(adoptable.public_id), "user_id": str(adoptable.user_id)})
    stock = Producto.objects.get().stock
    client.force_login(root)
    client.post(attempt_url(adoptable, "reconcile"))
    adoptable.refresh_from_db()
    assert adoptable.status == Status.RECONCILING and adoptable.stripe_payment_intent_id is None
    assert PaymentIncident.objects.get().kind == Kind.RECONCILE_MULTIPLE_CANDIDATES
    assert not Order.objects.exists() and Producto.objects.get().stock == stock


def test_reconcile_that_finds_a_paid_intent_uses_the_fulfillment_service_once(client, root, api, adoptable):
    api.succeed(api.last_intent["id"])
    stock = Producto.objects.get().stock
    client.force_login(root)
    client.post(attempt_url(adoptable, "reconcile"))
    client.post(attempt_url(adoptable, "reconcile"))  # repetir no duplica
    assert Order.objects.count() == 1 and Producto.objects.get().stock == stock - 2
    adoptable.refresh_from_db()
    assert adoptable.status == Status.COMPLETED


# ---------------------------------------------------------------------------
# Los formularios solo se ofrecen cuando procede (pista de interfaz; el servidor lo vuelve a comprobar)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "status, expected",
    [
        (Status.PAID_UNFULFILLED, {"resolve"}),
        (Status.RECONCILING, {"abandon", "reconcile"}),
        (Status.CANCELLING, {"retry_cancel"}),
        (Status.CANCELLING_SUPERSEDED, {"retry_cancel"}),
        (Status.COMPLETED, set()),
        (Status.PENDING, set()),
    ],
)
def test_the_record_page_offers_only_the_applicable_actions(client, root, status, expected):
    attempt = attempt_in(status)
    client.force_login(root)
    html = page(client.get(f"/admin/pedidos/paymentattempt/{attempt.pk}/change/"))
    offered = set(re.findall(r"/accion/([a-z_]+)/", html))
    assert offered == expected


# ---------------------------------------------------------------------------
# Transacciones: guard de llamadas a Stripe
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        lambda attempt, paid: payment_recovery.advance_cancellation(attempt.pk),
        lambda attempt, paid: payment_recovery.reconcile_attempt(attempt.pk),
        lambda attempt, paid: payment_recovery.discover_and_cancel(attempt.pk),
        lambda attempt, paid: process_payment_succeeded(paid),
    ],
    ids=["advance_cancellation", "reconcile_attempt", "discover_and_cancel", "process_payment_succeeded"],
)
def test_stripe_services_refuse_to_run_inside_an_open_transaction(api, cancelling, call):
    attempt, intent = cancelling
    paid = api.succeed(intent["id"])
    before = snapshot(attempt)
    with override_settings(VETSHOP_ALLOW_GATE_IN_ATOMIC=False):  # las pruebas de SQLite corren dentro de una transacción
        with pytest.raises(RuntimeError, match="no puede ejecutarse dentro de una transacción"):
            call(attempt, paid)
    assert api.calls == [("create", f"vetshop-attempt-{attempt.public_id}")] and snapshot(attempt) == before
    assert not Order.objects.exists()


def test_the_admin_action_hits_the_guard_when_a_transaction_is_open(client, root, api, cancelling):
    attempt, _ = cancelling
    client.force_login(root)
    with override_settings(VETSHOP_ALLOW_GATE_IN_ATOMIC=False):
        with pytest.raises(RuntimeError, match="advance_cancellation"):
            client.post(attempt_url(attempt, "retry_cancel"))
    assert ("cancel", attempt.stripe_payment_intent_id) not in api.calls


# ---------------------------------------------------------------------------
# Las vistas no duplican la lógica de negocio (estructura del código, no cadenas)
# ---------------------------------------------------------------------------

_WRITE_CALLS = {
    "save", "create", "update", "delete", "bulk_create", "bulk_update", "get_or_create", "update_or_create",
    "select_for_update", "atomic",
}
_TRANSACTION_HOOKS = {
    "save_model", "save_related", "save_formset", "delete_model", "delete_queryset", "response_change", "response_add",
}
_FORBIDDEN_IMPORTS = {
    "stripe", "stripe_gateway", "payment_locks", "payment_recovery", "fulfillment", "payment_attempts",
    "notifications", "transaction",
}


def _admin_tree():
    return ast.parse(Path(pedidos.__file__).parent.joinpath("admin.py").read_text(encoding="utf-8"))


def test_admin_has_no_transactional_hooks_no_stripe_and_no_direct_writes():
    tree = _admin_tree()
    methods = {n.name for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for n in c.body if isinstance(n, ast.FunctionDef)}
    assert not methods & _TRANSACTION_HOOKS, "las acciones no deben vivir en hooks transaccionales del admin"
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported |= {a.name for a in node.names} | {(node.module or "").split(".")[-1]}
        elif isinstance(node, ast.Import):
            imported |= {a.name.split(".")[-1] for a in node.names}
    assert not imported & _FORBIDDEN_IMPORTS
    called = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & _WRITE_CALLS, f"el admin escribe directamente: {called & _WRITE_CALLS}"


def test_every_state_changing_handler_delegates_to_exactly_one_service():
    tree = _admin_tree()
    handlers = {}
    for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in {"_resolve", "_abandon", "_retry_cancel", "_reconcile"}):
            handlers[f"{cls.name}.{fn.name}"] = [
                ast.unparse(c.func) for c in ast.walk(fn) if isinstance(c, ast.Call) and ast.unparse(c.func).startswith("resolution.")
            ]
    assert handlers == {
        "PaymentAttemptAdmin._resolve": ["resolution.resolve_paid_attempt"],
        "PaymentAttemptAdmin._abandon": ["resolution.declare_abandoned"],
        "PaymentAttemptAdmin._retry_cancel": ["resolution.retry_cancellation"],
        "PaymentAttemptAdmin._reconcile": ["resolution.reconcile"],
        "PaymentIncidentAdmin._resolve": ["resolution.resolve_incident_manually"],
    }
    action_view = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "action_view")
    assert [ast.unparse(c.func) for c in ast.walk(action_view) if isinstance(c, ast.Call) and "resolution" in ast.unparse(c.func)] == []


def test_the_standard_change_form_is_read_only_for_everyone(client, root, reconciling, staff):
    for account in (root, staff):
        client.force_login(account)
        response = client.post(f"/admin/pedidos/paymentattempt/{reconciling.pk}/change/", {"note": "x"})
        assert response.status_code == 403
    reconciling.refresh_from_db()
    assert reconciling.status == Status.RECONCILING
