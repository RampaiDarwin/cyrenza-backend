"""Supervised fire-and-forget tasks.

Every background task that used to be spawned with ``asyncio.create_task``
should go through :func:`task_manager.spawn` instead. The manager:

  * Tracks every running task in a weak-ref set so shutdown can cancel
    them cleanly.
  * Catches unhandled exceptions, logs a structured ``background_task_failed``
    event, and ticks the ``cyrenza_background_task_failed_total`` counter —
    a crashed task used to disappear silently.
  * Runs an optional ``on_error`` callback for tasks that need bespoke
    recovery (e.g. requeueing a failed ingestion).

Call :func:`shutdown_task_manager` from the app's lifespan ``finally``
branch to cancel every in-flight task and wait for them to exit.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


_SpawnedCoro = Awaitable[Any]
_OnError = Callable[[str, BaseException], Any | Awaitable[Any]]


class TaskManager:
    """Tracks and supervises fire-and-forget asyncio tasks."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[Any]] = set()

    def spawn(
        self,
        name: str,
        coro: _SpawnedCoro,
        *,
        on_error: _OnError | None = None,
    ) -> asyncio.Task[Any]:
        """Start ``coro`` as a background task. Returns the Task so callers
        that need to await or cancel it can.

        Unhandled exceptions inside ``coro`` do NOT propagate — they are
        caught, logged, counted, and optionally passed to ``on_error``.
        ``asyncio.CancelledError`` is re-raised so the event loop can
        complete cancellation at shutdown.
        """
        task = asyncio.create_task(self._run(name, coro, on_error), name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _run(
        self,
        name: str,
        coro: _SpawnedCoro,
        on_error: _OnError | None,
    ) -> Any:
        try:
            return await coro
        except asyncio.CancelledError:
            # Re-raise so the runtime treats the task as cancelled.
            raise
        except BaseException as exc:
            logger.warning(
                "background_task_failed",
                task_name=name,
                error=str(exc)[:300],
                error_type=exc.__class__.__name__,
            )
            _record_failure(name)
            if on_error is not None:
                try:
                    result = on_error(name, exc)
                    if asyncio.iscoroutine(result):
                        await result
                # rationale: task manager internal guard; on_error callback failure must not escalate past logging
                except Exception as handler_exc:  # rationale: on_error is user-supplied; never escalate its failure past logging
                    logger.warning(
                        "background_task_on_error_failed",
                        task_name=name,
                        error=str(handler_exc)[:300],
                    )
            return None

    async def shutdown(self, *, timeout: float = 10.0) -> None:
        """Cancel every tracked task and wait up to ``timeout`` seconds
        for them to drain."""
        if not self._tasks:
            return
        for task in list(self._tasks):
            task.cancel()
        await asyncio.wait(self._tasks, timeout=timeout)

    def active_count(self) -> int:
        return sum(1 for t in self._tasks if not t.done())

    def active_names(self) -> set[str]:
        """Return the names of live supervised tasks.

        Readiness uses this to fail closed when a load-bearing in-process
        worker has exited.  Names are deliberately the stable spawn names,
        never coroutine reprs or object identifiers.
        """
        return {
            task.get_name()
            for task in self._tasks
            if not task.done()
        }

    def is_active(self, name: str) -> bool:
        return name in self.active_names()


def _record_failure(name: str) -> None:
    """Tick the Prometheus counter if available; no-op otherwise."""
    try:
        from cyrenza.observability.metrics import (
            _METRICS_AVAILABLE,
            BACKGROUND_TASK_FAILED_TOTAL,
        )
        if _METRICS_AVAILABLE:
            BACKGROUND_TASK_FAILED_TOTAL.labels(
                task_name=(name or "unknown")[:64],
            ).inc()
    # rationale: task manager internal guard; on_error callback failure must not escalate past logging
    except Exception:  # rationale: metric subsystem must never block task supervision
        pass


# Module-level singleton. Routers / scheduler / connectors call
# ``task_manager.spawn(...)`` rather than constructing their own.
TASK_MANAGER = TaskManager()


def spawn(
    name: str,
    coro: _SpawnedCoro,
    *,
    on_error: _OnError | None = None,
) -> asyncio.Task[Any]:
    """Convenience wrapper over :data:`TASK_MANAGER`."""
    return TASK_MANAGER.spawn(name, coro, on_error=on_error)


async def shutdown_task_manager(timeout: float = 10.0) -> None:
    """Cancel + drain the module-level manager. Called from lifespan."""
    await TASK_MANAGER.shutdown(timeout=timeout)
