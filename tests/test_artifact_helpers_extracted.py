"""Contract tests for the T12.P4b helper extractions.

Locks the (in, out) shape of:
  * cyrenza.tools._artifact_branding.load_branding_and_template
  * cyrenza.tools._artifact_prov_resolution.validate_and_issue
  * cyrenza.tools._artifact_reviewer_run.run_reviewer_with_retry

These are pure wrappers around the former inline blocks in
create_artifact._execute_impl — the contract tests exist so a
future collapse iteration can't silently drop a behaviour.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools._artifact_branding import (
    BrandingResolution,
    load_branding_and_template,
)
from cyrenza.tools._artifact_prov_resolution import (
    ProvValidationOutcome,
    validate_and_issue,
)
from cyrenza.tools._artifact_reviewer_run import (
    ReviewerOutcome,
    run_reviewer_with_retry,
)


pytestmark = pytest.mark.asyncio


class _Ctx(SimpleNamespace):
    pass


def _make_ctx(**kwargs):
    base = dict(
        tenant_id="t-1",
        workflow_template_id=None,
        agent_name="a-1",
        agent_industry="finance",
        db=AsyncMock(),
    )
    base.update(kwargs)
    return _Ctx(**base)


# ---------------------------------------------------------------------
# Branding + template
# ---------------------------------------------------------------------


class TestLoadBrandingAndTemplate:

    async def test_no_tenant_row_returns_empty_branding(self):
        ctx = _make_ctx()
        ctx.db.get = AsyncMock(return_value=None)
        ctx.db.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=lambda: None),
        )
        out = await load_branding_and_template(ctx, fmt="docx")
        assert isinstance(out, BrandingResolution)
        assert out.branding == {}
        assert out.template_row is None

    async def test_tenant_branding_loaded(self):
        tenant = MagicMock()
        tenant.settings = {"branding": {"primary_color": "#ff0000"}}
        ctx = _make_ctx()
        ctx.db.get = AsyncMock(return_value=tenant)
        ctx.db.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=lambda: None),
        )
        out = await load_branding_and_template(ctx, fmt="docx")
        assert out.branding == {"primary_color": "#ff0000"}

    async def test_template_merges_into_branding(self):
        tenant = MagicMock()
        tenant.settings = {"branding": {"primary_color": "#ff0000"}}
        template = MagicMock()
        template.tenant_id = "t-1"
        template.template_config = {
            "primary_color": "#00ff00",  # template wins
            "footer_text": "Confidential",
        }
        ctx = _make_ctx()
        # db.get called twice: tenant then (if workflow_template_id)
        # template. Here workflow_template_id is None so only tenant.
        ctx.db.get = AsyncMock(return_value=tenant)
        ctx.db.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=lambda: template),
        )
        out = await load_branding_and_template(ctx, fmt="docx")
        assert out.branding["primary_color"] == "#00ff00"
        assert out.branding["footer_text"] == "Confidential"
        assert out.template_row is template

    async def test_cross_tenant_workflow_template_refused(self):
        tenant = MagicMock()
        tenant.settings = {"branding": {}}
        other_tenant_template = MagicMock()
        other_tenant_template.tenant_id = "t-other"
        other_tenant_template.template_config = {"leaked": True}

        # First db.get returns the tenant (for branding); second
        # db.get returns the cross-tenant template (workflow-bound
        # lookup).
        ctx = _make_ctx(workflow_template_id="tpl-1")
        ctx.db.get = AsyncMock(
            side_effect=[tenant, other_tenant_template],
        )
        ctx.db.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=lambda: None),
        )
        out = await load_branding_and_template(ctx, fmt="docx")
        # Cross-tenant leak must be refused — no template row, no
        # leaked config.
        assert out.template_row is None
        assert "leaked" not in out.branding

    async def test_failure_degrades_to_empty_branding(self):
        ctx = _make_ctx()
        ctx.db.get = AsyncMock(side_effect=RuntimeError("DB down"))
        ctx.db.execute = AsyncMock(
            side_effect=RuntimeError("DB down"),
        )
        out = await load_branding_and_template(ctx, fmt="docx")
        assert out.branding == {}
        assert out.template_row is None


# ---------------------------------------------------------------------
# PROV resolution
# ---------------------------------------------------------------------


class TestValidateAndIssue:

    async def test_non_synthesis_path_short_circuits(self):
        ctx = _make_ctx()
        out = await validate_and_issue(
            ctx=ctx, artifact_id="a-1", content="irrelevant",
            synthesis_used=False,
        )
        assert out.report is None
        assert out.issues == []
        assert out.review_status_override is None

    async def test_empty_content_short_circuits(self):
        ctx = _make_ctx()
        out = await validate_and_issue(
            ctx=ctx, artifact_id="a-1", content="",
            synthesis_used=True,
        )
        assert out.report is None
        assert out.issues == []

    async def test_no_prov_markers_short_circuits(self):
        ctx = _make_ctx()
        out = await validate_and_issue(
            ctx=ctx, artifact_id="a-1",
            content="Regular content with no citations.",
            synthesis_used=True,
        )
        # No markers → no vector-store call; report is None.
        assert out.report is None
        assert out.issues == []

    async def test_failures_promote_to_major_issues(self):
        failure = MagicMock()
        failure.marker_id = "c1:f1:1"
        failure.reason = "chunk_not_found"
        failure.detail = "Chunk c1 not in index"

        report = MagicMock()
        report.skipped = False
        report.skip_reason = None
        report.has_failures = True
        report.failures = [failure]

        ctx = _make_ctx()
        content = "Claim [PROV:c1:f1:1]."

        with patch(
            "cyrenza.tools.artifact_synthesis.provenance.validate_prov_markers",
            new=AsyncMock(return_value=report),
        ), patch(
            "cyrenza.rag.vector_store.get_vector_store",
            new=AsyncMock(return_value=MagicMock()),
        ):
            out = await validate_and_issue(
                ctx=ctx, artifact_id="a-1", content=content,
                synthesis_used=True,
            )

        assert len(out.issues) == 1
        iss = out.issues[0]
        assert iss["severity"] == "major"
        assert iss["code"] == "prov_chunk_not_found"
        assert out.review_status_override == "failed"


# ---------------------------------------------------------------------
# Reviewer + retry
# ---------------------------------------------------------------------


class TestRunReviewerWithRetry:

    async def test_no_synthesis_returns_not_reviewed(self):
        outcome = await run_reviewer_with_retry(
            ctx=_make_ctx(),
            args={"artifact_type": "memo", "audience": "internal_peer"},
            spec=None,
            synthesis_result=None,
            synthesis_used=False,
            content="",
            file_bytes=b"",
            title="x", sections=[], branding={},
            chart_images=[], table_data=None,
            web_metadata={}, fmt="docx", renderer=MagicMock(),
        )
        assert outcome.review_status == "not_reviewed"
        assert outcome.reviewer_model_used is None
        assert outcome.issues_payload is None
        assert outcome.retry_count == 0

    async def test_passed_verdict_no_retry(self):
        synthesis_result = MagicMock()
        synthesis_result.sections = [
            SimpleNamespace(heading="S", body="text "),
        ]
        synthesis_result.model_used = "claude-opus-4-6"

        verdict = MagicMock()
        verdict.reviewer_model = "reviewer-opus"
        verdict.to_storage_payload.return_value = []
        verdict.parse_failed = False
        verdict.passed = True
        verdict.has_blocking_or_major = False

        with patch(
            "cyrenza.tools.artifact_synthesis.reviewer.review_artifact",
            new=AsyncMock(return_value=verdict),
        ):
            outcome = await run_reviewer_with_retry(
                ctx=_make_ctx(),
                args={"artifact_type": "memo", "audience": "internal_peer"},
                spec=MagicMock(),
                synthesis_result=synthesis_result,
                synthesis_used=True,
                content="body", file_bytes=b"bytes",
                title="x", sections=[], branding={},
                chart_images=[], table_data=None,
                web_metadata={}, fmt="docx", renderer=MagicMock(),
            )

        assert outcome.review_status == "passed"
        assert outcome.reviewer_model_used == "reviewer-opus"
        assert outcome.retry_count == 0
        # No retry → original bytes/content/result returned.
        assert outcome.content == "body"
        assert outcome.file_bytes == b"bytes"

    async def test_failed_verdict_triggers_retry(self):
        synthesis_result = MagicMock()
        synthesis_result.sections = [
            SimpleNamespace(heading="S", body="text"),
        ]
        synthesis_result.model_used = "claude-opus-4-6"

        v1 = MagicMock(
            reviewer_model="reviewer-opus",
            parse_failed=False, passed=False,
            has_blocking_or_major=True,
        )
        v1.to_storage_payload.return_value = [
            {"severity": "major", "code": "x"},
        ]
        v2 = MagicMock(
            reviewer_model="reviewer-opus",
            parse_failed=False, passed=True,
            has_blocking_or_major=False,
        )
        v2.to_storage_payload.return_value = []

        retry_synth = MagicMock()
        retry_synth.to_markdown.return_value = "retry body"
        retry_synth.to_renderer_sections.return_value = [
            {"title": "S", "content": "retry body"},
        ]
        retry_synth.model_used = "claude-opus-4-6"
        retry_synth.retried = False

        renderer = MagicMock()
        renderer.render.return_value = b"retry-bytes"

        with patch(
            "cyrenza.tools.artifact_synthesis.reviewer.review_artifact",
            new=AsyncMock(side_effect=[v1, v2]),
        ), patch(
            "cyrenza.tools.artifact_synthesis.reviewer.build_retry_addendum",
            return_value="addendum",
        ), patch(
            "cyrenza.tools.artifact_synthesis.synthesizer.synthesize",
            new=AsyncMock(return_value=retry_synth),
        ), patch(
            "cyrenza.tools.artifact_synthesis.quality_gate.evaluate",
            return_value=MagicMock(),
        ), patch(
            "cyrenza.tools.artifact_synthesis.prompts.build_reviewer_retry_messages",
            return_value=("sys", [{"role": "user", "content": "..."}]),
        ):
            outcome = await run_reviewer_with_retry(
                ctx=_make_ctx(),
                args={"artifact_type": "memo", "audience": "internal_peer"},
                spec=MagicMock(),
                synthesis_result=synthesis_result,
                synthesis_used=True,
                content="original body",
                file_bytes=b"original-bytes",
                title="x", sections=[],
                branding={}, chart_images=[], table_data=None,
                web_metadata={}, fmt="docx", renderer=renderer,
            )

        assert outcome.retry_count == 1
        assert outcome.review_status == "passed"
        assert outcome.content == "retry body"
        assert outcome.file_bytes == b"retry-bytes"
