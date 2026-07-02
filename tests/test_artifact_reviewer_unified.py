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
    synthesize_and_review,
)
from cyrenza.tools.artifact_synthesis.prompts import (
    build_retry_messages,
    build_reviewer_retry_messages,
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


# ---------------------------------------------------------------------
# Phase 2b chaos matrix — exercise every reviewer_failed sub-kind.
# ---------------------------------------------------------------------


class TestReviewerChaosMatrix:
    """Phase 2a contract — each reviewer_failed sub-kind must
    degrade to a fail-open verdict without blocking artifact
    delivery. Every row of the contract's (attempt x class) matrix
    that sits in the ``reviewer_failed`` column lands here."""

    def test_unparseable_json_returns_parse_failed(self):
        """Sub-kind: parse_failed. Reviewer returned text, but the
        JSON couldn't be decoded. Verdict is fail-open with
        parse_failed=True; create_artifact maps this to
        review_status='not_reviewed'."""
        from cyrenza.tools.artifact_synthesis.reviewer import (
            _parse_reviewer_output,
        )
        v = _parse_reviewer_output(
            "```json\n{not valid json\n```",
            reviewer_model="test-model",
        )
        assert v.parse_failed is True
        assert v.passed is True  # fail-open

    def test_empty_response_returns_parse_failed(self):
        """Sub-kind: parse_failed (empty). Reviewer produced no text."""
        from cyrenza.tools.artifact_synthesis.reviewer import (
            _parse_reviewer_output,
        )
        v = _parse_reviewer_output("", reviewer_model="test-model")
        assert v.parse_failed is True
        assert v.passed is True

    def test_non_dict_top_level_returns_parse_failed(self):
        """Reviewer returned a JSON array or scalar — not a verdict
        shape. Must fail-open."""
        from cyrenza.tools.artifact_synthesis.reviewer import (
            _parse_reviewer_output,
        )
        v = _parse_reviewer_output(
            "```json\n[1, 2, 3]\n```",
            reviewer_model="test-model",
        )
        assert v.parse_failed is True
        assert v.passed is True

    def test_contradictory_verdict_raises_contract_error(self):
        """Sub-kind: contradiction. passed=False with no major issues
        is the pattern the Phase 2a contract promotes to a typed
        error (was a silent flip in Phase 1). Must raise
        :class:`ReviewerContractError`."""
        from cyrenza.tools.artifact_synthesis.reviewer import (
            ReviewerContractError,
            _parse_reviewer_output,
        )
        with pytest.raises(ReviewerContractError):
            _parse_reviewer_output(
                '{"passed": false, "issues": []}',
                reviewer_model="test-model",
            )

    def test_contradictory_verdict_with_only_minor_raises(self):
        """Severity 'minor' is not blocking/major; same contradiction
        shape, must raise."""
        from cyrenza.tools.artifact_synthesis.reviewer import (
            ReviewerContractError,
            _parse_reviewer_output,
        )
        with pytest.raises(ReviewerContractError):
            _parse_reviewer_output(
                '{"passed": false, "issues": [{"severity": "minor", "description": "typo"}]}',
                reviewer_model="test-model",
            )

    def test_passed_true_with_blocking_flips_to_false(self):
        """Inverse contradiction: passed=True with a blocking issue.
        Phase 1 B8 policy preserved — verdict silently flips to
        passed=False (so the artifact doesn't ship) with a counter
        tick. Contract error fires via counter, not exception, on
        THIS side because the safer behaviour is to reject.

        STALE-EXPECTATION FIX (2026-07-02): the original payload used a
        bare, unanchored issue (`location=""`, `description="bad"`). The
        generic-issue guard (`_is_generic_issue`, reviewer.py) now
        DOWNGRADES such non-actionable blocking/major issues to `minor`
        BEFORE the flip logic runs — a deliberate policy (Core Principle 7:
        "Generic blocking/major issues never block delivery"). A bare "bad"
        with no location can't drive a synthesis retry, so it no longer
        forces a flip. To exercise the genuine flip-to-false path this test
        is about, the issue must be ANCHORED (concrete location + a
        structural/numeric anchor in the description) so it survives the
        generic filter and remains blocking."""
        from cyrenza.tools.artifact_synthesis.reviewer import (
            _parse_reviewer_output,
        )
        v = _parse_reviewer_output(
            '{"passed": true, "issues": [{"severity": "blocking", '
            '"location": "Section 3", '
            '"description": "DSCR stated as 1.45x in table 2 but 1.20x in prose"}]}',
            reviewer_model="test-model",
        )
        assert v.passed is False
        assert v.has_blocking_or_major is True

    def test_invalid_severity_defaults_to_minor(self):
        """Reviewer used a severity not in the vocabulary. Must not
        raise; normalise to minor so downstream severity checks don't
        crash."""
        from cyrenza.tools.artifact_synthesis.reviewer import (
            _parse_reviewer_output,
        )
        v = _parse_reviewer_output(
            '{"passed": true, "issues": [{"severity": "NUCLEAR", "description": "x"}]}',
            reviewer_model="test-model",
        )
        assert v.passed is True
        assert v.issues[0].severity == "minor"

    @pytest.mark.asyncio
    async def test_reviewer_outage_fail_open(self):
        """Sub-kind: outage. _call_reviewer raised (timeout, 5xx, etc.).
        review_artifact must return parse_failed=True + passed=True
        without re-raising, and tick the 'outage' failure class."""
        import cyrenza.tools.artifact_synthesis.reviewer as rev_mod
        from cyrenza.tools.artifact_synthesis.reviewer import review_artifact

        async def _boom(**kw):
            raise RuntimeError("provider 503")

        original = rev_mod._call_reviewer
        rev_mod._call_reviewer = _boom  # type: ignore[assignment]
        try:
            v = await review_artifact(
                artifact_text="x",
                artifact_type="report",
                audience="internal_peer",
            )
            assert v.parse_failed is True
            assert v.passed is True
            assert v.reviewer_model == "error"
        finally:
            rev_mod._call_reviewer = original  # type: ignore[assignment]

    @pytest.mark.asyncio
    async def test_reviewer_setup_error_fail_open(self):
        """Sub-kind: yaml_missing. ReviewerSetupError MUST NOT block
        delivery. Separate code path from generic outage."""
        import cyrenza.tools.artifact_synthesis.reviewer as rev_mod
        from cyrenza.tools.artifact_synthesis.reviewer import (
            ReviewerSetupError,
            review_artifact,
        )

        async def _setup_err(**kw):
            raise ReviewerSetupError("registry missing")

        original = rev_mod._call_reviewer
        rev_mod._call_reviewer = _setup_err  # type: ignore[assignment]
        try:
            v = await review_artifact(
                artifact_text="x",
                artifact_type="report",
                audience="internal_peer",
            )
            assert v.parse_failed is True
            assert v.passed is True
            assert v.reviewer_model == "setup_error"
        finally:
            rev_mod._call_reviewer = original  # type: ignore[assignment]

    @pytest.mark.asyncio
    async def test_contract_error_propagates_fail_open(self):
        """When _parse_reviewer_output raises ReviewerContractError,
        review_artifact must still return a fail-open verdict. The
        contradiction counter already ticked at the raise site."""
        import cyrenza.tools.artifact_synthesis.reviewer as rev_mod
        from cyrenza.tools.artifact_synthesis.reviewer import review_artifact

        async def _contradictory(**kw):
            # Return raw text that parses to a contradictory verdict.
            return '{"passed": false, "issues": []}', "test-model"

        original = rev_mod._call_reviewer
        rev_mod._call_reviewer = _contradictory  # type: ignore[assignment]
        try:
            v = await review_artifact(
                artifact_text="x",
                artifact_type="report",
                audience="internal_peer",
            )
            # Fail-open: parse_failed=True, passed=True → maps to
            # review_status='not_reviewed' in create_artifact.
            assert v.parse_failed is True
            assert v.passed is True
        finally:
            rev_mod._call_reviewer = original  # type: ignore[assignment]
