"""Supervised fire-and-forget tasks via ``task_manager.spawn``.

Before PR-I5, the codebase sprayed ``asyncio.create_task`` calls whose
exceptions silently vanished. ``TaskManager`` catches unhandled
exceptions, logs a structured event, ticks a Prometheus counter, and
lets the caller supply an optional ``on_error`` hook.

These tests exercise the happy path, a crash, a cancelled task, and
the shutdown drain.
"""

from __future__ import annotations

import asyncio

import pytest

from cyrenza.observability.task_manager import TaskManager


class TestSpawnHappyPath:
    @pytest.mark.asyncio
    async def test_spawned_coro_runs_to_completion(self):
        manager = TaskManager()
        fired = asyncio.Event()

        async def _coro():
            fired.set()
            return 42

        task = manager.spawn("hello", _coro())
        result = await task
        assert fired.is_set()
        assert result == 42

    @pytest.mark.asyncio
    async def test_active_count_reflects_in_flight_tasks(self):
        manager = TaskManager()

        gate = asyncio.Event()
        async def _waiter():
            await gate.wait()

        task = manager.spawn("waiter", _waiter())
        await asyncio.sleep(0)
        assert manager.active_count() == 1
        assert manager.active_names() == {"waiter"}
        assert manager.is_active("waiter") is True
        assert manager.is_active("missing") is False
        gate.set()
        await task
        assert manager.active_count() == 0
        assert manager.active_names() == set()


class TestCrashHandling:
    @pytest.mark.asyncio
    async def test_unhandled_exception_is_caught_not_reraised(self):
        """The core TaskManager contract: a crash inside the spawned coro
        must NOT propagate out of `await task`. Structural log capture is
        covered indirectly by the metric-counter test below — structlog
        doesn't flow through pytest's caplog by default."""
        manager = TaskManager()

        async def _crasher():
            raise RuntimeError("boom")

        task = manager.spawn("crasher", _crasher())
        # If the supervisor didn't catch, this would raise RuntimeError.
        await task
        # Task completes without propagating the exception.
        assert task.done()
        assert task.exception() is None

    @pytest.mark.asyncio
    async def test_on_error_callback_receives_name_and_exception(self):
        manager = TaskManager()
        captured: dict = {}

        def _on_error(name: str, exc: BaseException) -> None:
            captured["name"] = name
            captured["error_type"] = exc.__class__.__name__

        async def _crasher():
            raise ValueError("specific")

        task = manager.spawn("with-handler", _crasher(), on_error=_on_error)
        await task

        assert captured["name"] == "with-handler"
        assert captured["error_type"] == "ValueError"

    @pytest.mark.asyncio
    async def test_async_on_error_callback_awaited(self):
        manager = TaskManager()
        captured: list[str] = []

        async def _on_error(name: str, exc: BaseException) -> None:
            await asyncio.sleep(0)
            captured.append(name)

        async def _crasher():
            raise RuntimeError("async path")

        task = manager.spawn("async-handler", _crasher(), on_error=_on_error)
        await task
        assert captured == ["async-handler"]

    @pytest.mark.asyncio
    async def test_on_error_failure_does_not_escalate(self, caplog):
        """A broken on_error callback must not take down the supervisor."""
        import logging
        caplog.set_level(logging.WARNING)
        manager = TaskManager()

        def _broken_handler(name: str, exc: BaseException) -> None:
            raise RuntimeError("handler is broken")

        async def _crasher():
            raise ValueError("original error")

        task = manager.spawn("broken-hook", _crasher(), on_error=_broken_handler)
        await task  # must not raise

    @pytest.mark.asyncio
    async def test_metric_counter_ticks_on_crash(self):
        from cyrenza.observability.metrics import (
            _METRICS_AVAILABLE,
            BACKGROUND_TASK_FAILED_TOTAL,
        )
        if not _METRICS_AVAILABLE:
            pytest.skip("prometheus_client not installed")

        manager = TaskManager()

        async def _crasher():
            raise RuntimeError("metric-check")

        task = manager.spawn("metric-probe", _crasher())
        await task

        # Verify the counter advanced for our task_name label.
        total = 0.0
        for metric in BACKGROUND_TASK_FAILED_TOTAL.collect():
            for sample in metric.samples:
                if (
                    sample.name.endswith("_total")
                    and sample.labels.get("task_name") == "metric-probe"
                ):
                    total += sample.value
        assert total >= 1


class TestShutdown:
    @pytest.mark.asyncio
    async def test_shutdown_cancels_running_tasks(self):
        manager = TaskManager()

        async def _forever():
            await asyncio.sleep(10)

        task = manager.spawn("forever", _forever())
        await asyncio.sleep(0)  # let the task actually start
        assert manager.active_count() == 1

        await manager.shutdown(timeout=1.0)
        assert manager.active_count() == 0
        assert task.cancelled() or task.done()

    @pytest.mark.asyncio
    async def test_shutdown_noop_when_no_tasks(self):
        manager = TaskManager()
        await manager.shutdown(timeout=0.1)  # should not raise
