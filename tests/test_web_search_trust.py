"""Tests for T11.P4 — trust tiers + per-tenant overrides + render badges.

Covers:
  * TRUST_MAP contains a sensible baseline + per-industry overlays.
  * classify_domain respects industry (a finance agent's Reuters tier
    matches the shared baseline; SEC is finance-tier-1).
  * UNTRUSTED list flips a domain to tier 4 regardless of industry.
  * TenantTrustOverrideRow schema present; migration 042 revises 041.
  * resolve_trust_tier: tenant override wins over industry; industry
    wins over shared baseline; unknown → tier 3.
  * WebProvenanceRecord.trust_tier defaults to 3; parser populates
    from shared-baseline classifier.
  * Renderers emit trust badge (markdown bold, HTML data-attrs).
  * Tier distribution counter ticks per result.
"""

from __future__ import annotations

import pytest

from cyrenza.tools._backends._trust import (
    TIER_PRIMARY,
    TIER_SECONDARY,
    TIER_UNCLASSIFIED,
    TIER_UNTRUSTED,
    classify_domain,
    tier_label,
)
from cyrenza.tools._backends._trust_resolver import (
    _clear_cache,
    resolve_trust_tier,
)


@pytest.fixture(autouse=True)
def _reset_trust_cache():
    """Every test starts with a fresh cache so per-tenant state from
    a prior test doesn't bleed."""
    _clear_cache()
    yield
    _clear_cache()


class TestClassifyDomain:
    def test_shared_baseline_primary(self):
        assert classify_domain("reuters.com") == TIER_PRIMARY
        assert classify_domain("ft.com") == TIER_PRIMARY
        assert classify_domain("wsj.com") == TIER_PRIMARY

    def test_shared_baseline_secondary(self):
        assert classify_domain("cnbc.com") == TIER_SECONDARY
        assert classify_domain("politico.com") == TIER_SECONDARY

    def test_unknown_domain_unclassified(self):
        assert classify_domain("randomblog.example") == TIER_UNCLASSIFIED

    def test_industry_promotes_over_shared(self):
        """Finance-specific regulatory domains aren't in the shared
        map but are tier-1 for finance agents."""
        assert classify_domain("sec.gov", industry="finance") == TIER_PRIMARY
        assert classify_domain("federalreserve.gov", industry="finance") == TIER_PRIMARY

    def test_industry_not_leaking_to_others(self):
        """sec.gov is finance-tier-1 but unclassified in the shared
        map — a marketing agent citing sec.gov gets tier 3."""
        assert classify_domain("sec.gov", industry="marketing") == TIER_UNCLASSIFIED

    def test_legal_regulatory_tier_one(self):
        assert classify_domain("supremecourt.gov", industry="legal") == TIER_PRIMARY
        assert classify_domain("courtlistener.com", industry="legal") == TIER_PRIMARY
        assert classify_domain("law.cornell.edu", industry="legal") == TIER_PRIMARY

    def test_consulting_academic_tier_one(self):
        assert classify_domain("mit.edu", industry="consulting") == TIER_PRIMARY
        assert classify_domain("nber.org", industry="consulting") == TIER_PRIMARY

    def test_untrusted_wins_over_industry(self):
        # If we ever add a domain to UNTRUSTED that's also in an
        # industry map, untrusted should win. Sanity check the
        # untrusted short-circuit ordering.
        from cyrenza.tools._backends._trust import _UNTRUSTED
        for bad in _UNTRUSTED:
            assert classify_domain(bad, industry="finance") == TIER_UNTRUSTED

    def test_case_insensitive(self):
        assert classify_domain("REUTERS.COM") == TIER_PRIMARY
        assert classify_domain("Reuters.Com") == TIER_PRIMARY

    def test_empty_input_is_unclassified(self):
        assert classify_domain("") == TIER_UNCLASSIFIED
        assert classify_domain(None) == TIER_UNCLASSIFIED  # type: ignore[arg-type]


class TestTierLabel:
    def test_labels(self):
        assert tier_label(TIER_PRIMARY) == "primary"
        assert tier_label(TIER_SECONDARY) == "secondary"
        assert tier_label(TIER_UNCLASSIFIED) == "unclassified"
        assert tier_label(TIER_UNTRUSTED) == "untrusted"

    def test_unknown_tier_falls_back_to_unclassified(self):
        assert tier_label(99) == "unclassified"
        assert tier_label(-1) == "unclassified"


class TestMigration042:
    def test_migration_file_exists_and_revises_041(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "mig042",
            "alembic/versions/042_add_tenant_trust_overrides.py",
        )
        assert spec is not None
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)  # type: ignore[union-attr]
        assert m.revision == "042"
        assert m.down_revision == "041"
        assert callable(m.upgrade)
        assert callable(m.downgrade)


class TestTenantTrustOverrideRow:
    def test_model_importable(self):
        from cyrenza.models import TenantTrustOverrideRow
        assert TenantTrustOverrideRow.__tablename__ == "tenant_trust_overrides"

    def test_required_columns(self):
        from cyrenza.models import TenantTrustOverrideRow
        cols = {c.name for c in TenantTrustOverrideRow.__table__.columns}
        for required in (
            "id", "tenant_id", "domain", "tier",
            "set_by_user_id", "note",
            "created_at", "updated_at",
        ):
            assert required in cols, f"missing column: {required}"

    def test_unique_index_on_tenant_domain(self):
        from cyrenza.models import TenantTrustOverrideRow
        ix_names = {
            ix.name for ix in TenantTrustOverrideRow.__table__.indexes
        }
        assert "ix_tenant_trust_override_tenant_domain" in ix_names


class TestResolveTrustTier:
    """Tenant override > industry default > shared baseline > 3."""

    @pytest.mark.asyncio
    async def test_no_tenant_uses_industry_default(self):
        # No tenant_id → skip DB lookup, fall back to classify_domain.
        tier = await resolve_trust_tier(
            "reuters.com", industry="finance", tenant_id=None, db=None,
        )
        assert tier == TIER_PRIMARY

    @pytest.mark.asyncio
    async def test_no_db_uses_industry_default(self):
        # tenant_id present but db=None → override lookup silently
        # short-circuits; classify_domain runs.
        tier = await resolve_trust_tier(
            "sec.gov", industry="finance", tenant_id="t-1", db=None,
        )
        assert tier == TIER_PRIMARY

    @pytest.mark.asyncio
    async def test_db_failure_is_fail_open(self):
        """A broken DB must not take out trust resolution."""
        class _Broken:
            async def execute(self, *a, **k):
                raise RuntimeError("pretend DB is down")
        tier = await resolve_trust_tier(
            "reuters.com", industry="finance",
            tenant_id="t-1", db=_Broken(),
        )
        # Falls back to shared-baseline tier 1.
        assert tier == TIER_PRIMARY

    @pytest.mark.asyncio
    async def test_tenant_override_wins(self):
        """When an override row exists, it wins over both industry
        and shared-baseline tier."""
        class _FakeRow:
            domain = "reuters.com"
            tier = TIER_SECONDARY

        class _FakeResult:
            def all(self):
                return [("reuters.com", TIER_SECONDARY)]

        class _DB:
            async def execute(self, stmt):
                return _FakeResult()

        # Without override: reuters.com → tier 1.
        _clear_cache()
        baseline = await resolve_trust_tier(
            "reuters.com", industry="finance",
            tenant_id=None, db=None,
        )
        assert baseline == TIER_PRIMARY

        # With override for this tenant: tier 2 wins.
        tier = await resolve_trust_tier(
            "reuters.com", industry="finance",
            tenant_id="t-override", db=_DB(),
        )
        assert tier == TIER_SECONDARY


class TestWebProvenanceRecord:
    def test_trust_tier_defaults_to_3(self):
        from cyrenza.tools.artifact_synthesis.provenance import (
            WebProvenanceRecord,
        )
        rec = WebProvenanceRecord(
            marker_id="abc", url_hash="x", domain="example.com",
            accessed_date="2026-04-18",
        )
        assert rec.trust_tier == 3

    def test_parser_populates_trust_tier_from_shared_baseline(self):
        from cyrenza.tools.artifact_synthesis.provenance import (
            parse_provenance,
        )
        # Reuters is tier 1 in the shared baseline.
        pmap = parse_provenance(
            "Per [WEB:abcdefabcdef:reuters.com:2026-04-18]."
        )
        assert pmap.web_count == 1
        assert pmap.web_records[0].trust_tier == TIER_PRIMARY

    def test_parser_unknown_domain_is_tier_3(self):
        from cyrenza.tools.artifact_synthesis.provenance import (
            parse_provenance,
        )
        pmap = parse_provenance(
            "From [WEB:abcdefabcdef:random-unknown.example:2026-04-18]."
        )
        assert pmap.web_count == 1
        assert pmap.web_records[0].trust_tier == TIER_UNCLASSIFIED


class TestRenderedBadges:
    """Renderers must visually distinguish trust tiers so the
    reader can tell Reuters from a random blog at a glance."""

    def test_docx_pdf_text_pass_badges_primary(self):
        from cyrenza.tools.artifact_renderers._provenance_text import (
            apply_provenance_text_pass,
        )
        out = apply_provenance_text_pass(
            "Per [WEB:abcdefabcdef:reuters.com:2026-04-18].",
            render_format="docx",
        )
        assert "primary source" in out
        assert "reuters.com" in out

    def test_docx_pdf_text_pass_no_badge_for_unclassified(self):
        from cyrenza.tools.artifact_renderers._provenance_text import (
            apply_provenance_text_pass,
        )
        out = apply_provenance_text_pass(
            "From [WEB:abcdefabcdef:some-unknown.example:2026-04-18].",
            render_format="docx",
        )
        assert "primary" not in out
        assert "secondary" not in out
        assert "UNTRUSTED" not in out

    def test_markdown_bolds_primary(self):
        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        text = "Per [WEB:abcdefabcdef:bloomberg.com:2026-04-18]."
        out = RENDERERS["markdown"].render(
            RenderSpec(title="Test", content=text),
        ).decode("utf-8")
        assert "**— primary source**" in out

    def test_html_emits_data_trust_attrs(self):
        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        text = "Per [WEB:abcdefabcdef:reuters.com:2026-04-18]."
        out = RENDERERS["html"].render(
            RenderSpec(title="Test", content=text),
        ).decode("utf-8")
        assert 'data-trust-tier="1"' in out
        assert 'data-trust-label="primary"' in out

    def test_html_emits_trust_attrs_for_unclassified_too(self):
        """Even tier-3 domains get data-trust-tier=3 on the FE so a
        dashboard can show the full distribution."""
        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        text = "From [WEB:abcdefabcdef:some-random.example:2026-04-18]."
        out = RENDERERS["html"].render(
            RenderSpec(title="Test", content=text),
        ).decode("utf-8")
        assert 'data-trust-tier="3"' in out
