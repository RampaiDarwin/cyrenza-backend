"""Tests for Remediation Phase 2b — unified reviewer retry via
REVIEWER_FEEDBACK prompt block (NOT spec.narrative addendum) and
engine-owned reviewer-triggered retry primitives.

Phase 2a contract invariants this file verifies:
  * REVIEWER_FEEDBACK block appears in the retry user prompt verbatim.
  * narrative addendum pattern is gone — reviewer feedback never
    flows via ``spec.narrative``.
  * EngineResult dataclass carries review_status / review_retry_count
    / reviewer_model / review_issues_payload exactly as create_artifact
    expects.
  * artifact_synthesis_escalation_enabled and
    artifact_synthesis_aggressive_retry are absent from the live
    settings object (deleted, not just flagged).
  * engine.synthesize_and_review signature is the stable entry point
    Phase 7 will collapse create_artifact.execute onto.
"""

from __future__ import annotations

import asyncio
import inspect

import pytest

from cyrenza.tools.artifact_synthesis.engine import (
    EngineResult,
    SynthesisEngineError,
    synthesize_and_review,
    synthesize_artifact,
)
from cyrenza.tools.artifact_synthesis.prompts import (
    build_retry_messages,
    build_reviewer_retry_messages,
    build_synthesis_messages,
)
from cyrenza.tools.artifact_synthesis.reviewer import (
    ReviewerVerdict,
    ReviewIssue,
    build_retry_addendum,
)
from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    Audience,
    Domain,
    Findings,
)


def _spec() -> ArtifactSpec:
    return ArtifactSpec(
        title="Test",
        artifact_type="report",
        audience=Audience.EXECUTIVE,
        domain=Domain.GENERAL,
        narrative="short chat narrative",
        findings=Findings(),
        format="docx",
    )


class TestReviewerRetryPrompt:
    """The REVIEWER_FEEDBACK block replaces the spec.narrative
    addendum hack. These tests pin the prompt shape so a future edit
    can't silently revert to the old pattern."""

    def test_feedback_block_header_present(self):
        spec = _spec()
        sys_p, msgs = build_reviewer_retry_messages(
            spec,
            reviewer_feedback="1. [BLOCKING] Section 4\n   Problem: wrong number.\n   Fix: use 25.",
            previous_output="previous body",
        )
        last_user = [m["content"] for m in msgs if m["role"] == "user"][-1]
        assert "REVIEWER FEEDBACK" in last_user

    def test_feedback_is_in_user_turn_not_narrative(self):
        """The old pattern mutated spec.narrative; the new pattern
        puts the feedback in its own user turn. Verify the narrative
        field of the spec is NOT polluted."""
        spec = _spec()
        original_narrative = spec.narrative
        _, _ = build_reviewer_retry_messages(
            spec,
            reviewer_feedback="do a thing",
            previous_output="prev",
        )
        assert spec.narrative == original_narrative

    def test_feedback_body_is_verbatim(self):
        feedback = (
            "1. [BLOCKING] Section 4, paragraph 2\n"
            "   Problem: $50K basket doesn't match source ($25K).\n"
            "   Fix: Replace '$50K basket' with '$25K deductible'.\n"
            "\n"
            "2. [MAJOR] Section 7\n"
            "   Problem: uncited comparable-transaction multiple.\n"
            "   Fix: Add [PROV:c2:comps_2024:1]."
        )
        spec = _spec()
        _, msgs = build_reviewer_retry_messages(
            spec,
            reviewer_feedback=feedback,
            previous_output="prev",
        )
        last_user = [m["content"] for m in msgs if m["role"] == "user"][-1]
        assert feedback in last_user

    def test_reviewer_retry_distinct_from_quality_gate_retry(self):
        """build_reviewer_retry_messages and build_retry_messages
        produce different user prompts. A reviewer-flagged retry must
        carry patch instructions; a quality-gate retry names the gate
        failures. Phase 2a contract row 2 vs row 3."""
        spec = _spec()
        _, rev_msgs = build_reviewer_retry_messages(
            spec, reviewer_feedback="rev feedback", previous_output="x",
        )
        _, qg_msgs = build_retry_messages(
            spec, failure_reasons=["missing section"], previous_output="x",
        )
        rev_user = rev_msgs[-1]["content"]
        qg_user = qg_msgs[-1]["content"]
        assert "REVIEWER FEEDBACK" in rev_user
        assert "REVIEWER FEEDBACK" not in qg_user
        assert "quality gate" in qg_user.lower()

    def test_narrative_addendum_pattern_gone(self):
        """Sanity: the old pattern mutated spec.narrative. The new
        pattern must not. This test doubles as a regression guard."""
        spec = _spec()
        orig = spec.narrative
        verdict = ReviewerVerdict(
            passed=False,
            issues=[ReviewIssue(severity="blocking", description="x")],
        )
        addendum = build_retry_addendum(verdict)
        # Build retry messages using the new path — spec.narrative is
        # untouched.
        build_reviewer_retry_messages(
            spec, reviewer_feedback=addendum, previous_output="x",
        )
        assert spec.narrative == orig


class TestEngineResultShape:
    """create_artifact pulls these specific fields off the result —
    pin them so a rename breaks loudly."""

    def test_fields_present_and_defaulted(self):
        from cyrenza.tools.artifact_synthesis.spec import SynthesisResult
        r = EngineResult(
            synthesis_result=SynthesisResult(
                title="Test", sections=[], model_used="m",
                input_tokens=0, output_tokens=0, latency_ms=0.0,
                quality_score=1.0,
            ),
            review_status="passed",
        )
        assert r.review_status == "passed"
        assert r.review_issues_payload is None
        assert r.reviewer_model is None
        assert r.review_retry_count == 0

    def test_all_review_statuses_representable(self):
        from cyrenza.tools.artifact_synthesis.spec import SynthesisResult
        for st in ("passed", "failed", "not_reviewed"):
            r = EngineResult(
                synthesis_result=SynthesisResult(
                    title="Test", sections=[], model_used="m",
                    input_tokens=0, output_tokens=0, latency_ms=0.0,
                    quality_score=1.0,
                ),
                review_status=st,
            )
            assert r.review_status == st


class TestFlagsDeleted:
    """The two deleted flags must not be resurrectable via Settings —
    the Phase 2a contract treats tier escalation as unconditional."""

    def test_escalation_flag_absent(self):
        from cyrenza.config import get_settings
        s = get_settings()
        assert not hasattr(s, "artifact_synthesis_escalation_enabled")

    def test_aggressive_retry_flag_absent(self):
        from cyrenza.config import get_settings
        s = get_settings()
        assert not hasattr(s, "artifact_synthesis_aggressive_retry")


class TestEnginePublicSurface:
    """synthesize_and_review is the entry point Phase 7 will collapse
    create_artifact.execute onto. Pin its signature so a future
    reorder can't silently break that refactor."""

    def test_synthesize_and_review_is_async(self):
        assert asyncio.iscoroutinefunction(synthesize_and_review)

    def test_synthesize_and_review_signature(self):
        sig = inspect.signature(synthesize_and_review)
        assert "spec" in sig.parameters
        assert "tenant_id" in sig.parameters
        assert "industry" in sig.parameters

    def test_engine_exports_both_entry_points(self):
        from cyrenza.tools.artifact_synthesis import engine
        # Primitive: synthesis only.
        assert callable(engine.synthesize_artifact)
        # Higher-order: synthesis + reviewer (Phase 2b).
        assert callable(engine.synthesize_and_review)
        # Result shape for create_artifact.
        assert engine.EngineResult is not None
        # The error type the caller catches.
        assert issubclass(engine.SynthesisEngineError, RuntimeError)
