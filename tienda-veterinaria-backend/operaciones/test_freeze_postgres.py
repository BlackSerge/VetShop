"""
B0 (Fase 3): concurrencia real de la congelación en PostgreSQL.

Solo se ejecuta con la excepción estricta de conftest.py:
    VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 VETSHOP_CONCURRENCY_DB_URL=... \
    pytest --ds=backend.settings.pg_concurrency -m postgres

Cada hilo usa su propia conexión (Django las aísla por hilo) y la cierra al terminar.
Solo se sustituye la llamada externa a Stripe.
"""

import threading
import time
from decimal import Decimal

import psycopg2
import pytest
import stripe
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from carrito.models import Cart, CartItem
from operaciones.freeze import (
    ADVISORY_LOCK_KEY,
    FreezeService,
    State,
    advisory_lock_holders,
    current_backend_pid,
    read_state,
    release_advisory_locks_after_request,
)
from pedidos.models import ExternalPaymentCall
from productos.models import Categoria, Producto
from productos.serializers import ProductoCreateUpdateSerializer

pytestmark = [pytest.mark.postgres, pytest.mark.django_db(transaction=True)]

User = get_user_model()
PAYMENT_URL = "/api/pedidos/create-payment-intent/"


class Intent:
    def __init__(self, n):
        self.id = f"pi_pg_{n}"
        self.client_secret = f"pi_pg_{n}_secret_fake"


@pytest.fixture
def product():
    cat = Categoria.objects.create(nombre="Cat PG", slug="cat-pg")
    return Producto.objects.create(nombre="Pienso PG", precio=Decimal("10.00"), stock=1000, categoria=cat, sku="PG-1")


def make_buyer(product, n):
    user = User.objects.create_user(username=f"pg_buyer_{n}", email=f"pg_buyer_{n}@example.invalid", password="Buyer#Pass123")
    cart = Cart.objects.create(user=user)
    CartItem.objects.create(cart=cart, product=product, quantity=1, price=product.precio)
    return user, cart


def pay(user, cart):
    client = APIClient()
    client.force_authenticate(user=user)
    return client.post(PAYMENT_URL, {"cart_id": cart.id}, format="json")


def in_thread(fn, results, key):
    def run():
        try:
            results[key] = fn()
        except BaseException as exc:  # noqa: BLE001 - se inspecciona en el test
            results[key] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def granted_holders():
    return [h for h in (advisory_lock_holders() or []) if h["granted"]]


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


# F10 ------------------------------------------------------------------------


def test_f10_drain_waits_for_in_flight_stripe_call(monkeypatch, product):
    buyer_a, buyer_c = make_buyer(product, "a"), make_buyer(product, "c")
    started, release = threading.Event(), threading.Event()
    calls = []

    def fake_create(**kwargs):
        calls.append(kwargs)
        started.set()
        assert release.wait(15)
        return Intent(len(calls))

    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", fake_create)
    results = {}
    thread = in_thread(lambda: pay(*buyer_a).status_code, results, "a")
    assert started.wait(10)

    FreezeService.begin(reason="F10")
    assert read_state() == State.DRAINING

    # Petición nueva durante DRAINING: 503 y Stripe no se llama.
    assert pay(*buyer_c).status_code == 503
    assert len(calls) == 1

    # La llamada de A sigue en curso: no se puede declarar FROZEN.
    result = FreezeService.complete(timeout=1)
    assert not result.frozen and read_state() == State.DRAINING
    assert any(h["mode"] == "ShareLock" for h in result.holders if h["granted"])

    release.set()
    thread.join(15)
    assert results["a"] == 200
    assert FreezeService.complete(timeout=5).frozen
    assert read_state() == State.FROZEN
    assert not ExternalPaymentCall.objects.filter(outcome=ExternalPaymentCall.Outcome.IN_FLIGHT).exists()


# F11 ------------------------------------------------------------------------


def test_f11_process_death_releases_lock_and_leaves_orphan_ticket(product, django_user_model):
    staff = django_user_model.objects.create_superuser(username="pg_root", email="pg_root@example.invalid", password="Root#Pass1234")
    # Un "proceso" independiente toma el cerrojo compartido y registra su ticket.
    dying = psycopg2.connect(**connection.get_connection_params())
    dying.autocommit = True
    with dying.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock_shared(%s)", [ADVISORY_LOCK_KEY])
        assert cur.fetchone()[0]
        cur.execute("SELECT pg_backend_pid()")
        dying_pid = cur.fetchone()[0]
    ticket = ExternalPaymentCall.objects.create(
        kind=ExternalPaymentCall.Kind.PAYMENT_INTENT_CREATE, db_backend_pid=dying_pid
    )

    FreezeService.begin(reason="F11")
    assert not FreezeService.complete(timeout=1).frozen

    client = APIClient()
    client.force_authenticate(user=staff)
    status = client.get("/api/ops/status/").json()
    assert status["advisory_lock"]["granted_shared"] == 1
    assert status["external_payment_calls"]["orphaned_ids"] == []

    dying.close()  # muerte del proceso: PostgreSQL libera su sesión y su cerrojo
    assert wait_until(lambda: not granted_holders())

    status = client.get("/api/ops/status/").json()
    assert status["external_payment_calls"]["orphaned_ids"] == [ticket.id]
    assert FreezeService.complete(timeout=5).frozen
    ticket.refresh_from_db()
    assert ticket.outcome == ExternalPaymentCall.Outcome.IN_FLIGHT  # sigue indeterminado


# F12 ------------------------------------------------------------------------


def test_f12_activation_dies_in_draining_and_is_resumable(monkeypatch, product):
    buyer = make_buyer(product, "f12")
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", lambda **kw: Intent(1))
    FreezeService.begin(reason="F12")
    # El proceso que activaba muere aquí: el estado sigue en DRAINING y bloquea lo nuevo.
    assert read_state() == State.DRAINING
    assert pay(*buyer).status_code == 503
    assert FreezeService.complete(timeout=5).frozen
    assert FreezeService.complete(timeout=1).frozen  # idempotente


# F13 ------------------------------------------------------------------------


def test_f13_local_write_in_progress_completes_before_freeze(monkeypatch, product, django_user_model):
    staff = django_user_model.objects.create_superuser(username="pg_root13", email="pg_root13@example.invalid", password="Root#Pass1234")
    in_write, release = threading.Event(), threading.Event()
    original_update = ProductoCreateUpdateSerializer.update

    def slow_update(self, instance, validated_data):
        in_write.set()
        assert release.wait(15)
        return original_update(self, instance, validated_data)

    monkeypatch.setattr(ProductoCreateUpdateSerializer, "update", slow_update)

    def patch_product(name):
        client = APIClient()
        client.force_authenticate(user=staff)
        return client.patch(f"/api/productos/admin/items/{product.slug}/", {"nombre": name}, format="json").status_code

    results = {}
    writer = in_thread(lambda: patch_product("Escrito antes de congelar"), results, "write")
    assert in_write.wait(10)

    freezer = in_thread(lambda: FreezeService.begin(reason="F13").state, results, "begin")
    time.sleep(0.7)
    # begin() espera: la escritura tiene la fila con FOR SHARE.
    assert "begin" not in results
    assert read_state() == State.OFF

    release.set()
    writer.join(15)
    freezer.join(15)
    assert results["write"] == 200
    assert results["begin"] == State.DRAINING
    product.refresh_from_db()
    assert product.nombre == "Escrito antes de congelar"

    monkeypatch.setattr(ProductoCreateUpdateSerializer, "update", original_update)
    assert patch_product("Después de congelar") == 503
    product.refresh_from_db()
    assert product.nombre == "Escrito antes de congelar"


# F14 ------------------------------------------------------------------------


def test_f14_payment_attempt_waits_when_exclusive_is_briefly_held(monkeypatch, product):
    """Mientras complete() tiene el exclusivo, una petición nueva espera y luego ve FROZEN."""
    buyer = make_buyer(product, "f14")
    calls = []
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", lambda **kw: calls.append(kw) or Intent(1))
    FreezeService.begin(reason="F14")
    assert FreezeService.complete(timeout=5).frozen
    assert pay(*buyer).status_code == 503
    assert calls == []


# F15 ------------------------------------------------------------------------


def test_f15_no_advisory_lock_survives_requests_with_persistent_connections(monkeypatch, product):
    buyer = make_buyer(product, "f15")
    monkeypatch.setattr(
        "pedidos.services.stripe.PaymentIntent.create",
        lambda **kw: (_ for _ in ()).throw(stripe.APIConnectionError("timeout")),
    )
    pid_before = current_backend_pid()
    assert pay(*buyer).status_code == 403
    assert not granted_holders()

    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", lambda **kw: Intent(2))
    assert pay(*buyer).status_code == 200
    assert not granted_holders()
    assert current_backend_pid() == pid_before  # la conexión persistente se reutiliza

    # Una ruta de código que olvidara liberar el cerrojo: la red de seguridad lo libera.
    with connection.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock_shared(%s)", [ADVISORY_LOCK_KEY])
    assert len(granted_holders()) == 1
    release_advisory_locks_after_request()
    assert not granted_holders()


# M9 -------------------------------------------------------------------------


def test_m9_many_payments_and_freeze_activation(monkeypatch, product):
    buyers = [make_buyer(product, f"m9_{i}") for i in range(10)]
    lock = threading.Lock()
    windows = []

    def fake_create(**kwargs):
        start = timezone.now()
        time.sleep(0.3)
        with lock:
            windows.append((start, timezone.now()))
            n = len(windows)
        return Intent(n)

    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", fake_create)
    barrier = threading.Barrier(11)
    results = {}

    def worker(buyer):
        barrier.wait(10)
        return pay(*buyer).status_code

    threads = [in_thread(lambda b=b: worker(b), results, i) for i, b in enumerate(buyers)]
    barrier.wait(10)
    time.sleep(0.15)
    FreezeService.begin(reason="M9")
    result = FreezeService.complete(timeout=20)
    for t in threads:
        t.join(20)

    assert result.frozen
    codes = [results[i] for i in range(10)]
    assert all(code in (200, 503) for code in codes), codes
    assert codes.count(200) == len(windows)
    drained_at = FreezeService.get().drained_at
    # FROZEN solo se alcanzó cuando todas las llamadas iniciadas habían terminado.
    assert all(end <= drained_at for _, end in windows)
    assert not ExternalPaymentCall.objects.filter(outcome=ExternalPaymentCall.Outcome.IN_FLIGHT).exists()
    assert ExternalPaymentCall.objects.filter(outcome=ExternalPaymentCall.Outcome.SUCCEEDED).count() == len(windows)

    # Tras FROZEN, ninguna petición más llega a Stripe.
    before = len(windows)
    assert pay(*buyers[0]).status_code == 503
    assert len(windows) == before
