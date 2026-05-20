"""Phase 4 — ``routing_decision`` structured-log emission contract.

Every call to :func:`cyrenza.llm.routing.executor.execute` must emit
exactly one ``routing_decision`` log line at the terminal point
(primary hit, retry success, fallback success, all-failed). The log's
fields come from :meth:`RoutingDecision.to_log_dict` and must cover
the full routing story — primary identity, active identity, outcome,
error class, attempt count, tenancy, latency.

The emission itself is at ``executor._emit`` (Phase 1 shipped it; this
test nails down the contract so a later refactor can't quietly drop
fields). The probe tick (Phase 4) also emits a ``routing_decision``
line via the same serializer, covered implicitly by the probe tests.
"""

from __future__ import annotations

import pytest

from cyrenza.exceptions import AllProvidersFailedError
from cyrenza.llm.registry import MODELS
from cyrenza.llm.routing.executor import execute
from cyrenza.llm.routing.plan import ExecutionPlan
from cyrenza.observability.circuit_breaker import reset_all_breakers


# ---------------------------------------------------------------------------
# Fixtures — shared fast-retry + breaker reset across every case.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_breakers():
    reset_all_breakers()
    yield
    reset_all_breakers()


@pytest.fixture(autouse=True)
def _fast_retry(monkeypatch):
    from cyrenza.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_retry_base_delay", 0.0, raising=False)
    monkeypatch.setattr(settings, "llm_retry_max_attempts", 1, raising=False)
    yield


@pytest.fixture
def captured_logs(monkeypatch):
    """Capture every :func:`logger.info` call on the executor's module
    logger. Returns a list of ``(event, kwargs)`` tuples in arrival
    order. Scoped to the executor's logger so unrelated chatter from
    other modules doesn't pollute the assertion."""
    captured: list[tuple[str, dict]] = []

    import cyrenza.llm.routing.executor as exec_mod

    real_info = exec_mod.logger.info

    def _record(event, *args, **kwargs):
        captured.append((event, dict(kwargs)))
        return real_info(event, *args, **kwargs)

    monkeypatch.setattr(exec_mod.logger, "info", _record)
    return captured


# Stub SDK seam — same pattern used in test_routing_executor_shim and
# the chaos test. Each outcome list is consumed per (model_id) call.


async def _noop_stream():
    async def _gen():
        if False:  # pragma: no cover
            yield None
    return _gen()


class _StubProvider:
    def __init__(self, name: str):
        self.name = name


def _install_stream_stub(monkeypatch, outcomes_by_model):
    async def _fake_validated_stream(
        provider, model, system_prompt, messages, tools,
        temperature, max_tokens, *, thinking_budget=None,
        thinking_effort=None, tool_choice=None,
    ):
        queue = outcomes_by_model.get(model.model_id)
        if not queue:
            raise AssertionError(
                f"no stub outcome queued for {model.model_id}"
            )
        step = queue.pop(0)
        if isinstance(step, BaseException):
            raise step
        if step == "ok":
            return await _noop_stream()
        raise AssertionError(f"unrecognised stub step {step!r}")

    monkeypatch.setattr(
        "cyrenza.llm.providers._validated_stream", _fake_validated_stream,
    )
    monkeypatch.setattr(
        "cyrenza.llm.providers.get_provider",
        lambda name: _StubProvider(name),
    )


def _make_quota_exc():
    cls = type("BadRequestError", (Exception,), {})
    exc = cls("Your credit balance is too low to run this model.")
    exc.status_code = 400
    return exc


def _routing_decision_entries(captured):
    """Filter to just the ``routing_decision`` events — there must be
    exactly one per ``execute`` call, but the logger captures every
    info-level event from the executor (``retry_succeeded``, etc.)."""
    return [kw for event, kw in captured if event == "routing_decision"]


# ---------------------------------------------------------------------------
# Contract — one emission per execute() call, with all fields populated.
# ---------------------------------------------------------------------------


_REQUIRED_FIELDS = {
    "primary_provider",
    "primary_model_id",
    "active_provider",
    "active_model_id",
    "outcome",
    "error_class",
    "selection_reason",
    "attempt_count",
    "tenant_id",
    "agent_id",
    # ``latency_ms`` is not guaranteed on every path, but the executor
    # measures wall-clock against a monotonic start, so in practice
    # every terminal point has it. Tested separately below.
}


def _assert_required_fields_present(entry: dict) -> None:
    missing = _REQUIRED_FIELDS - entry.keys()
    assert not missing, (
        f"routing_decision log missing fields: {sorted(missing)}. "
        f"Full entry: {entry}"
    )


@pytest.mark.asyncio
async def test_primary_hit_emits_one_routing_decision(monkeypatch, captured_logs):
    _install_stream_stub(monkeypatch, {"claude-sonnet-4-6": ["ok"]})

    plan = ExecutionPlan(
        primary=MODELS["claude-sonnet-4-6"],
        fallbacks=(),
        system_prompt="sys",
        messages=({"role": "user", "content": "hi"},),
        tenant_id="t-primary",
        agent_id="a-primary",
    )
    _, _, _, decision = await execute(plan)

    entries = _routing_decision_entries(captured_logs)
    assert len(entries) == 1, "expected exactly one routing_decision emission"

    entry = entries[0]
    _assert_required_fields_present(entry)
    assert entry["outcome"] == "primary_hit"
    assert entry["error_class"] == "none"
    assert entry["active_provider"] == "anthropic"
    assert entry["active_model_id"] == "claude-sonnet-4-6"
    assert entry["primary_model_id"] == "claude-sonnet-4-6"
    assert entry["tenant_id"] == "t-primary"
    assert entry["agent_id"] == "a-primary"
    assert entry["attempt_count"] == 1
    assert entry["latency_ms"] is not None


@pytest.mark.asyncio
async def test_fallback_emits_one_routing_decision_with_error_class(
    monkeypatch, captured_logs,
):
    _install_stream_stub(monkeypatch, {
        "claude-sonnet-4-6": [_make_quota_exc()],
        "gpt-4o": ["ok"],
    })

    plan = ExecutionPlan(
        primary=MODELS["claude-sonnet-4-6"],
        fallbacks=(MODELS["gpt-4o"],),
        system_prompt="sys",
        messages=({"role": "user", "content": "hi"},),
        tenant_id="t-fallback",
        agent_id="a-fallback",
    )
    await execute(plan)

    entries = _routing_decision_entries(captured_logs)
    assert len(entries) == 1

    entry = entries[0]
    _assert_required_fields_present(entry)
    # Fallback walk preserves the PRIMARY's root-cause error_class —
    # that's what operators need on "fallback rescued us FROM what".
    assert entry["outcome"] == "fallback"
    assert entry["error_class"] == "QuotaExhaustedError"
    assert entry["primary_model_id"] == "claude-sonnet-4-6"
    assert entry["primary_provider"] == "anthropic"
    assert entry["active_model_id"] == "gpt-4o"
    assert entry["active_provider"] == "openai"
    # One attempt on primary (failed) + one on fallback (succeeded).
    assert entry["attempt_count"] == 2
    # Notes include a per-provider trail useful for debugging.
    assert "notes" in entry
    assert any("anthropic" in n for n in entry["notes"])
    assert any("openai" in n for n in entry["notes"])


@pytest.mark.asyncio
async def test_all_failed_still_emits_one_routing_decision(
    monkeypatch, captured_logs,
):
    """Even the raise path must emit the decision — operators need
    the ``all_failed`` row to count the worst-case turn."""
    _install_stream_stub(monkeypatch, {
        "claude-sonnet-4-6": [_make_quota_exc()],
        "gpt-4o": [_make_quota_exc()],
    })

    plan = ExecutionPlan(
        primary=MODELS["claude-sonnet-4-6"],
        fallbacks=(MODELS["gpt-4o"],),
        system_prompt="sys",
        messages=({"role": "user", "content": "hi"},),
        tenant_id="t-allfail",
        agent_id="a-allfail",
    )
    with pytest.raises(AllProvidersFailedError):
        await execute(plan)

    entries = _routing_decision_entries(captured_logs)
    assert len(entries) == 1

    entry = entries[0]
    _assert_required_fields_present(entry)
    assert entry["outcome"] == "all_failed"
    assert entry["active_model_id"] == ""
    assert entry["active_provider"] == ""
    # error_class locks on the PRIMARY's root cause, not the last
    # fallback's — primary's failure is the story.
    assert entry["error_class"] == "QuotaExhaustedError"
    # Every attempt counted: primary + each fallback.
    assert entry["attempt_count"] == 2


@pytest.mark.asyncio
async def test_routing_decision_log_is_structlog_native(monkeypatch, captured_logs):
    """Values in the log dict must be JSON-serialisable primitives so
    the structlog → JSON processor chain emits a clean line. The
    ``notes`` list in particular must be a ``list``, not a tuple — the
    dataclass uses a tuple for hashability but ``to_log_dict`` unpacks it."""
    import json

    _install_stream_stub(monkeypatch, {"claude-sonnet-4-6": ["ok"]})
    plan = ExecutionPlan(
        primary=MODELS["claude-sonnet-4-6"],
        fallbacks=(),
        system_prompt="sys",
        messages=({"role": "user", "content": "hi"},),
        tenant_id="t-json",
        agent_id="a-json",
    )
    await execute(plan)

    entry = _routing_decision_entries(captured_logs)[0]
    # If any field is a tuple or a Path, this raises.
    json.dumps(entry)


@pytest.mark.asyncio
async def test_probe_emission_carries_probe_tenant(monkeypatch):
    """The probe path shares the :meth:`RoutingDecision.to_log_dict`
    shape, so a probe tick emits a ``routing_decision``-compatible
    payload with the reserved probe tenant/agent tag — making it
    trivial to slice probe from real traffic in log pipelines."""
    from cyrenza.llm.routing.probes import probe_once

    async def _ok(model):
        return None

    monkeypatch.setattr("cyrenza.llm.routing.probes._send_ping", _ok)
    monkeypatch.setattr(
        "cyrenza.llm.routing.probes._try_get_redis", lambda: None,
    )

    decision = await probe_once("anthropic", "claude-sonnet-4-6")
    log_dict = decision.to_log_dict()

    for field in _REQUIRED_FIELDS:
        assert field in log_dict, f"probe log_dict missing {field!r}"
    assert log_dict["tenant_id"] == "_probe_"
    assert log_dict["agent_id"] == "_system_probe_"
    assert log_dict["outcome"] == "primary_hit"
