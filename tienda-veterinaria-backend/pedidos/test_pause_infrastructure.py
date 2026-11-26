"""La infraestructura de carreras deterministas se comporta como se documenta (sin base de datos)."""

import threading
import time

import pytest

from pedidos import crash_points
from pedidos.test_support import Pause, Worker, pause_after, pause_at


def test_only_the_first_thread_is_paused_and_the_rest_pass():
    pause = Pause("p", timeout=5)
    order = []

    def first():
        order.append("first-start")
        pause.hit()
        order.append("first-end")

    holder = threading.Thread(target=first)
    holder.start()
    pause.wait_reached()
    pause.hit()  # un segundo llamador no se detiene
    order.append("second")
    assert order == ["first-start", "second"]
    pause.release()
    holder.join(5)
    assert order == ["first-start", "second", "first-end"]


def test_unreleased_pause_fails_instead_of_hanging():
    pause = Pause("nunca", timeout=0.2)
    with pytest.raises(AssertionError, match="sin liberar"):
        pause.hit()


def test_wait_reached_fails_if_the_point_is_never_reached():
    with pytest.raises(AssertionError, match="no se alcanzó"):
        Pause("x").wait_reached(timeout=0.1)


def test_pause_at_hooks_crash_points_and_chains_previous_hooks(monkeypatch):
    seen = []
    monkeypatch.setattr(crash_points, "crash_point", lambda name: seen.append(name))
    pause = pause_at(monkeypatch, "punto_b")
    worker = Worker(lambda: [crash_points.crash_point("punto_a"), crash_points.crash_point("punto_b")])
    pause.wait_reached()
    assert seen == ["punto_a", "punto_b"] and not worker.done  # detenido en punto_b, con el gancho previo aplicado
    pause.release()
    worker.join(5)
    assert worker.error is None


def test_pause_after_pauses_once_the_wrapped_call_returned(monkeypatch):
    class Box:
        calls = []

        @staticmethod
        def take(value):
            Box.calls.append(value)
            return value * 2

    pause = pause_after(monkeypatch, Box, "take")
    worker = Worker(lambda: Box.take(21))
    pause.wait_reached()
    assert Box.calls == [21] and not worker.done
    pause.release()
    assert worker.join(5).result == 42
    assert Box.take(1) == 2  # las siguientes llamadas no se detienen


def test_worker_reports_exceptions_without_raising():
    def boom():
        raise ValueError("x")

    worker = Worker(boom).join(5)
    assert isinstance(worker.error, ValueError) and worker.result is None
