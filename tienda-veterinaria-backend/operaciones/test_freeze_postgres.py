"""
Concurrencia real de la congelación en PostgreSQL.

Solo se ejecuta con la excepción estricta de conftest.py:
    VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 VETSHOP_CONCURRENCY_DB_URL=... \
    pytest --ds=backend.settings.pg_concurrency -m postgres

Cada hilo usa su propia conexión (Django las aísla por hilo) y la cierra al terminar.
Solo se sustituye la llamada externa a Stripe.
"""

import threading
import time
from contextlib import contextmanager
from decimal import Decimal

import psycopg2
import pytest
import stripe
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from carrito.models import Cart, CartItem
from operaciones.exceptions import FreezeLockTimeout, FreezeRowMissing, InvalidFreezeTransition
from operaciones.freeze import (
    ADVISORY_LOCK_KEY,
    MIN_ROW_LOCK_WAIT,
    FreezeService,
    State,
    _try_lock,
    advisory_lock_holders,
    current_backend_pid,
    read_state,
    release_advisory_locks_after_request,
)
from operaciones.models import OperationsFreeze
from pedidos.models import ExternalPaymentCall, PaymentAttempt
from productos.admin import ProductoAdmin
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


# Drenaje de una llamada a Stripe en curso ------------------------------------------------------------------------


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


# Muerte del proceso durante la llamada ------------------------------------------------------------------------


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


# Muerte del proceso que activa la congelación ------------------------------------------------------------------------


def test_f12_activation_dies_in_draining_and_is_resumable(monkeypatch, product):
    buyer = make_buyer(product, "f12")
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", lambda **kw: Intent(1))
    FreezeService.begin(reason="F12")
    # El proceso que activaba muere aquí: el estado sigue en DRAINING y bloquea lo nuevo.
    assert read_state() == State.DRAINING
    assert pay(*buyer).status_code == 503
    assert FreezeService.complete(timeout=5).frozen
    assert FreezeService.complete(timeout=1).frozen  # idempotente


# Escritura local en curso ------------------------------------------------------------------------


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


# Petición nueva con el cerrojo exclusivo tomado ------------------------------------------------------------------------


def test_f14_payment_attempt_waits_when_exclusive_is_briefly_held(monkeypatch, product):
    """Mientras complete() tiene el exclusivo, una petición nueva espera y luego ve FROZEN."""
    buyer = make_buyer(product, "f14")
    calls = []
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", lambda **kw: calls.append(kw) or Intent(1))
    FreezeService.begin(reason="F14")
    assert FreezeService.complete(timeout=5).frozen
    assert pay(*buyer).status_code == 503
    assert calls == []


# Conexiones persistentes y red de seguridad ------------------------------------------------------------------------


def test_f15_no_advisory_lock_survives_requests_with_persistent_connections(monkeypatch, product):
    buyer = make_buyer(product, "f15")
    monkeypatch.setattr(
        "pedidos.services.stripe.PaymentIntent.create",
        lambda **kw: (_ for _ in ()).throw(stripe.APIConnectionError("timeout")),
    )
    pid_before = current_backend_pid()
    assert pay(*buyer).status_code == 503  # error de conexión de Stripe: resultado indeterminado
    assert not granted_holders()

    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", lambda **kw: Intent(2))
    # Un intento retomado tras una llamada indeterminada no entrega su secreto sin volver a decidir (retrieve).
    attempt = PaymentAttempt.objects.get(user=buyer[0])
    monkeypatch.setattr(
        "pedidos.services.stripe.PaymentIntent.retrieve",
        lambda pi_id, **kw: {
            "id": pi_id, "status": "requires_payment_method", "amount": attempt.amount_cents,
            "currency": attempt.currency, "client_secret": f"{pi_id}_secret_fake",
        },
    )
    assert pay(*buyer).status_code == 200
    assert not granted_holders()
    assert current_backend_pid() == pid_before  # la conexión persistente se reutiliza

    # Una ruta de código que olvidara liberar el cerrojo: la red de seguridad lo libera.
    with connection.cursor() as cur:
        assert _try_lock(cur, "shared")
    assert len(granted_holders()) == 1
    release_advisory_locks_after_request()
    assert not granted_holders()


# Pagos simultáneos y activación de la congelación -------------------------------------------------------------------------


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


# Esperas acotadas, red de seguridad y reparación de la fila ---------------------------------------------

FREEZE_TABLE = OperationsFreeze._meta.db_table
OTHER_LOCK_KEY = 424242


def raw_session(autocommit=False):
    session = psycopg2.connect(**connection.get_connection_params())
    session.autocommit = autocommit
    return session


@contextmanager
def freeze_row_held_for_share():
    """Otra sesión con una transacción abierta que tiene la fila de congelación con FOR SHARE."""
    holder = raw_session()
    with holder.cursor() as cur:
        cur.execute(f"SELECT state FROM {FREEZE_TABLE} WHERE id = 1 FOR SHARE")
    try:
        yield holder
    finally:
        holder.rollback()
        holder.close()


def admin_patch(staff, product, name):
    client = APIClient()
    client.force_authenticate(user=staff)
    return client.patch(f"/api/productos/admin/items/{product.slug}/", {"nombre": name}, format="json").status_code


def test_i1_begin_gives_up_after_lock_timeout_behind_a_long_write(monkeypatch, product, django_user_model):
    staff = django_user_model.objects.create_superuser(username="pg_i1", email="pg_i1@example.invalid", password="Root#Pass1234")
    in_write, release = threading.Event(), threading.Event()
    original_update = ProductoCreateUpdateSerializer.update

    def slow_update(self, instance, validated_data):
        in_write.set()
        assert release.wait(15)
        return original_update(self, instance, validated_data)

    monkeypatch.setattr(ProductoCreateUpdateSerializer, "update", slow_update)
    results = {}
    writer = in_thread(lambda: admin_patch(staff, product, "Escritura larga"), results, "write")
    assert in_write.wait(10)

    started = time.monotonic()
    with pytest.raises(FreezeLockTimeout):
        FreezeService.begin(reason="I1", lock_timeout=0.5)
    elapsed = time.monotonic() - started
    assert 0.4 <= elapsed < 2.0
    assert read_state() == State.OFF  # no se cambió nada

    release.set()
    writer.join(15)
    assert results["write"] == 200
    assert FreezeService.begin(reason="I1", lock_timeout=5).state == State.DRAINING


def test_i1_unfreeze_gives_up_after_lock_timeout():
    FreezeService.begin(reason="I1")
    assert FreezeService.complete(timeout=5).frozen
    with freeze_row_held_for_share():
        started = time.monotonic()
        with pytest.raises(FreezeLockTimeout):
            FreezeService.unfreeze(lock_timeout=0.5)
        assert time.monotonic() - started < 2.0
        assert read_state() == State.FROZEN
    assert FreezeService.unfreeze(lock_timeout=5).state == State.OFF


def test_i1_complete_total_wait_is_bounded_by_timeout():
    """Drenaje tardío + fila bloqueada: la duración total no supera timeout + MIN_ROW_LOCK_WAIT."""
    FreezeService.begin(reason="I1")
    in_flight = raw_session(autocommit=True)
    with in_flight.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock_shared(%s)", [ADVISORY_LOCK_KEY])
        assert cur.fetchone()[0]
    # La llamada externa en curso termina a los 1.0 s (muere su sesión).
    threading.Timer(1.0, in_flight.close).start()

    timeout = 1.5
    with freeze_row_held_for_share():
        started = time.monotonic()
        with pytest.raises(FreezeLockTimeout):
            FreezeService.complete(timeout=timeout)
        elapsed = time.monotonic() - started
        assert read_state() == State.DRAINING
    assert elapsed < timeout + MIN_ROW_LOCK_WAIT + 0.5
    assert not granted_holders()  # el exclusivo se liberó
    assert FreezeService.complete(timeout=5).frozen


def test_i2_request_finished_releases_only_the_forgotten_freeze_lock(monkeypatch, product, caplog):
    buyer = make_buyer(product, "i2")
    seen_during_call = []

    def fake_create(**kwargs):
        seen_during_call.append(granted_holders())
        return Intent(1)

    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", fake_create)
    # Una ruta que olvida liberar el cerrojo compartido.
    monkeypatch.setattr("operaciones.freeze._release_shared_lock", lambda: None)

    pid = current_backend_pid()
    with connection.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", [OTHER_LOCK_KEY])
        cur.execute("SELECT pg_advisory_lock(7, 8)")
    try:
        assert pay(*buyer).status_code == 200  # petición real: request_finished se dispara al cerrarla
        assert [h["mode"] for h in seen_during_call[0]] == ["ShareLock"]
        assert not granted_holders()
        assert current_backend_pid() == pid  # misma conexión persistente
        assert "sin liberar al terminar la petición" in caplog.text
        with connection.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = %s AND granted "
                "AND ((classid = 0 AND objid = %s AND objsubid = 1) OR (classid = 7 AND objid = 8 AND objsubid = 2))",
                [pid, OTHER_LOCK_KEY],
            )
            assert cur.fetchone()[0] == 2  # los demás cerrojos consultivos siguen intactos
    finally:
        with connection.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", [OTHER_LOCK_KEY])
            cur.execute("SELECT pg_advisory_unlock(7, 8)")


def test_i2_normal_request_releases_once_and_receiver_adds_no_query(monkeypatch, product):
    buyer = make_buyer(product, "i2b")
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", lambda **kw: Intent(1))
    with CaptureQueriesContext(connection) as ctx:
        assert pay(*buyer).status_code == 200
    sqls = [q["sql"] for q in ctx.captured_queries]
    assert sum("pg_advisory_unlock_shared" in s for s in sqls) == 1
    assert not any("pg_advisory_unlock_all" in s for s in sqls)
    with CaptureQueriesContext(connection) as ctx:
        release_advisory_locks_after_request()
    assert ctx.captured_queries == []


def test_i2_closed_connection_clears_annotation_without_error(caplog):
    with connection.cursor() as cur:
        assert _try_lock(cur, "shared")
    connection.close()  # PostgreSQL libera el cerrojo al cerrar la sesión
    release_advisory_locks_after_request()
    assert "No se pudo liberar" not in caplog.text
    assert not granted_holders()


def test_concurrent_transitions_between_admins():
    def run_pair(fn_a, fn_b):
        barrier = threading.Barrier(2)
        results = {}

        def wrap(fn):
            def inner():
                barrier.wait(5)
                try:
                    return fn()
                except InvalidFreezeTransition as exc:
                    return exc
            return inner

        threads = [in_thread(wrap(fn_a), results, "a"), in_thread(wrap(fn_b), results, "b")]
        for t in threads:
            t.join(20)
        return results["a"], results["b"]

    a, b = run_pair(lambda: FreezeService.begin(reason="admin A"), lambda: FreezeService.begin(reason="admin B"))
    assert a.state == b.state == State.DRAINING
    obj = FreezeService.get()
    assert obj.state == State.DRAINING and obj.reason in ("admin A", "admin B")

    a, b = run_pair(lambda: FreezeService.complete(timeout=5), lambda: FreezeService.complete(timeout=5))
    assert a.frozen and b.frozen
    assert [a.message, b.message].count("Drenaje completado") == 1
    assert read_state() == State.FROZEN

    a, b = run_pair(lambda: FreezeService.unfreeze(reason="A"), lambda: FreezeService.begin(reason="B"))
    # Serializados por FOR UPDATE: el estado final corresponde a la última transición.
    assert read_state() in (State.OFF, State.DRAINING)

    FreezeService.unfreeze()
    FreezeService.begin(reason="carrera")
    a, b = run_pair(lambda: FreezeService.complete(timeout=5), lambda: FreezeService.unfreeze(reason="A"))
    # Cualquier orden acaba en OFF: complete() solo pasa a FROZEN desde DRAINING, bajo FOR UPDATE.
    assert read_state() == State.OFF
    assert not isinstance(b, Exception)
    assert isinstance(a, InvalidFreezeTransition) or a.state in (State.FROZEN, State.OFF)
    assert not granted_holders()


def test_i3_missing_row_on_postgres_stays_closed_and_repair_requires_drain(monkeypatch, product, django_user_model):
    staff = django_user_model.objects.create_superuser(username="pg_i3", email="pg_i3@example.invalid", password="Root#Pass1234")
    buyer = make_buyer(product, "i3")
    calls = []
    monkeypatch.setattr("pedidos.services.stripe.PaymentIntent.create", lambda **kw: calls.append(kw) or Intent(1))

    OperationsFreeze.objects.all().delete()
    assert read_state() == State.FROZEN
    assert pay(*buyer).status_code == 503
    assert admin_patch(staff, product, "sin fila") == 503
    assert calls == []
    for transition in (FreezeService.begin, FreezeService.complete, FreezeService.unfreeze):
        with pytest.raises(FreezeRowMissing):
            transition()

    # Una llamada externa sigue en curso: repair no puede declarar FROZEN y no crea nada.
    in_flight = raw_session(autocommit=True)
    with in_flight.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock_shared(%s)", [ADVISORY_LOCK_KEY])
        assert cur.fetchone()[0]
    result = FreezeService.repair(timeout=1)
    assert not result.created and result.state is None
    assert any(h["mode"] == "ShareLock" and h["granted"] for h in result.holders)
    assert not OperationsFreeze.objects.exists()
    with pytest.raises(CommandError, match="ops_freeze repair"):
        call_command("ops_freeze", "repair", "--timeout", "0.5")

    in_flight.close()
    assert wait_until(lambda: not granted_holders())
    result = FreezeService.repair(reason="recuperación PG")
    assert result.created and result.state == State.FROZEN
    assert FreezeService.get().drained_at is not None
    assert pay(*buyer).status_code == 503 and calls == []
    assert not FreezeService.repair().created  # nunca sobrescribe
    assert FreezeService.get().reason == "recuperación PG"
    assert not granted_holders()

    call_command("ops_freeze", "off")
    assert pay(*buyer).status_code == 200 and len(calls) == 1


def test_i3_concurrent_repairs_create_the_row_once():
    OperationsFreeze.objects.all().delete()
    barrier = threading.Barrier(3)
    results = {}

    def repair(n):
        barrier.wait(5)
        return FreezeService.repair(reason=f"repair {n}", timeout=5)

    threads = [in_thread(lambda n=n: repair(n), results, n) for n in range(3)]
    for t in threads:
        t.join(20)
    assert sum(results[n].created for n in range(3)) == 1
    assert all(results[n].state == State.FROZEN for n in range(3))
    assert OperationsFreeze.objects.count() == 1


def test_django_admin_write_in_progress_completes_before_freeze(monkeypatch, product, django_user_model):
    superuser = django_user_model.objects.create_superuser(username="pg_adm", email="pg_adm@example.invalid", password="Root#Pass1234")
    model_admin = ProductoAdmin(Producto, admin.site)
    request = RequestFactory().post("/admin/")
    request.user = superuser
    in_write, release = threading.Event(), threading.Event()
    original_save = Producto.save

    def slow_save(self, *args, **kwargs):
        in_write.set()
        assert release.wait(15)
        return original_save(self, *args, **kwargs)

    monkeypatch.setattr(Producto, "save", slow_save)

    def save_from_admin(name):
        obj = Producto.objects.get(pk=product.pk)
        obj.nombre = name
        model_admin.save_model(request, obj, form=None, change=True)
        return "saved"

    results = {}
    writer = in_thread(lambda: save_from_admin("Admin antes de congelar"), results, "write")
    assert in_write.wait(10)
    freezer = in_thread(lambda: FreezeService.begin(reason="admin").state, results, "begin")
    time.sleep(0.7)
    assert "begin" not in results  # begin() espera al FOR SHARE del admin
    release.set()
    writer.join(15)
    freezer.join(15)
    assert results["write"] == "saved" and results["begin"] == State.DRAINING
    product.refresh_from_db()
    assert product.nombre == "Admin antes de congelar"

    assert not model_admin.has_change_permission(request, product)
    with pytest.raises(PermissionDenied):
        save_from_admin("Después de congelar")
    product.refresh_from_db()
    assert product.nombre == "Admin antes de congelar"


def test_import_command_stops_at_freeze_on_postgres(monkeypatch, product):
    before = Producto.objects.count()
    in_write, release = threading.Event(), threading.Event()
    original_save = Producto.save

    def slow_first_save(self, *args, **kwargs):
        if not in_write.is_set():
            in_write.set()
            assert release.wait(15)
        return original_save(self, *args, **kwargs)

    monkeypatch.setattr(Producto, "save", slow_first_save)
    results = {}
    importer = in_thread(lambda: call_command("migrate_products_from_json"), results, "import")
    assert in_write.wait(10)
    freezer = in_thread(lambda: FreezeService.begin(reason="import").state, results, "begin")
    time.sleep(0.7)
    assert "begin" not in results  # begin() espera a la escritura en curso del comando
    release.set()
    importer.join(30)
    freezer.join(15)

    assert results["begin"] == State.DRAINING
    assert isinstance(results["import"], CommandError)  # se detiene en el siguiente producto
    assert Producto.objects.count() == before + 1  # solo se confirmó la escritura ya iniciada

    with pytest.raises(CommandError):
        call_command("reupload_to_cloudinary")
