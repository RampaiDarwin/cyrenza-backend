"""Long-running tool progress SSE.

Verifies the plumbing:

* ``ToolContext.emit_progress`` buffers events on the bounded queue with
  drop-oldest overflow (inherent to progress — a stale-first is worse
  than a missing-latest).
* ``ToolRegistry.execute`` accepts ``progress_queue`` + ``tool_use_id``
  and threads them onto the context.
* ``tool_progress_event`` renders a well-formed SSE with tool_use_id +
  tool_name + phase and clamps ``percent`` to [0, 100].
* ``batch_process`` emits ≥4 progress events in phase order.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.pipeline.events import EventType, tool_progress_event
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.registry import ToolRegistry

# =============================================================================
# Helpers
# =============================================================================


class _ProgressEmittingTool(BaseTool):
    """Emits N progress events, returns success."""

    def __init__(self, events: list[dict[str, Any]]) -> None:
        self._events = events

    @property
    def name(self) -> str:
        return "progress_test"

    @property
    def description(self) -> str:
        return "Test tool that emits progress events"

    @property
    def parameters(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        for ev in self._events:
            await ctx.emit_progress(
                phase=ev["phase"],
                percent=ev.get("percent"),
                message=ev.get("message"),
            )
        return ToolResult.success({"emitted": len(self._events)})


def _make_ctx(q: asyncio.Queue | None = None) -> ToolContext:
    db = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    result.scalars.return_value.all.return_value = []
    db.execute = AsyncMock(return_value=result)
    db.flush = AsyncMock()
    return ToolContext(
        tenant_id="t1",
        user_id="u1",
        workspace_id="w1",
        db=db,
        redis=AsyncMock(),
        progress_queue=q,
        _tool_use_id="tool_use_abc",
        _tool_name_hint="progress_test",
    )


# =============================================================================
# emit_progress — queue + overflow behaviour
# =============================================================================


@pytest.mark.asyncio
async def test_emit_progress_pushes_events_onto_queue() -> None:
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
    ctx = _make_ctx(q)

    await ctx.emit_progress(phase="plan", percent=0.0, message="start")
    await ctx.emit_progress(phase="extract", percent=50.0)

    assert q.qsize() == 2
    first = q.get_nowait()
    assert first["phase"] == "plan"
    assert first["percent"] == 0.0
    assert first["message"] == "start"
    assert first["tool_use_id"] == "tool_use_abc"
    assert first["tool_name"] == "progress_test"
    second = q.get_nowait()
    assert second["phase"] == "extract"
    assert second["percent"] == 50.0


@pytest.mark.asyncio
async def test_emit_progress_none_queue_is_noop() -> None:
    ctx = _make_ctx(None)
    # Should not raise.
    await ctx.emit_progress(phase="plan", percent=0.0)


@pytest.mark.asyncio
async def test_emit_progress_drops_oldest_on_overflow() -> None:
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=2)
    ctx = _make_ctx(q)

    await ctx.emit_progress(phase="a", percent=0.0)
    await ctx.emit_progress(phase="b", percent=10.0)
    # Queue is full — next push should drop "a", keep "b" + "c".
    await ctx.emit_progress(phase="c", percent=20.0)

    assert q.qsize() == 2
    kept = [q.get_nowait()["phase"] for _ in range(2)]
    assert kept == ["b", "c"]


# =============================================================================
# Registry threads queue + tool_use_id
# =============================================================================


@pytest.mark.asyncio
async def test_registry_execute_threads_progress_queue() -> None:
    registry = ToolRegistry()
    tool = _ProgressEmittingTool([
        {"phase": "start", "percent": 0.0, "message": "begin"},
        {"phase": "done", "percent": 100.0, "message": "finish"},
    ])
    registry.register(tool)

    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
    result = await registry.execute(
        tool_id="progress_test",
        args={},
        tenant_id="t1", user_id="u1", workspace_id="w1",
        db=AsyncMock(), redis=AsyncMock(),
        progress_queue=q,
        tool_use_id="tu_42",
    )

    assert not result.is_error
    assert q.qsize() == 2
    evs = [q.get_nowait() for _ in range(2)]
    assert [e["phase"] for e in evs] == ["start", "done"]
    assert all(e["tool_use_id"] == "tu_42" for e in evs)
    assert all(e["tool_name"] == "progress_test" for e in evs)


# =============================================================================
# tool_progress_event SSE factory
# =============================================================================


def test_tool_progress_event_shape() -> None:
    ev = tool_progress_event(
        stream_id="s1", tool_use_id="tu1", tool_name="batch_process",
        phase="extract", percent=42.5, message="10 of 25",
    )
    assert ev.event_type == EventType.TOOL_PROGRESS
    assert ev.data["tool_use_id"] == "tu1"
    assert ev.data["tool_name"] == "batch_process"
    assert ev.data["phase"] == "extract"
    assert ev.data["percent"] == 42.5
    assert ev.data["message"] == "10 of 25"


def test_tool_progress_event_clamps_percent() -> None:
    high = tool_progress_event(
        stream_id="s", tool_use_id="t", tool_name="n", phase="p",
        percent=200.0,
    )
    assert high.data["percent"] == 100.0
    low = tool_progress_event(
        stream_id="s", tool_use_id="t", tool_name="n", phase="p",
        percent=-50.0,
    )
    assert low.data["percent"] == 0.0


def test_tool_progress_event_optional_fields_dropped() -> None:
    ev = tool_progress_event(
        stream_id="s", tool_use_id="t", tool_name="n", phase="working",
    )
    assert "percent" not in ev.data
    assert "message" not in ev.data


def test_tool_progress_event_truncates_long_messages() -> None:
    ev = tool_progress_event(
        stream_id="s", tool_use_id="t", tool_name="n", phase="p",
        message="x" * 5000,
    )
    assert len(ev.data["message"]) == 200


# =============================================================================
# batch_process emits ≥4 progress events in phase order
# =============================================================================


@pytest.mark.asyncio
async def test_batch_process_emits_phase_progress_in_order() -> None:
    """At least four tool_progress events
    arrive in the expected phase order (plan → extract → synthesize
    → cross_intel → done)."""
    from cyrenza.tools.batch.batch_process import BatchProcessTool
    from cyrenza.tools.batch.models import (
        CrossDocumentIntelligence,
        DocumentCategory,
        DocumentResult,
        DocumentRole,
        ExtractionPlan,
        StatisticalSummary,
    )

    tool = BatchProcessTool()
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)

    # Fake file rows
    class _FakeRow:
        def __init__(self, fid: str) -> None:
            self.id = fid

    fake_rows = {f"f{i}": _FakeRow(f"f{i}") for i in range(5)}

    # Fake db.execute result
    class _FakeScalarsResult:
        def __init__(self, rows: list) -> None:
            self._rows = rows

        def scalars(self) -> _FakeScalarsResult:
            return self

        def all(self) -> list:
            return self._rows

    mock_db = MagicMock()
    mock_db.execute = AsyncMock(return_value=_FakeScalarsResult(list(fake_rows.values())))
    mock_db.flush = AsyncMock()

    ctx = ToolContext(
        tenant_id="t1", user_id="u1", workspace_id="w1",
        db=mock_db, redis=AsyncMock(),
        agent_industry="legal", agent_prompt="You are a legal agent.",
        progress_queue=q,
        _tool_use_id="tu_batch",
        _tool_name_hint="batch_process",
    )

    # Mock phase helpers
    fake_plan = ExtractionPlan(
        categories=[DocumentCategory(
            category_id="c1", display_name="Contracts", description="d",
            file_ids=list(fake_rows.keys()),
            extraction_schema={"title": "string"},
            role=DocumentRole.TARGET,
        )],
        total_documents=5, summary="5 docs",
    )
    fake_results = [
        DocumentResult(
            file_id=f"f{i}", filename=f"d{i}.pdf", category_id="c1",
            extracted_data={"extracted_fields": {"title": f"T{i}"}},
            confidence={"title": 0.9}, completeness_score=0.85,
        )
        for i in range(5)
    ]
    fake_cross_intel = CrossDocumentIntelligence(
        statistical=StatisticalSummary(
            field_distributions={}, categorical_frequencies={},
            completeness_by_document={}, consistency_flags=[],
        ),
        comparative=None, insights=[],
    )

    async def _fake_plan(**_: Any) -> ExtractionPlan:
        return fake_plan

    async def _fake_extract(**_: Any) -> list[DocumentResult]:
        return fake_results

    async def _fake_xlsx(*_: Any, **__: Any) -> bytes | None:
        return None  # skip persistence to avoid storage stubs

    async def _fake_cross(*_: Any, **__: Any) -> CrossDocumentIntelligence:
        return fake_cross_intel

    # MOCK ROT (fixed): batch_process grew a pre-flight admission gate
    # (Tier A1) that calls check_tenant_quota + compute_daily_spend_status,
    # which invoke scalar_one_or_none()/scalar() on the db.execute result.
    # The minimal _FakeScalarsResult above only supports .scalars().all()
    # (the file-fetch query), so the gate blocked with an admission_quota
    # error before any phase ran. This test only exercises phase-progress
    # ordering, so stub the admission gate to admit and make slot release
    # a no-op. Import the AdmissionResult type from the admission module.
    from cyrenza.tools.batch.admission import AdmissionResult

    async def _fake_admission(**_: Any) -> AdmissionResult:
        return AdmissionResult(ok=True, slot_ttl_seconds=60)

    # MOCK ROT (fixed): the 4-phase body was extracted from
    # batch_process.execute into orchestrator.run_batch_pipeline, which
    # runs a resume-after-crash checkpoint load (_load_existing_checkpoints)
    # that reads ``.file_id`` off BatchExtractionRow objects. The single
    # shared mock_db.execute return can't distinguish that query from the
    # VaultFileRow fetch (which reads ``.id`` off _FakeRow), so the
    # checkpoint load blew up on the _FakeRow.file_id access. This test is
    # a fresh run with no prior checkpoints, so stub the loader to {}.
    async def _fake_checkpoints(*_: Any, **__: Any) -> dict:
        return {}

    with patch("cyrenza.tools.batch.batch_process.check_batch_admission",
               _fake_admission), \
         patch("cyrenza.tools.batch.batch_process.release_batch_slot",
               new=AsyncMock()), \
         patch("cyrenza.tools.batch.orchestrator._load_existing_checkpoints",
               _fake_checkpoints), \
         patch("cyrenza.tools.batch.planner.create_extraction_plan", _fake_plan), \
         patch("cyrenza.tools.batch.extractor.extract_all_documents", _fake_extract), \
         patch("cyrenza.tools.batch.synthesizer.generate_xlsx", _fake_xlsx), \
         patch("cyrenza.tools.batch.cross_intel.run_cross_document_intelligence",
               _fake_cross):
        result = await tool.execute(
            {"file_ids": list(fake_rows.keys()),
             "instruction": "extract contract terms",
             "generate_spreadsheet": False},
            ctx,
        )

    assert not result.is_error, result.error_message
    events: list[dict[str, Any]] = []
    while not q.empty():
        events.append(q.get_nowait())

    phases = [e["phase"] for e in events]
    # Canonical assertion from the remediation plan: ≥4 progress events
    # in phase order (plan, extract, synthesize, cross_intel, done).
    assert len(events) >= 4, f"Expected ≥4 progress events, got {phases}"

    # Order check: each named phase appears, and the first occurrence
    # ordering is plan < extract < synthesize < cross_intel < done.
    def _first_idx(phase: str) -> int:
        for i, p in enumerate(phases):
            if p == phase:
                return i
        return -1

    assert _first_idx("plan") >= 0
    assert _first_idx("extract") > _first_idx("plan")
    assert _first_idx("cross_intel") > _first_idx("extract")
    # "done" is the terminal sentinel.
    assert phases[-1] == "done"
