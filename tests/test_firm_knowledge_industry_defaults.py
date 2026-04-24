"""Per-industry firm-knowledge default tests (T-AE Phase 0 P0.2).

Verifies the industry-aware fallback in
``cyrenza.knowledge.policies.get_tenant_settings``:

  * Tenants with no ``TenantQuotaRow`` fall through to the industry
    default instead of the prior hardcoded ``False``.
  * Legal / Finance / Insurance tenants default ``auto_index=False``
    (conservative for ethical-wall + MNPI posture).
  * CRE / Residential / Consulting / Business / Marketing tenants
    default ``auto_index=True`` (moat-building).
  * Mixed-industry tenants: the conservative rule wins. A firm doing
    both Legal and CRE defaults OFF.
  * Unrecognised industries default OFF (safe).
  * Once a ``TenantQuotaRow`` exists, it is the source of truth.

These tests exercise the pure helper
(:func:`industry_default_auto_index`) and the async resolver
(:func:`get_tenant_settings`) end-to-end against the in-memory SQLite
session provided by conftest.
"""
from __future__ import annotations

import pytest

from cyrenza.knowledge.policies import (
    get_tenant_settings,
    industry_default_auto_index,
    industry_default_auto_index_reason,
)
from cyrenza.models import TenantQuotaRow, TenantRow


# ---------------------------------------------------------------------------
# Pure helper — no DB touch.
# ---------------------------------------------------------------------------


def test_industry_default_off_when_no_industries():
    assert industry_default_auto_index([]) is False
    assert industry_default_auto_index(None) is False
    assert industry_default_auto_index_reason([]) == (
        "industry_default_off_no_industry"
    )


@pytest.mark.parametrize("industry", ["legal", "finance", "insurance"])
def test_industry_default_off_for_conservative_industries(industry):
    assert industry_default_auto_index([industry]) is False
    assert industry_default_auto_index_reason([industry]).startswith(
        "industry_default_off_conservative:"
    )


@pytest.mark.parametrize("industry", [
    "commercial_real_estate",
    "residential_real_estate",
    "consulting",
    "business",
    "marketing",
])
def test_industry_default_on_for_permissive_industries(industry):
    assert industry_default_auto_index([industry]) is True
    assert industry_default_auto_index_reason([industry]).startswith(
        "industry_default_on_permissive:"
    )


def test_mixed_conservative_plus_permissive_defaults_off():
    """Conservative wins — a firm doing both Legal and CRE gets OFF."""
    mixed = ["legal", "commercial_real_estate"]
    assert industry_default_auto_index(mixed) is False
    reason = industry_default_auto_index_reason(mixed)
    assert reason.startswith("industry_default_off_conservative:")
    assert "legal" in reason


def test_multiple_conservative_industries_listed_in_reason():
    mixed = ["legal", "finance"]
    reason = industry_default_auto_index_reason(mixed)
    assert reason == "industry_default_off_conservative:finance,legal"


def test_unrecognised_industry_defaults_off():
    assert industry_default_auto_index(["totally_new_vertical"]) is False
    assert industry_default_auto_index_reason(["totally_new_vertical"]) == (
        "industry_default_off_unrecognised_industry"
    )


# ---------------------------------------------------------------------------
# Async resolver — exercises the DB path.
# ---------------------------------------------------------------------------


async def _seed_tenant(
    db_session, tenant_id: str, *, industries: list[str],
) -> TenantRow:
    """Insert a TenantRow with the given ``enabled_industries``."""
    t = TenantRow(
        id=tenant_id,
        name=f"Test {tenant_id}",
        slug=tenant_id,
        enabled_industries=industries,
    )
    db_session.add(t)
    await db_session.flush()
    return t


@pytest.mark.asyncio
async def test_resolver_uses_industry_default_when_quota_row_missing_legal(
    db_session,
):
    await _seed_tenant(db_session, "t-legal-01", industries=["legal"])
    settings = await get_tenant_settings(tenant_id="t-legal-01", db=db_session)
    assert settings.auto_index is False
    assert settings.resolved_default_reason == (
        "industry_default_off_conservative:legal"
    )


@pytest.mark.asyncio
async def test_resolver_uses_industry_default_when_quota_row_missing_cre(
    db_session,
):
    await _seed_tenant(
        db_session, "t-cre-01", industries=["commercial_real_estate"],
    )
    settings = await get_tenant_settings(tenant_id="t-cre-01", db=db_session)
    assert settings.auto_index is True
    assert settings.resolved_default_reason == (
        "industry_default_on_permissive:commercial_real_estate"
    )


@pytest.mark.asyncio
async def test_resolver_respects_existing_quota_row_over_industry_default(
    db_session,
):
    """If a TenantQuotaRow exists, it is the source of truth — even when
    the industry default would suggest a different value."""
    await _seed_tenant(db_session, "t-cre-02", industries=["commercial_real_estate"])
    # CRE default would be True, but the tenant explicitly disabled it.
    db_session.add(TenantQuotaRow(
        tenant_id="t-cre-02",
        firm_knowledge_auto_index=False,
    ))
    await db_session.flush()
    settings = await get_tenant_settings(tenant_id="t-cre-02", db=db_session)
    assert settings.auto_index is False
    assert settings.resolved_default_reason == "tenant_quota_row"


@pytest.mark.asyncio
async def test_resolver_mixed_industries_conservative_wins(db_session):
    await _seed_tenant(
        db_session,
        "t-mixed-01",
        industries=["legal", "commercial_real_estate"],
    )
    settings = await get_tenant_settings(
        tenant_id="t-mixed-01", db=db_session,
    )
    assert settings.auto_index is False
    assert settings.resolved_default_reason.startswith(
        "industry_default_off_conservative:"
    )
    assert "legal" in settings.resolved_default_reason


@pytest.mark.asyncio
async def test_resolver_unknown_tenant_safe_default_off(db_session):
    """Tenant not in DB → safe fallback ``auto_index=False``."""
    settings = await get_tenant_settings(
        tenant_id="no-such-tenant", db=db_session,
    )
    assert settings.auto_index is False
    # Reason is industry_default_off_no_industry (empty industry list
    # from the no-tenant-row path), not fallback_lookup_error.
    assert settings.resolved_default_reason == (
        "industry_default_off_no_industry"
    )
