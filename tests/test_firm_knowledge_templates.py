"""T12.P5 — artifact-template admin endpoints + revisions-diff.

Covers:
  * POST /admin/firm-knowledge/artifact-templates upserts.
  * GET lists only this tenant's templates.
  * PATCH /approve flips enabled=False → True and invalidates the
    resolver's cache.
  * DELETE soft-archives by flipping enabled=False.
  * Cross-tenant isolation — a tenant cannot operate on another
    tenant's templates.
  * GET /artifacts/{id}/revisions-diff walks the parent chain and
    produces per-transition diffs.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from cyrenza import models as _models  # noqa: F401
from cyrenza.models import (
    ArtifactRow,
    TenantTemplateOverrideRow,
)
from cyrenza.routers.artifacts import artifact_revisions_diff
from cyrenza.routers.firm_knowledge import (
    ArtifactTemplateIn,
    approve_artifact_template,
    archive_artifact_template,
    create_or_update_artifact_template,
    list_artifact_templates,
)

pytestmark = pytest.mark.asyncio


class _FakeAuth:
    def __init__(self, tenant_id: str = "t-p5", user_id: str = "u-p5"):
        self.tenant_id = tenant_id
        self.user_id = user_id
        # require_admin checks role — flag as admin so the
        # endpoint body runs.
        self.role = "admin"


class TestTemplateCrud:

    async def test_create_new_template_defaults_to_pending(
        self, db_session,
    ):
        body = ArtifactTemplateIn(
            artifact_type="cre_valuation",
            override_sections=[
                {"heading": "Executive Summary", "min_words": 200, "required": True},
                {"heading": "Comparable Sales", "min_words": 300, "required": True},
            ],
            replace_sections=True,
        )
        result = await create_or_update_artifact_template(
            body, auth=_FakeAuth(), session=db_session,
        )
        assert result.artifact_type == "cre_valuation"
        assert result.enabled is False, (
            "New templates default to pending — operator must "
            "explicitly approve."
        )
        assert result.replace_sections is True
        assert result.override_sections is not None
        assert len(result.override_sections) == 2

    async def test_update_existing_template_upserts(self, db_session):
        auth = _FakeAuth()
        body_v1 = ArtifactTemplateIn(
            artifact_type="cre_valuation",
            override_sections=[{"heading": "S1", "min_words": 100}],
        )
        await create_or_update_artifact_template(
            body_v1, auth=auth, session=db_session,
        )
        body_v2 = ArtifactTemplateIn(
            artifact_type="cre_valuation",
            override_sections=[
                {"heading": "S1", "min_words": 100},
                {"heading": "S2", "min_words": 200},
            ],
            replace_sections=True,
        )
        result = await create_or_update_artifact_template(
            body_v2, auth=auth, session=db_session,
        )
        # Still one row per (tenant, type) — the unique index
        # enforces it.
        rows = (await db_session.execute(
            select(TenantTemplateOverrideRow).where(
                TenantTemplateOverrideRow.tenant_id == auth.tenant_id,
            ),
        )).scalars().all()
        assert len(rows) == 1
        assert len(result.override_sections) == 2

    async def test_approve_promotes_to_live(self, db_session):
        auth = _FakeAuth()
        body = ArtifactTemplateIn(
            artifact_type="cre_valuation",
            override_sections=[{"heading": "S1", "min_words": 100}],
        )
        pending = await create_or_update_artifact_template(
            body, auth=auth, session=db_session,
        )
        assert pending.enabled is False
        live = await approve_artifact_template(
            pending.id, auth=auth, session=db_session,
        )
        assert live.enabled is True

    async def test_delete_soft_archives(self, db_session):
        auth = _FakeAuth()
        body = ArtifactTemplateIn(
            artifact_type="cre_valuation", enabled=True,
            override_sections=[{"heading": "S1", "min_words": 100}],
        )
        live = await create_or_update_artifact_template(
            body, auth=auth, session=db_session,
        )
        resp = await archive_artifact_template(
            live.id, auth=auth, session=db_session,
        )
        assert resp["enabled"] is False
        # Row preserved, just flipped.
        row = (await db_session.execute(
            select(TenantTemplateOverrideRow).where(
                TenantTemplateOverrideRow.id == live.id,
            ),
        )).scalar_one_or_none()
        assert row is not None
        assert row.enabled is False

    async def test_list_filters_by_enabled(self, db_session):
        auth = _FakeAuth()
        # Create one pending, one live.
        await create_or_update_artifact_template(
            ArtifactTemplateIn(
                artifact_type="cre_valuation",
                override_sections=[{"heading": "S1", "min_words": 100}],
            ),
            auth=auth, session=db_session,
        )
        await create_or_update_artifact_template(
            ArtifactTemplateIn(
                artifact_type="investment_memo", enabled=True,
                override_sections=[{"heading": "S1", "min_words": 100}],
            ),
            auth=auth, session=db_session,
        )
        live_only = await list_artifact_templates(
            enabled=True, auth=auth, session=db_session,
        )
        assert [t.artifact_type for t in live_only] == ["investment_memo"]
        pending_only = await list_artifact_templates(
            enabled=False, auth=auth, session=db_session,
        )
        assert [t.artifact_type for t in pending_only] == ["cre_valuation"]

    async def test_cross_tenant_access_denied(self, db_session):
        auth_a = _FakeAuth(tenant_id="tenant-a")
        auth_b = _FakeAuth(tenant_id="tenant-b")
        body = ArtifactTemplateIn(
            artifact_type="cre_valuation",
            override_sections=[{"heading": "S1", "min_words": 100}],
        )
        created = await create_or_update_artifact_template(
            body, auth=auth_a, session=db_session,
        )
        # Tenant B cannot see or touch Tenant A's template.
        tb_list = await list_artifact_templates(
            enabled=None, auth=auth_b, session=db_session,
        )
        assert tb_list == []
        # Approve attempt from the wrong tenant 404s.
        import fastapi
        with pytest.raises(fastapi.HTTPException) as excinfo:
            await approve_artifact_template(
                created.id, auth=auth_b, session=db_session,
            )
        assert excinfo.value.status_code == 404


class TestTemplateCacheInvalidation:
    """Approve + archive must invalidate the resolver cache so the
    next synthesis picks up the change immediately."""

    async def test_approve_invalidates_cache(self, db_session):
        from cyrenza.tools.artifact_synthesis import template_resolver

        # Prime the cache with a known entry.
        template_resolver._template_cache[("t-p5", "cre_valuation")] = (
            (), 9e18,  # absurdly-fresh sentinel
        )
        auth = _FakeAuth()
        body = ArtifactTemplateIn(
            artifact_type="cre_valuation",
            override_sections=[{"heading": "S1", "min_words": 100}],
        )
        row = await create_or_update_artifact_template(
            body, auth=auth, session=db_session,
        )
        # The upsert itself already invalidates; but approve also
        # invalidates. Re-prime so we can verify.
        template_resolver._template_cache[("t-p5", "cre_valuation")] = (
            (), 9e18,
        )
        await approve_artifact_template(
            row.id, auth=auth, session=db_session,
        )
        # Cache entry gone — next resolve will hit the DB.
        assert ("t-p5", "cre_valuation") not in template_resolver._template_cache


class TestRevisionsDiff:
    """GET /artifacts/{id}/revisions-diff walks the parent chain and
    produces one entry per transition."""

    async def _seed_chain(
        self, db_session, *, tenant_id="t-p5",
    ) -> list[ArtifactRow]:
        """Chain: v1 → v2 → v3 with pass-fail state transitions."""
        ts = datetime(2026, 4, 10, tzinfo=UTC)
        from cyrenza.models import WorkspaceRow
        db_session.add(WorkspaceRow(id="ws-p5", tenant_id=tenant_id, name="Controlled", slug="controlled", owner_id="u-p5", is_personal=False))
        v1 = ArtifactRow(
            id="a-v1", tenant_id=tenant_id,
            workspace_id="ws-p5", title="Valuation v1",
            format="docx", storage_path="/p/v1",
            size_bytes=10_000, version=1, is_latest=False,
            review_status="failed",
            review_issues=[{"severity": "major", "code": "c1"}],
            quality_score=0.6, created_at=ts,
        )
        v2 = ArtifactRow(
            id="a-v2", tenant_id=tenant_id,
            workspace_id="ws-p5", title="Valuation v1",
            format="docx", storage_path="/p/v2",
            size_bytes=12_000, version=2, is_latest=False,
            parent_artifact_id="a-v1",
            review_status="failed",
            review_issues=[{"severity": "minor", "code": "c2"}],
            quality_score=0.75, created_at=ts,
        )
        v3 = ArtifactRow(
            id="a-v3", tenant_id=tenant_id,
            workspace_id="ws-p5", title="Valuation - Adjusted Price",
            format="docx", storage_path="/p/v3",
            size_bytes=14_000, version=3, is_latest=True,
            parent_artifact_id="a-v2",
            review_status="passed", review_issues=[],
            quality_score=0.92, created_at=ts,
        )
        for a in (v1, v2, v3):
            db_session.add(a)
        await db_session.commit()
        return [v1, v2, v3]

    async def test_single_version_has_no_transitions(
        self, db_session,
    ):
        ts = datetime(2026, 4, 10, tzinfo=UTC)
        from cyrenza.models import WorkspaceRow
        db_session.add(WorkspaceRow(id="ws-p5", tenant_id="t-p5", name="Controlled", slug="controlled", owner_id="u-p5", is_personal=False))
        solo = ArtifactRow(
            id="a-solo", tenant_id="t-p5",
            workspace_id="ws-p5", title="Solo", format="docx",
            storage_path="/p/solo", size_bytes=5000, version=1,
            is_latest=True, created_at=ts,
        )
        db_session.add(solo)
        await db_session.commit()
        result = await artifact_revisions_diff(
            "a-solo", auth=_FakeAuth(), session=db_session,
        )
        assert result["chain_length"] == 1
        assert result["transitions"] == []

    async def test_three_version_chain_produces_two_transitions(
        self, db_session,
    ):
        await self._seed_chain(db_session)
        result = await artifact_revisions_diff(
            "a-v3", auth=_FakeAuth(), session=db_session,
        )
        assert result["chain_length"] == 3
        assert len(result["transitions"]) == 2
        t1 = result["transitions"][0]  # v1 → v2
        t2 = result["transitions"][1]  # v2 → v3
        assert t1["from_version"] == 1
        assert t1["to_version"] == 2
        assert t1["size_bytes_delta"] == 2000
        assert t1["review_issue_count_delta"] == 0  # both have 1 issue
        assert t1["title_changed"] is False
        assert t2["review_status_transition"] == "failed → passed"
        assert t2["title_changed"] is True
        assert t2["review_issue_count_delta"] == -1
        assert t2["quality_score_delta"] > 0

    async def test_cross_tenant_access_denied(self, db_session):
        await self._seed_chain(db_session, tenant_id="t-owner")
        import fastapi
        with pytest.raises(fastapi.HTTPException) as excinfo:
            await artifact_revisions_diff(
                "a-v3", auth=_FakeAuth(tenant_id="t-other"),
                session=db_session,
            )
        assert excinfo.value.status_code == 404
