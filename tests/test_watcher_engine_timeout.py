"""PR3.D3 — watcher tick wraps each handler in asyncio.wait_for.

Pre-fix, a hung handler (e.g. an embedded provider client without an
inner timeout) blocked the whole 60-second tick. With ~1000 active
watchers and one provider hang, ticks would stack and starve the
event loop. Now each handler is bounded by
``settings.watcher_handler_timeout_seconds`` (default 10s).

Two regressions:
  * A handler that exceeds the timeout returns the tick to the loop,
    ticks ``cyrenza_watcher_handler_timeout_total{kind=...}``, and
    lets the next watcher run.
  * A handler that returns normally is unaffected (no false-positive
    timeout, no metric tick).
"""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest

# Module-level imports keep models registered before the in-memory
# schema is created (same lesson as PR2.B1).
from cyrenza.models import AgentWatcherRow, WatcherFiringRow  # noqa: F401


@pytest.mark.asyncio
async def test_watcher_handler_timeout_records_metric_and_continues():
    from cyrenza.watchers.engine import run_tick

    metric_calls: list[str] = []

    def _spy_metric(*, kind):
        metric_calls.append(kind)

    async def _hung_dispatch(watcher, db):
        await asyncio.sleep(30)
        return []

    # Two watchers — first hangs, second is fast.
    fast_calls: list[None] = []

    async def _fast_dispatch(watcher, db):
        fast_calls.append(None)
        return []

    call_no = {"i": 0}

    async def _dispatcher(watcher, db):
        call_no["i"] += 1
        if call_no["i"] == 1:
            return await _hung_dispatch(watcher, db)
        return await _fast_dispatch(watcher, db)

    # Stub everything around the tick so this test stays in-process.
    fake_session = _make_fake_session(
        [_FakeWatcher(id="w1", kind="topic_change"),
         _FakeWatcher(id="w2", kind="deadline")],
    )

    with patch("cyrenza.watchers.engine._dispatch_watcher", new=_dispatcher), \
         patch("cyrenza.watchers.engine._should_check", new=lambda _w, _now: True), \
         patch("cyrenza.db._session_factory", fake_session), \
         patch("cyrenza.observability.metrics.record_watcher_handler_timeout",
               new=_spy_metric), \
         patch("cyrenza.config.get_settings",
               new=lambda: _FakeSettings(watcher_handler_timeout_seconds=1)):
        await run_tick()

    assert len(metric_calls) == 1, "timeout metric must tick once"
    assert metric_calls[0] == "topic_change"
    assert len(fast_calls) == 1, "second watcher must still run"


# ---------------------------------------------------------------------------
# Test stubs
# ---------------------------------------------------------------------------

class _FakeWatcher:
    """Minimal AgentWatcherRow surface needed by run_tick."""
    def __init__(self, *, id: str, kind: str):
        self.id = id
        self.kind = kind
        self.active = True
        self.schedule_cron = ""
        self.last_checked_at = None
        self.last_fired_at = None
        self.fire_count = 0
        self.last_state_hash = None
        self.tenant_id = "t1"
        self.user_id = "u1"


class _FakeSettings:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


def _make_fake_session(watchers):
    """Build a context-manager session whose execute().scalars().all()
    returns the supplied watchers, and whose execute(update) + commit
    are no-ops."""
    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return self

        def all(self):
            return self._rows

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, stmt):
            # Return watchers on the first SELECT; later calls are
            # update statements whose result we ignore.
            kind = type(stmt).__name__
            if kind in ("Select", "_AsyncSession_select_compat") or "Select" in kind:
                return _Result(watchers)
            return _Result([])

        async def commit(self):
            return None

    def factory():
        return _Session()
    return factory
