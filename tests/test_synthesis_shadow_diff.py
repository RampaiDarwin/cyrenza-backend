"""R3 — synthesis shadow-diff instrumentation tests.

Shadow-diff is the guardrail that lets us move synthesis traffic off
Opus without losing visibility into whether the cheaper tier produces
materially different output. The contract we lock here:

* When ``synthesis_shadow_sample_rate=1.0`` and the primary tier is
  not already ``expert``, ``synthesize_artifact`` runs both the
  primary and an ``expert`` shadow in parallel and ticks
  ``cyrenza_synthesis_shadow_diff_total`` with the right ``outcome``.
* The diff classifier routes the five outcomes by priority.
* Shadow-diff is only run when sampling fires.
* The ``synthesis_tier_override_enabled`` kill-switch forces primary
  back to ``expert``, suppressing shadow (it would be duplication).
* Shadow errors never break delivery — the primary result is still
  returned.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools.artifact_synthesis import engine as eng
from cyrenza.tools.artifact_synthesis.engine import (
    _classify_synthesis_shadow_diff,
    _count_prov_markers_in,
    _should_run_synthesis_shadow,
)
from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    SynthesisResult,
    SynthesizedSection,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sec(heading: str, body: str, order: int = 1) -> SynthesizedSection:
    return SynthesizedSection(heading=heading, body=body, order=order)


def _result(
    *,
    sections: list[SynthesizedSection],
    quality_score: float = 0.85,
    model_used: str = "claude-sonnet-4-6",
) -> SynthesisResult:
    return SynthesisResult(
        title="x",
        sections=sections,
        model_used=model_used,
        input_tokens=100,
        output_tokens=200,
        latency_ms=100.0,
        quality_score=quality_score,
    )


# ---------------------------------------------------------------------------
# Prov-marker counter
# ---------------------------------------------------------------------------


def test_count_prov_markers_counts_all_three_families():
    """The counter must see [PROV:..], [WEB:..], and [FACT:..]."""
    result = _result(sections=[
        _sec("Findings", "x [PROV:a:b:1] y [WEB:h:d:2026-04-01] z [FACT:id:src:kg]"),
        _sec("Summary", "[PROV:c:d:2]"),
    ])
    assert _count_prov_markers_in(result) == 4


def test_count_prov_markers_ignores_unrelated_brackets():
    """The counter must not over-count on literal `[note]` or
    unrelated bracket forms that happen to appear in prose."""
    result = _result(sections=[
        _sec("Findings", "we observed [note] and [PROV:a:b:1]"),
    ])
    assert _count_prov_markers_in(result) == 1


# ---------------------------------------------------------------------------
# Shadow-diff outcome classifier
# ---------------------------------------------------------------------------


def test_classify_agree_when_identical():
    """Same headings, same counts, same provenance density, same
    quality → ``agree``."""
    primary = _result(
        sections=[_sec("A", "[PROV:1:1:1]"), _sec("B", "[WEB:h:d:2026-01-01]")],
        quality_score=0.85,
    )
    shadow = _result(
        sections=[_sec("A", "[PROV:1:1:1]"), _sec("B", "[WEB:h:d:2026-01-01]")],
        quality_score=0.85,
    )
    assert _classify_synthesis_shadow_diff(
        primary=primary, shadow=shadow,
    ) == "agree"


def test_classify_quality_score_diff_is_the_alarm():
    """Quality gap > 0.1 is the top-priority outcome. This is the
    direct quality signal — shadow scored notably higher."""
    primary = _result(
        sections=[_sec("A", "body")], quality_score=0.60,
    )
    shadow = _result(
        sections=[_sec("A", "body")], quality_score=0.85,
    )
    # Priority: quality_score beats all structural diffs.
    assert _classify_synthesis_shadow_diff(
        primary=primary, shadow=shadow,
    ) == "quality_score_diff_gt_0_1"


def test_classify_quality_score_diff_only_fires_when_shadow_is_higher():
    """Primary scoring HIGHER than shadow is NOT an alarm — it just
    means the new tier happened to hit a better pass. The outcome
    should fall through to structural diffs / agree."""
    primary = _result(
        sections=[_sec("A", "body")], quality_score=0.90,
    )
    shadow = _result(
        sections=[_sec("A", "body")], quality_score=0.60,
    )
    # Same headings + sections, no prov markers to diverge.
    assert _classify_synthesis_shadow_diff(
        primary=primary, shadow=shadow,
    ) == "agree"


def test_classify_heading_set_differ():
    """Same section count but the heading labels diverge —
    structural difference."""
    primary = _result(sections=[_sec("A", "x"), _sec("B", "y")])
    shadow = _result(sections=[_sec("A", "x"), _sec("C", "y")])
    assert _classify_synthesis_shadow_diff(
        primary=primary, shadow=shadow,
    ) == "heading_set_differ"


def test_classify_section_count_differ():
    """Same heading subset but section counts differ."""
    primary = _result(sections=[_sec("A", "x"), _sec("A", "y", order=2)])
    shadow = _result(sections=[_sec("A", "x")])
    # Heading sets match ({'a'}); counts differ.
    assert _classify_synthesis_shadow_diff(
        primary=primary, shadow=shadow,
    ) == "section_count_differ"


def test_classify_prov_marker_count_diverges():
    """Same structure + quality, but provenance density differs >10%."""
    primary = _result(sections=[
        _sec("A", "[PROV:1:1:1] [PROV:2:2:2]"),  # 2 markers
    ])
    shadow = _result(sections=[
        _sec("A", (
            "[PROV:1:1:1] [PROV:2:2:2] [PROV:3:3:3] [PROV:4:4:4] "
            "[PROV:5:5:5] [PROV:6:6:6]"
        )),  # 6 markers — 200% more than primary
    ])
    assert _classify_synthesis_shadow_diff(
        primary=primary, shadow=shadow,
    ) == "prov_marker_count_diverges_gt_10pct"


def test_classify_small_prov_marker_drift_stays_agree():
    """A 5% drift in prov marker count shouldn't trip the 10% gate."""
    primary_body = " ".join(
        [f"[PROV:{i}:{i}:1]" for i in range(100)]
    )  # 100 markers
    shadow_body = " ".join(
        [f"[PROV:{i}:{i}:1]" for i in range(105)]
    )  # 105 markers = 5% drift
    primary = _result(sections=[_sec("A", primary_body)])
    shadow = _result(sections=[_sec("A", shadow_body)])
    assert _classify_synthesis_shadow_diff(
        primary=primary, shadow=shadow,
    ) == "agree"


def test_classify_priority_quality_over_structure():
    """When both quality AND structure differ, quality wins priority."""
    primary = _result(
        sections=[_sec("A", "x"), _sec("B", "y")],
        quality_score=0.60,
    )
    shadow = _result(
        sections=[_sec("X", "x")],  # headings differ + count differs
        quality_score=0.85,
    )
    assert _classify_synthesis_shadow_diff(
        primary=primary, shadow=shadow,
    ) == "quality_score_diff_gt_0_1"


# ---------------------------------------------------------------------------
# Shadow sampling decision
# ---------------------------------------------------------------------------


def test_should_run_shadow_skips_when_primary_is_expert():
    """A CMA already runs at expert → no shadow needed."""
    fake = MagicMock()
    fake.synthesis_tier_override_enabled = True
    fake.synthesis_tier_map = ""
    fake.synthesis_shadow_sample_rate = 1.0
    with (
        patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.get_settings",
            return_value=fake,
        ),
        patch(
            "cyrenza.config.get_settings", return_value=fake,
        ),
    ):
        do_shadow, primary_tier = _should_run_synthesis_shadow("cma")
    assert do_shadow is False
    assert primary_tier == "expert"


def test_should_run_shadow_skips_when_sample_rate_zero_for_unpinned_type():
    # STALE-EXPECTATION FIX (2026-07-02): the old test asserted the kill-switch
    # (`synthesis_tier_override_enabled=False`) forced `primary_tier == "expert"`.
    # `_should_run_synthesis_shadow` no longer reads that flag — the kill-switch
    # is applied at the caller site, not here (see resolve_synthesis_tier's
    # docstring). This function now resolves the per-type tier directly: "memo"
    # is not a pinned high-stakes type, so it maps to DEFAULT_SYNTHESIS_TIER
    # ("advanced"). With a 0 sample rate, no shadow runs regardless.
    fake = MagicMock()
    fake.synthesis_tier_override_enabled = False
    fake.synthesis_tier_map = ""
    fake.synthesis_shadow_sample_rate = 0.0
    with (
        patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.get_settings",
            return_value=fake,
        ),
        patch("cyrenza.config.get_settings", return_value=fake),
    ):
        do_shadow, primary_tier = _should_run_synthesis_shadow("memo")
    assert do_shadow is False
    assert primary_tier == "advanced"


def test_should_run_shadow_fires_at_full_sample_rate():
    """Flag on + primary != expert + sample_rate=1.0 → shadow."""
    fake = MagicMock()
    fake.synthesis_tier_override_enabled = True
    fake.synthesis_tier_map = ""
    fake.synthesis_shadow_sample_rate = 1.0
    with (
        patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.get_settings",
            return_value=fake,
        ),
        patch("cyrenza.config.get_settings", return_value=fake),
    ):
        do_shadow, primary_tier = _should_run_synthesis_shadow("memo")
    assert do_shadow is True
    assert primary_tier == "advanced"


def test_should_run_shadow_skips_at_zero_sample_rate():
    """Sample rate = 0 → never shadow even when primary != expert."""
    fake = MagicMock()
    fake.synthesis_tier_override_enabled = True
    fake.synthesis_tier_map = ""
    fake.synthesis_shadow_sample_rate = 0.0
    with (
        patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.get_settings",
            return_value=fake,
        ),
        patch("cyrenza.config.get_settings", return_value=fake),
    ):
        do_shadow, primary_tier = _should_run_synthesis_shadow("memo")
    assert do_shadow is False


# ---------------------------------------------------------------------------
# Engine wire-in
# ---------------------------------------------------------------------------


def _make_spec(artifact_type: str = "memo") -> ArtifactSpec:
    """Minimal ArtifactSpec — we mock synthesize() and evaluate()."""
    from cyrenza.tools.artifact_synthesis.spec import Findings
    return ArtifactSpec(
        title="Test Memo",
        format="docx",
        artifact_type=artifact_type,
        audience="internal_peer",
        domain="general",
        findings=Findings(),
        narrative="narrative body text",
    )


@pytest.mark.asyncio
async def test_synthesize_artifact_runs_shadow_when_sampled():
    """At sample_rate=1.0 and primary != expert, synthesize_artifact
    MUST call synthesize twice in parallel (primary + expert shadow)
    and MUST tick the diff counter."""
    fake = MagicMock()
    fake.synthesis_tier_override_enabled = True
    fake.synthesis_tier_map = ""
    fake.synthesis_shadow_sample_rate = 1.0
    fake.artifact_synthesis_model = None  # no ops override
    fake.artifact_synthesis_max_tokens = 4000

    spec = _make_spec(artifact_type="memo")
    primary_result = _result(
        sections=[_sec("A", "body")], model_used="claude-sonnet-4-6",
    )
    shadow_result = _result(
        sections=[_sec("A", "body")], model_used="claude-opus-4-6",
    )

    synth_stub = AsyncMock(side_effect=[primary_result, shadow_result])
    eval_stub = MagicMock(
        return_value=MagicMock(
            passed=True, score=0.85, issues=[],
            error_messages=MagicMock(return_value=[]),
        ),
    )
    diff_spy = MagicMock()

    with (
        patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.get_settings",
            return_value=fake,
        ),
        patch("cyrenza.config.get_settings", return_value=fake),
        patch.object(eng, "synthesize", new=synth_stub),
        patch.object(eng, "evaluate", new=eval_stub),
        patch(
            "cyrenza.tools.artifact_synthesis.engine.build_synthesis_messages",
            return_value=("sys_prompt", [{"role": "user", "content": "x"}]),
        ),
        patch(
            "cyrenza.observability.metrics.record_synthesis_shadow_diff",
            new=diff_spy,
        ),
    ):
        result = await eng.synthesize_artifact(spec)

    # Two calls total — one primary (no override) + one shadow (opus
    # override). Order within gather is not deterministic.
    assert synth_stub.await_count == 2
    # Returned result is the PRIMARY.
    assert result is primary_result
    # Diff ticked once.
    diff_spy.assert_called_once()
    assert diff_spy.call_args.kwargs["artifact_type"] == "memo"
    assert diff_spy.call_args.kwargs["outcome"] == "agree"


@pytest.mark.asyncio
async def test_synthesize_artifact_skips_shadow_when_sample_rate_zero():
    """Zero sample rate = never run shadow. One synthesis call only."""
    fake = MagicMock()
    fake.synthesis_tier_override_enabled = True
    fake.synthesis_tier_map = ""
    fake.synthesis_shadow_sample_rate = 0.0
    fake.artifact_synthesis_model = None
    fake.artifact_synthesis_max_tokens = 4000

    spec = _make_spec(artifact_type="memo")
    synth_stub = AsyncMock(return_value=_result(sections=[_sec("A", "x")]))
    eval_stub = MagicMock(
        return_value=MagicMock(
            passed=True, score=0.85, issues=[],
            error_messages=MagicMock(return_value=[]),
        ),
    )
    diff_spy = MagicMock()

    with (
        patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.get_settings",
            return_value=fake,
        ),
        patch("cyrenza.config.get_settings", return_value=fake),
        patch.object(eng, "synthesize", new=synth_stub),
        patch.object(eng, "evaluate", new=eval_stub),
        patch(
            "cyrenza.tools.artifact_synthesis.engine.build_synthesis_messages",
            return_value=("sys_prompt", [{"role": "user", "content": "x"}]),
        ),
        patch(
            "cyrenza.observability.metrics.record_synthesis_shadow_diff",
            new=diff_spy,
        ),
    ):
        await eng.synthesize_artifact(spec)

    assert synth_stub.await_count == 1
    diff_spy.assert_not_called()


@pytest.mark.asyncio
async def test_synthesize_artifact_skips_shadow_when_primary_is_expert():
    """CMA (pinned to expert) must not get a shadow pass — it would
    be pure duplication."""
    fake = MagicMock()
    fake.synthesis_tier_override_enabled = True
    fake.synthesis_tier_map = ""
    fake.synthesis_shadow_sample_rate = 1.0
    fake.artifact_synthesis_model = None
    fake.artifact_synthesis_max_tokens = 4000

    spec = _make_spec(artifact_type="cma")
    synth_stub = AsyncMock(
        return_value=_result(
            sections=[_sec("A", "x")], model_used="claude-opus-4-6",
        ),
    )
    eval_stub = MagicMock(
        return_value=MagicMock(
            passed=True, score=0.85, issues=[],
            error_messages=MagicMock(return_value=[]),
        ),
    )
    diff_spy = MagicMock()

    with (
        patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.get_settings",
            return_value=fake,
        ),
        patch("cyrenza.config.get_settings", return_value=fake),
        patch.object(eng, "synthesize", new=synth_stub),
        patch.object(eng, "evaluate", new=eval_stub),
        patch(
            "cyrenza.tools.artifact_synthesis.engine.build_synthesis_messages",
            return_value=("sys_prompt", [{"role": "user", "content": "x"}]),
        ),
        patch(
            "cyrenza.observability.metrics.record_synthesis_shadow_diff",
            new=diff_spy,
        ),
    ):
        await eng.synthesize_artifact(spec)

    assert synth_stub.await_count == 1
    diff_spy.assert_not_called()


@pytest.mark.asyncio
async def test_shadow_failure_does_not_break_primary():
    """If the shadow synthesis raises, the primary result must still
    ship — shadow-diff is optional instrumentation."""
    fake = MagicMock()
    fake.synthesis_tier_override_enabled = True
    fake.synthesis_tier_map = ""
    fake.synthesis_shadow_sample_rate = 1.0
    fake.artifact_synthesis_model = None
    fake.artifact_synthesis_max_tokens = 4000

    spec = _make_spec(artifact_type="memo")
    primary_result = _result(sections=[_sec("A", "x")])

    call_counts = {"n": 0}

    async def side(*args, **kwargs):
        call_counts["n"] += 1
        # Second call is the shadow — fail it.
        if kwargs.get("model_override"):
            raise RuntimeError("opus outage")
        return primary_result

    synth_stub = AsyncMock(side_effect=side)
    eval_stub = MagicMock(
        return_value=MagicMock(
            passed=True, score=0.85, issues=[],
            error_messages=MagicMock(return_value=[]),
        ),
    )
    diff_spy = MagicMock()

    with (
        patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.get_settings",
            return_value=fake,
        ),
        patch("cyrenza.config.get_settings", return_value=fake),
        patch.object(eng, "synthesize", new=synth_stub),
        patch.object(eng, "evaluate", new=eval_stub),
        patch(
            "cyrenza.tools.artifact_synthesis.engine.build_synthesis_messages",
            return_value=("sys_prompt", [{"role": "user", "content": "x"}]),
        ),
        patch(
            "cyrenza.observability.metrics.record_synthesis_shadow_diff",
            new=diff_spy,
        ),
    ):
        result = await eng.synthesize_artifact(spec)

    # Primary returned despite shadow error.
    assert result is primary_result
    # Shadow failed → no diff tick.
    diff_spy.assert_not_called()
