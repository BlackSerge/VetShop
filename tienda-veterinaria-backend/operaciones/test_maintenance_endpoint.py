"""Disparador externo del mantenimiento (api/ops/maintenance/): token propio, sin revelar que existe."""

import time
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from pedidos import maintenance, notifications, payment_recovery
from pedidos.models import PaymentAttempt
from pedidos.test_fulfillment import api  # noqa: F401
from pedidos.test_maintenance import attempt_for
from pedidos.test_support import api_client, make_user

pytestmark = pytest.mark.django_db

URL = "/api/ops/maintenance/"
TOKEN = "t" * 40
Status = PaymentAttempt.Status


@pytest.fixture(autouse=True)
def configured(settings):
    settings.MAINTENANCE_TOKEN = TOKEN
    cache.clear()  # contadores de los límites de peticiones


def post(token=TOKEN, client=None):
    headers = {"HTTP_X_MAINTENANCE_TOKEN": token} if token is not None else {}
    return (client or APIClient()).post(URL, **headers)


def test_the_right_token_runs_the_maintenance(api):
    attempt = attempt_for(api, "ep1", status=Status.CANCELLING, updated_at=timezone.now() - timedelta(minutes=30))
    response = post()
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    body = response.json()
    assert body["steps"]["cancelaciones"] == {"cancelled": 1} and body["errors"] == 0
    attempt.refresh_from_db()
    assert attempt.status == Status.CANCELLED


@pytest.mark.parametrize("token", [None, "", "x" * 40, TOKEN[:-1]])
def test_a_missing_or_wrong_token_is_a_404_and_runs_nothing(monkeypatch, token):
    ran = []
    monkeypatch.setattr(maintenance, "run", lambda **kw: ran.append(kw))
    assert post(token).status_code == 404 and ran == []


@pytest.mark.parametrize("configured_token", ["", "corto"])
def test_without_a_long_enough_token_configured_the_endpoint_is_disabled(settings, monkeypatch, configured_token):
    settings.MAINTENANCE_TOKEN = configured_token
    ran = []
    monkeypatch.setattr(maintenance, "run", lambda **kw: ran.append(kw))
    assert post(configured_token).status_code == 404 and ran == []


def test_a_logged_in_staff_user_without_the_token_gets_nothing(monkeypatch):
    staff = make_user("ep_staff")
    staff.is_staff = staff.is_superuser = True
    staff.save()
    ran = []
    monkeypatch.setattr(maintenance, "run", lambda **kw: ran.append(kw))
    assert post(None, api_client(staff)).status_code == 404 and ran == []


def test_get_is_not_allowed():
    assert APIClient().get(URL, HTTP_X_MAINTENANCE_TOKEN=TOKEN).status_code == 405


def test_a_wrong_token_never_uses_up_the_quota(monkeypatch):
    monkeypatch.setattr(maintenance, "run", lambda **kw: maintenance.MaintenanceReport())
    assert {post("x" * 40).status_code for _ in range(20)} == {404}
    assert post().status_code == 200


def test_valid_calls_are_limited_with_one_global_quota(monkeypatch):
    monkeypatch.setattr(maintenance, "run", lambda **kw: maintenance.MaintenanceReport())
    codes = [post(client=APIClient(REMOTE_ADDR=f"10.0.0.{i}")).status_code for i in range(13)]
    assert codes[:12] == [200] * 12 and codes[12] == 429


def test_the_web_run_uses_small_limits_and_a_time_budget(monkeypatch):
    seen = {}

    def fake_run(**kwargs):
        seen.update(kwargs)
        return maintenance.MaintenanceReport()

    monkeypatch.setattr(maintenance, "run", fake_run)
    before = time.monotonic()
    post()
    assert seen["limit"] == 3 and seen["outbox_limit"] == 2
    assert before < seen["deadline"] <= time.monotonic() + 10


def test_an_error_in_an_attempt_makes_the_response_fail(api, monkeypatch):
    attempt_for(api, "ep2", status=Status.CANCELLING, updated_at=timezone.now() - timedelta(minutes=30))

    def boom(pk):
        raise RuntimeError("boom")

    monkeypatch.setattr(payment_recovery, "advance_cancellation", boom)
    response = post()
    assert response.status_code == 500 and response.json()["errors"] == 1


def test_no_new_work_starts_once_the_time_budget_is_spent(api, monkeypatch):
    attempt_for(api, "ep3", status=Status.CANCELLING, updated_at=timezone.now() - timedelta(minutes=30))
    seen, outbox = [], []
    monkeypatch.setattr(payment_recovery, "advance_cancellation", lambda pk: seen.append(pk) or "cancelled")
    monkeypatch.setattr(notifications, "process_outbox", lambda limit: outbox.append(limit))
    report = maintenance.run(deadline=time.monotonic() - 1)
    assert seen == [] and outbox == [] and report.out_of_time


def test_the_outbox_is_skipped_when_too_little_time_is_left(monkeypatch):
    outbox = []
    monkeypatch.setattr(notifications, "process_outbox", lambda limit: outbox.append(limit))
    report = maintenance.run(deadline=time.monotonic() + 3)
    assert outbox == [] and report.out_of_time
    report = maintenance.run(deadline=time.monotonic() + 30)
    assert len(outbox) == 1 and not report.out_of_time
