"""Comando run_maintenance (SQLite): orquesta funciones ya probadas frente a carreras; aquí se prueba la selección."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from pedidos import notifications, payment_recovery
from pedidos.models import PaymentAttempt
from pedidos.test_fulfillment import api  # noqa: F401
from pedidos.test_support import fill_cart, make_product, make_user
from pedidos.test_payments_postgres import pay

pytestmark = pytest.mark.django_db

Status = PaymentAttempt.Status
OLD = timezone.now() - timedelta(minutes=30)


def run(*args):
    out = StringIO()
    call_command("run_maintenance", *args, stdout=out, stderr=StringIO())
    return out.getvalue()


def attempt_for(api, name, **fields):
    user = make_user(name)
    fill_cart(user, (make_product(f"P-{name}", price="10.00", stock=10, sku=f"SKU-{name}"), 1))
    assert pay(user).status_code == 200
    attempt = PaymentAttempt.objects.get(user=user)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(**fields)
    attempt.refresh_from_db()
    return attempt


def test_an_old_cancellation_is_confirmed_with_stripe(api):
    attempt = attempt_for(api, "c1", status=Status.CANCELLING, updated_at=OLD)
    output = run()
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLED and ("cancel", attempt.stripe_payment_intent_id) in api.calls
    assert "Cancelaciones: cancelled=1" in output


def test_a_recent_attempt_is_left_to_the_request_in_progress(api):
    attempt = attempt_for(api, "c2", status=Status.CANCELLING, updated_at=timezone.now())
    run()
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLING and ("cancel", attempt.stripe_payment_intent_id) not in api.calls


def test_a_reconciling_attempt_adopts_its_payment_intent(api):
    attempt = attempt_for(api, "r1", status=Status.RECONCILING, reconciling_since=OLD, stripe_payment_intent_id=None)
    run()
    attempt.refresh_from_db()
    assert attempt.status == Status.PENDING and attempt.stripe_payment_intent_id
    assert any(call[0] == "list" for call in api.calls)


def test_a_reconciling_attempt_inside_the_margin_is_not_touched(api):
    attempt_for(api, "r2", status=Status.RECONCILING, reconciling_since=timezone.now(), stripe_payment_intent_id=None)
    run()
    assert not any(call[0] == "list" for call in api.calls)


def test_an_abandoned_attempt_awaiting_discovery_is_searched(api, monkeypatch):
    attempt = attempt_for(api, "a1", status=Status.ABANDONED, cancel_on_discovery=True, updated_at=OLD,
                          may_fulfill=False, stripe_payment_intent_id=None)
    seen = []
    monkeypatch.setattr(payment_recovery, "discover_and_cancel", lambda pk: seen.append(pk) or "ABANDONED")
    run()
    assert seen == [attempt.pk]


def test_the_limit_bounds_each_kind(api, monkeypatch):
    for name in ("l1", "l2", "l3"):
        attempt_for(api, name, status=Status.CANCELLING, updated_at=OLD)
    seen = []
    monkeypatch.setattr(payment_recovery, "advance_cancellation", lambda pk: seen.append(pk) or "cancelled")
    run("--limit", "2")
    assert len(seen) == 2 and seen == sorted(seen)


def test_an_unexpected_error_does_not_stop_the_rest_and_fails_the_run(api, monkeypatch):
    first = attempt_for(api, "e1", status=Status.CANCELLING, updated_at=OLD)
    second = attempt_for(api, "e2", status=Status.CANCELLING, updated_at=OLD)
    real = payment_recovery.advance_cancellation
    outbox = []
    monkeypatch.setattr(notifications, "process_outbox", lambda limit: outbox.append(limit) or notifications.OutboxResult())

    def flaky(pk):
        if pk == first.pk:
            raise RuntimeError("boom")
        return real(pk)

    monkeypatch.setattr(payment_recovery, "advance_cancellation", flaky)
    with pytest.raises(CommandError, match="1 intento"):
        run()
    second.refresh_from_db()
    assert second.status == Status.CANCELLED and outbox  # siguió con el resto y con la Outbox


def test_the_outbox_is_processed_and_expired_tokens_are_flushed(api, monkeypatch):
    user = make_user("tok")
    now = timezone.now()
    OutstandingToken.objects.create(user=user, jti="old", token="t1", created_at=now - timedelta(days=3),
                                    expires_at=now - timedelta(days=1))
    OutstandingToken.objects.create(user=user, jti="new", token="t2", created_at=now, expires_at=now + timedelta(days=1))
    calls = []
    monkeypatch.setattr(notifications, "process_outbox", lambda limit: calls.append(limit) or notifications.OutboxResult())
    output = run()
    assert calls == [notifications.DEFAULT_BATCH_SIZE] and "Outbox:" in output
    assert list(OutstandingToken.objects.values_list("jti", flat=True)) == ["new"]


def test_invalid_arguments_are_rejected():
    with pytest.raises(CommandError):
        run("--limit", "0")
    with pytest.raises(CommandError):
        run("--min-age", "-1")
