"""Phase 7 Stage 4 — per-tenant template overrides + firm house style.

Covers the resolver (`template_resolver.resolve_template_for`), merge
policy (replace vs patch), cache invalidation, admin endpoints (list /
upsert / delete; house style get / put), role-gating, and the engine's
post-gate label-alias application.

Mirrors the shape of ``test_phase4_tenant_flags.py`` so test collection
and fixtures behave identically.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from cyrenza import models as _models  # noqa: F401 — ensure mapper config

# ---------------------------------------------------------------------------
# Resolver: base / override / merge policy
# ---------------------------------------------------------------------------


class TestResolver:
    @pytest.mark.asyncio
    async def test_no_tenant_returns_base(self, db_session):
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            invalidate_template_cache,
            resolve_template_for,
        )
        from cyrenza.tools.artifact_synthesis.templates import TEMPLATES

        invalidate_template_cache()
        tpl = await resolve_template_for(
            "cre_investment_memo", tenant_id=None, db=db_session,
        )
        assert tpl == TEMPLATES["cre_investment_memo"]

    @pytest.mark.asyncio
    async def test_no_row_returns_base(self, db_session):
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            invalidate_template_cache,
            resolve_template_for,
        )
        from cyrenza.tools.artifact_synthesis.templates import TEMPLATES

        invalidate_template_cache()
        tpl = await resolve_template_for(
            "cre_investment_memo", tenant_id="tenant-none", db=db_session,
        )
        assert tpl == TEMPLATES["cre_investment_memo"]

    @pytest.mark.asyncio
    async def test_replace_policy_overwrites_base(self, db_session):
        from cyrenza.models import TenantTemplateOverrideRow
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            invalidate_template_cache,
            resolve_template_for,
        )

        invalidate_template_cache()
        db_session.add(TenantTemplateOverrideRow(
            tenant_id="tenant-replace",
            artifact_type="cre_investment_memo",
            replace_sections=True,
            override_sections=[
                {"heading": "Custom Alpha", "min_words": 150, "required": True,
                 "guidance": "Custom guidance."},
                {"heading": "Custom Beta", "min_words": 200, "required": True,
                 "guidance": ""},
            ],
        ))
        await db_session.commit()

        tpl = await resolve_template_for(
            "cre_investment_memo", tenant_id="tenant-replace", db=db_session,
        )
        assert [s.heading for s in tpl] == ["Custom Alpha", "Custom Beta"]
        assert tpl[0].min_words == 150
        assert tpl[0].guidance == "Custom guidance."

    @pytest.mark.asyncio
    async def test_patch_policy_updates_matching_and_appends_new(self, db_session):
        from cyrenza.models import TenantTemplateOverrideRow
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            invalidate_template_cache,
            resolve_template_for,
        )
        from cyrenza.tools.artifact_synthesis.templates import TEMPLATES

        invalidate_template_cache()
        # The memo template has "Summary", "Background", "Analysis",
        # "Recommendation", "Open Questions", "References".
        base_headings = [s.heading for s in TEMPLATES["memo"]]
        assert "Summary" in base_headings
        assert "Background" in base_headings
        assert "References" in base_headings

        db_session.add(TenantTemplateOverrideRow(
            tenant_id="tenant-patch",
            artifact_type="memo",
            replace_sections=False,
            override_sections=[
                # Update existing heading's fields.
                {"heading": "Summary", "min_words": 999, "guidance": "Patched."},
                # Drop an existing section.
                {"heading": "References", "remove": True},
                # Add a new section.
                {"heading": "House-Specific Section", "min_words": 240,
                 "required": True, "guidance": "House-specific guidance."},
            ],
        ))
        await db_session.commit()

        tpl = await resolve_template_for(
            "memo", tenant_id="tenant-patch", db=db_session,
        )
        headings = [s.heading for s in tpl]
        assert "Summary" in headings
        assert "References" not in headings           # dropped
        assert "House-Specific Section" in headings    # appended
        summary_spec = next(s for s in tpl if s.heading == "Summary")
        assert summary_spec.min_words == 999
        assert summary_spec.guidance == "Patched."

    @pytest.mark.asyncio
    async def test_disabled_override_falls_back_to_base(self, db_session):
        from cyrenza.models import TenantTemplateOverrideRow
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            invalidate_template_cache,
            resolve_template_for,
        )
        from cyrenza.tools.artifact_synthesis.templates import TEMPLATES

        invalidate_template_cache()
        db_session.add(TenantTemplateOverrideRow(
            tenant_id="tenant-off",
            artifact_type="memo",
            enabled=False,
            replace_sections=True,
            override_sections=[
                {"heading": "Nope", "min_words": 100, "required": True},
            ],
        ))
        await db_session.commit()

        tpl = await resolve_template_for(
            "memo", tenant_id="tenant-off", db=db_session,
        )
        assert tpl == TEMPLATES["memo"]


# ---------------------------------------------------------------------------
# Cache invalidation
# ---------------------------------------------------------------------------


class TestCache:
    @pytest.mark.asyncio
    async def test_cache_invalidation_on_write(self, db_session):
        from cyrenza.models import TenantTemplateOverrideRow
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            invalidate_template_cache,
            resolve_template_for,
        )
        from cyrenza.tools.artifact_synthesis.templates import TEMPLATES

        invalidate_template_cache()
        # Prime the cache with base.
        first = await resolve_template_for(
            "memo", tenant_id="tenant-toggle", db=db_session,
        )
        assert first == TEMPLATES["memo"]

        # Insert an override AFTER cache is primed.
        db_session.add(TenantTemplateOverrideRow(
            tenant_id="tenant-toggle",
            artifact_type="memo",
            replace_sections=True,
            override_sections=[
                {"heading": "Overridden", "min_words": 100, "required": True},
            ],
        ))
        await db_session.commit()

        # Without invalidation, cache still reports base.
        cached = await resolve_template_for(
            "memo", tenant_id="tenant-toggle", db=db_session,
        )
        assert cached == TEMPLATES["memo"]

        # After invalidation we re-read and see the override.
        invalidate_template_cache(
            tenant_id="tenant-toggle", artifact_type="memo",
        )
        fresh = await resolve_template_for(
            "memo", tenant_id="tenant-toggle", db=db_session,
        )
        assert [s.heading for s in fresh] == ["Overridden"]


# ---------------------------------------------------------------------------
# House style + guidance / label aliases
# ---------------------------------------------------------------------------


class TestHouseStyle:
    @pytest.mark.asyncio
    async def test_get_house_style_none_when_unset(self, db_session):
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            get_house_style,
            invalidate_house_style_cache,
        )

        invalidate_house_style_cache()
        assert await get_house_style(
            tenant_id="tenant-no-style", db=db_session,
        ) is None

    @pytest.mark.asyncio
    async def test_get_house_style_returns_row(self, db_session):
        from cyrenza.models import FirmHouseStyleRow
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            get_house_style,
            invalidate_house_style_cache,
        )

        invalidate_house_style_cache()
        db_session.add(FirmHouseStyleRow(
            tenant_id="tenant-style",
            drafting_conventions={"defined_term": "Contract"},
            boilerplate_disclaimers={"opinion_letter": "[BOILER]"},
            section_label_aliases={"Risks": "Key Considerations"},
            preferred_heading_depth=4,
            preferred_voice="first_person_plural",
        ))
        await db_session.commit()

        hs = await get_house_style(tenant_id="tenant-style", db=db_session)
        assert hs is not None
        assert hs["drafting_conventions"] == {"defined_term": "Contract"}
        assert hs["boilerplate_disclaimers"] == {"opinion_letter": "[BOILER]"}
        assert hs["section_label_aliases"] == {"Risks": "Key Considerations"}
        assert hs["preferred_heading_depth"] == 4
        assert hs["preferred_voice"] == "first_person_plural"

    @pytest.mark.asyncio
    async def test_type_guidance_includes_override_and_boilerplate(self, db_session):
        from cyrenza.models import (
            FirmHouseStyleRow,
            TenantTemplateOverrideRow,
        )
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            invalidate_house_style_cache,
            invalidate_template_cache,
            resolve_type_guidance_for,
        )

        invalidate_template_cache()
        invalidate_house_style_cache()
        db_session.add(TenantTemplateOverrideRow(
            tenant_id="tenant-guided",
            artifact_type="memo",
            override_type_guidance="Acme prefers numbered paragraphs.",
        ))
        db_session.add(FirmHouseStyleRow(
            tenant_id="tenant-guided",
            boilerplate_disclaimers={
                "memo": "This memo is confidential and attorney-client privileged.",
            },
        ))
        await db_session.commit()

        guidance = await resolve_type_guidance_for(
            "memo", "Base guidance text.",
            tenant_id="tenant-guided", db=db_session,
        )
        assert "Base guidance text." in guidance
        assert "HOUSE GUIDANCE" in guidance
        assert "Acme prefers numbered paragraphs." in guidance
        assert "BOILERPLATE" in guidance
        assert "attorney-client privileged" in guidance

    def test_apply_house_style_labels_renames_sections(self):
        from cyrenza.tools.artifact_synthesis.engine import (
            _apply_house_style_labels,
        )
        from cyrenza.tools.artifact_synthesis.spec import (
            SynthesisResult,
            SynthesizedSection,
        )

        result = SynthesisResult(
            title="T",
            sections=[
                SynthesizedSection(heading="Risks", body="x", order=1),
                SynthesizedSection(heading="Summary", body="y", order=2),
            ],
            model_used="m", input_tokens=1, output_tokens=1, latency_ms=1.0,
            quality_score=0.9,
        )
        _apply_house_style_labels(
            result,
            {"section_label_aliases": {"Risks": "Key Considerations"}},
        )
        headings = [s.heading for s in result.sections]
        assert "Key Considerations" in headings
        assert "Risks" not in headings
        assert "Summary" in headings  # untouched

    def test_apply_house_style_labels_noop_when_missing(self):
        from cyrenza.tools.artifact_synthesis.engine import (
            _apply_house_style_labels,
        )
        from cyrenza.tools.artifact_synthesis.spec import (
            SynthesisResult,
            SynthesizedSection,
        )

        result = SynthesisResult(
            title="T",
            sections=[
                SynthesizedSection(heading="Risks", body="x", order=1),
            ],
            model_used="m", input_tokens=1, output_tokens=1, latency_ms=1.0,
            quality_score=0.9,
        )
        # No-op with None
        _apply_house_style_labels(result, None)
        assert result.sections[0].heading == "Risks"
        # No-op with empty aliases
        _apply_house_style_labels(result, {"section_label_aliases": {}})
        assert result.sections[0].heading == "Risks"


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------


class TestAdminEndpoints:
    @pytest.mark.asyncio
    async def test_non_admin_forbidden_list(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import list_template_overrides

        auth = AuthContext(user_id="u1", tenant_id="t1", role="member")
        with pytest.raises(HTTPException) as exc:
            await list_template_overrides(auth=auth, session=db_session)
        assert exc.value.status_code == 403

    @pytest.mark.asyncio
    async def test_upsert_creates_new_override(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import upsert_template_override

        req = MagicMock()
        req.json = AsyncMock(return_value={
            "enabled": True,
            "replace_sections": False,
            "override_sections": [
                {"heading": "Acme Section", "min_words": 200,
                 "required": True, "guidance": "Acme-specific."},
            ],
            "override_type_guidance": "Acme prefers numbered lists.",
            "citation_convention": "oscola",
        })
        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-acme", role="admin",
        )
        result = await upsert_template_override(
            artifact_type="fairness_opinion",
            request=req, auth=auth, session=db_session,
        )
        assert result["artifact_type"] == "fairness_opinion"
        assert result["enabled"] is True
        assert result["replace_sections"] is False
        assert result["citation_convention"] == "oscola"
        assert result["override_sections"][0]["heading"] == "Acme Section"

    @pytest.mark.asyncio
    async def test_upsert_updates_existing_override(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.models import TenantTemplateOverrideRow
        from cyrenza.routers.admin import upsert_template_override

        existing = TenantTemplateOverrideRow(
            tenant_id="tenant-acme",
            artifact_type="memo",
            enabled=True,
            override_type_guidance="Old guidance.",
        )
        db_session.add(existing)
        await db_session.commit()

        req = MagicMock()
        req.json = AsyncMock(return_value={
            "override_type_guidance": "New guidance.",
        })
        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-acme", role="admin",
        )
        result = await upsert_template_override(
            artifact_type="memo",
            request=req, auth=auth, session=db_session,
        )
        assert result["id"] == existing.id  # same row, not a new one
        assert result["override_type_guidance"] == "New guidance."

    @pytest.mark.asyncio
    async def test_delete_removes_override(self, db_session):
        from sqlalchemy import select

        from cyrenza.app_deps import AuthContext
        from cyrenza.models import TenantTemplateOverrideRow
        from cyrenza.routers.admin import delete_template_override

        db_session.add(TenantTemplateOverrideRow(
            tenant_id="tenant-clear",
            artifact_type="memo",
            enabled=True,
        ))
        await db_session.commit()

        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-clear", role="admin",
        )
        await delete_template_override(
            artifact_type="memo", auth=auth, session=db_session,
        )

        stmt = select(TenantTemplateOverrideRow).where(
            TenantTemplateOverrideRow.tenant_id == "tenant-clear",
            TenantTemplateOverrideRow.artifact_type == "memo",
        )
        remaining = (await db_session.execute(stmt)).scalar_one_or_none()
        assert remaining is None

    @pytest.mark.asyncio
    async def test_delete_404_when_missing(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import delete_template_override

        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-empty", role="admin",
        )
        with pytest.raises(HTTPException) as exc:
            await delete_template_override(
                artifact_type="memo", auth=auth, session=db_session,
            )
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_list_returns_tenant_scoped_overrides(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.models import TenantTemplateOverrideRow
        from cyrenza.routers.admin import list_template_overrides

        db_session.add_all([
            TenantTemplateOverrideRow(
                tenant_id="tenant-A", artifact_type="memo", enabled=True,
            ),
            TenantTemplateOverrideRow(
                tenant_id="tenant-A", artifact_type="report", enabled=True,
            ),
            TenantTemplateOverrideRow(
                tenant_id="tenant-B", artifact_type="memo", enabled=True,
            ),
        ])
        await db_session.commit()

        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-A", role="admin",
        )
        payload = await list_template_overrides(auth=auth, session=db_session)
        assert payload["count"] == 2
        assert {o["artifact_type"] for o in payload["overrides"]} == {"memo", "report"}

    @pytest.mark.asyncio
    async def test_house_style_get_empty_skeleton_when_unset(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import get_tenant_house_style

        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-fresh", role="admin",
        )
        payload = await get_tenant_house_style(auth=auth, session=db_session)
        assert payload["configured"] is False
        assert payload["section_label_aliases"] == {}

    @pytest.mark.asyncio
    async def test_house_style_put_creates_row(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import (
            get_tenant_house_style,
            put_tenant_house_style,
        )

        req = MagicMock()
        req.json = AsyncMock(return_value={
            "section_label_aliases": {"Risks": "Key Considerations"},
            "boilerplate_disclaimers": {
                "opinion_letter": "Subject to qualifications.",
            },
            "preferred_heading_depth": 4,
        })
        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-put", role="admin",
        )
        put_result = await put_tenant_house_style(
            request=req, auth=auth, session=db_session,
        )
        assert put_result["section_label_aliases"] == {
            "Risks": "Key Considerations",
        }
        assert put_result["preferred_heading_depth"] == 4

        # Read back — row is persisted.
        get_result = await get_tenant_house_style(
            auth=auth, session=db_session,
        )
        assert get_result["configured"] is True
        assert get_result["section_label_aliases"] == {
            "Risks": "Key Considerations",
        }

    @pytest.mark.asyncio
    async def test_house_style_non_admin_forbidden(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import get_tenant_house_style

        auth = AuthContext(user_id="u1", tenant_id="t1", role="member")
        with pytest.raises(HTTPException) as exc:
            await get_tenant_house_style(auth=auth, session=db_session)
        assert exc.value.status_code == 403

    @pytest.mark.asyncio
    async def test_upsert_rejects_non_list_override_sections(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import upsert_template_override

        req = MagicMock()
        req.json = AsyncMock(return_value={"override_sections": "not-a-list"})
        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-reject", role="admin",
        )
        with pytest.raises(HTTPException) as exc:
            await upsert_template_override(
                artifact_type="memo",
                request=req, auth=auth, session=db_session,
            )
        assert exc.value.status_code == 422


# ---------------------------------------------------------------------------
# Call-site wiring (create_artifact.py threads tenant context through)
# ---------------------------------------------------------------------------


class TestCallSiteWiring:
    def test_create_artifact_imports_resolver(self):
        from pathlib import Path
        src = Path("cyrenza/tools/create_artifact.py").read_text()
        assert "from cyrenza.tools.artifact_synthesis.template_resolver import" in src
        assert "resolve_template_for" in src
        assert "resolve_type_guidance_for" in src
        assert "get_house_style" in src

    def test_spec_has_stage4_fields(self):
        from cyrenza.tools.artifact_synthesis.spec import (
            ArtifactSpec,
            Findings,
        )
        s = ArtifactSpec(
            title="t", format="docx", artifact_type="memo",
            audience="client", domain="general", findings=Findings(),
        )
        assert s.tenant_id == ""
        assert s.resolved_template is None
        assert s.resolved_type_guidance is None
        assert s.house_style is None

    def test_prompt_builder_honours_resolved_template(self):
        """When spec.resolved_template is set, build_synthesis_messages
        uses it instead of the base registry."""
        from cyrenza.tools.artifact_synthesis.prompts import (
            build_synthesis_messages,
        )
        from cyrenza.tools.artifact_synthesis.spec import (
            ArtifactSpec,
            Findings,
        )
        from cyrenza.tools.artifact_synthesis.templates import SectionSpec

        custom = (
            SectionSpec(heading="Acme Alpha", min_words=120, required=True,
                        guidance="Specific."),
            SectionSpec(heading="Acme Beta", min_words=130, required=True,
                        guidance="Other."),
        )
        spec = ArtifactSpec(
            title="T", format="docx", artifact_type="memo",
            audience="client", domain="general", findings=Findings(),
            resolved_template=custom,
        )
        system, messages = build_synthesis_messages(spec)
        user = messages[0]["content"]
        assert "Acme Alpha" in user
        assert "Acme Beta" in user

    def test_prompt_builder_honours_resolved_type_guidance(self):
        from cyrenza.tools.artifact_synthesis.prompts import (
            build_synthesis_messages,
        )
        from cyrenza.tools.artifact_synthesis.spec import (
            ArtifactSpec,
            Findings,
        )

        spec = ArtifactSpec(
            title="T", format="docx", artifact_type="memo",
            audience="client", domain="general", findings=Findings(),
            resolved_type_guidance="CUSTOM-GUIDANCE-SENTINEL",
        )
        _, messages = build_synthesis_messages(spec)
        assert "CUSTOM-GUIDANCE-SENTINEL" in messages[0]["content"]
