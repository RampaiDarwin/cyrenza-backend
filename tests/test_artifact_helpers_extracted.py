"""Contract tests for the T12.P4b helper extractions.

Locks the (in, out) shape of:
  * cyrenza.tools._artifact_branding.load_branding_and_template
  * cyrenza.tools._artifact_prov_resolution.validate_and_issue

Phase B (2026-05-15) retired the third helper
``cyrenza.tools._artifact_reviewer_run.run_reviewer_with_retry``.
The reviewer + retry loop now lives inside the single entry point
``cyrenza.tools.artifact_synthesis.engine.synthesize_and_review`` —
covered by ``tests/test_artifact_reviewer_unified.py`` and the new
``tests/test_reviewer_conviction_promotion_fires.py``.

These remaining helpers are pure wrappers around the former inline
blocks in create_artifact._execute_impl — the contract tests exist
so a future collapse iteration can't silently drop a behaviour.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch  # noqa: F401

import pytest

from cyrenza.tools._artifact_branding import (
    BrandingResolution,
    load_branding_and_template,
)
from cyrenza.tools._artifact_prov_resolution import (
    ProvValidationOutcome,  # noqa: F401  (re-exported for downstream importers)
    validate_and_issue,
)

pytestmark = pytest.mark.asyncio


class _Ctx(SimpleNamespace):
    pass


def _make_ctx(**kwargs):
    base = dict(
        tenant_id="t-1",
        artifact_template_id=None,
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
        # db.get called twice: tenant then (if artifact_template_id)
        # template. Here artifact_template_id is None so only tenant.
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
        ctx = _make_ctx(artifact_template_id="tpl-1")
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

    async def test_vault_logo_is_resolved_to_bytes_with_tenant_boundary(self):
        from cyrenza.models import VaultFileRow

        tenant = MagicMock()
        tenant.settings = {"branding": {"logo_url": "vault://logo-file"}}
        logo = MagicMock(spec=VaultFileRow)
        logo.tenant_id = "t-1"
        logo.status = "ready"
        logo.security_status = "clean"
        logo.storage_path = "trusted/t-1/logo.png"
        logo.storage_backend = "local"
        ctx = _make_ctx()

        async def get_row(_model, key):
            return tenant if key == "t-1" else logo

        ctx.db.get = AsyncMock(side_effect=get_row)
        ctx.db.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=lambda: None),
        )
        with patch(
            "cyrenza.vault.storage.read_file_bytes",
            new=AsyncMock(return_value=b"png-bytes"),
        ) as read:
            out = await load_branding_and_template(ctx, fmt="pptx")
        assert out.branding["_logo_bytes"] == b"png-bytes"
        read.assert_awaited_once_with(
            "trusted/t-1/logo.png", backend="local",
        )

    async def test_cross_tenant_vault_logo_is_not_read(self):
        from cyrenza.models import VaultFileRow

        tenant = MagicMock()
        tenant.settings = {"branding": {"logo_url": "vault://other-logo"}}
        logo = MagicMock(spec=VaultFileRow)
        logo.tenant_id = "t-other"
        logo.status = "ready"
        logo.security_status = "clean"
        ctx = _make_ctx()

        async def get_row(_model, key):
            return tenant if key == "t-1" else logo

        ctx.db.get = AsyncMock(side_effect=get_row)
        ctx.db.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=lambda: None),
        )
        with patch(
            "cyrenza.vault.storage.read_file_bytes",
            new=AsyncMock(),
        ) as read:
            out = await load_branding_and_template(ctx, fmt="pptx")
        assert "logo_url" not in out.branding
        assert "_logo_bytes" not in out.branding
        read.assert_not_awaited()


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

    async def test_chunk_not_found_degrades_to_warning_non_blocking(self):
        # STALE-EXPECTATION FIX (2026-07-02): this test previously asserted a
        # `chunk_not_found` PROV failure became severity "major" and flipped
        # review_status to "failed". The trust posture in
        # `classify_prov_failures` was deliberately changed (see its docstring):
        # a fabricated/unresolvable PROV *chunk id* now degrades to a WARNING —
        # the figure still ships, the citation is recorded unverified, but a
        # single mis-copied chunk id never blocks an otherwise-sound document
        # (verbatim-UUID copying by the model is imperfect). Only a fabricated
        # FIRM-prior citation stays "major" + blocks (covered below).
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
        assert iss["severity"] == "warning"
        assert iss["code"] == "prov_chunk_not_found"
        # Chunk-id failures are non-blocking — no review_status override.
        assert out.review_status_override is None

    async def test_fabricated_firm_citation_promotes_to_major_and_blocks(self):
        # The "promote to major" contract this test class is about still holds —
        # but ONLY for a fabricated FIRM-prior citation (a false claim of prior
        # firm work), which is the worst trust failure. Assert it against the
        # pure classifier so we don't need to stand up the firm-markers +
        # artifacts-table resolution path end to end.
        from cyrenza.tools._artifact_prov_resolution import classify_prov_failures
        from cyrenza.tools.artifact_synthesis.provenance import (
            PROV_REASON_FIRM_ARTIFACT_NOT_FOUND,
        )

        firm_failure = MagicMock()
        firm_failure.marker_id = "art-999:matter-7"
        firm_failure.reason = PROV_REASON_FIRM_ARTIFACT_NOT_FOUND
        firm_failure.detail = "Firm artifact art-999 not found"

        issues, firm_failed = classify_prov_failures([firm_failure])

        assert firm_failed is True
        assert len(issues) == 1
        assert issues[0]["severity"] == "major"
        assert issues[0]["code"] == "prov_firm_artifact_not_found"


# ---------------------------------------------------------------------
# Reviewer + retry — Phase B (2026-05-15) consolidation.
#
# The standalone ``_artifact_reviewer_run.run_reviewer_with_retry``
# helper was retired in favor of the single entry point
# :func:`cyrenza.tools.artifact_synthesis.engine.synthesize_and_review`.
# The reviewer + retry behavior is now exercised by:
#   * ``tests/test_artifact_reviewer_unified.py`` — signature + flow
#   * ``tests/test_reviewer_conviction_promotion_fires.py`` — the
#     conviction-promotion gate that only fires on the consolidated
#     path.
# ---------------------------------------------------------------------
