"""Phase 7 Stage 8 — per-industry rollout gate tests.

Covers flag-naming conventions, gate resolution (default / opt-out /
scoped), rollout-state file integrity, and the wiring from
``create_artifact.execute`` through to ``phase7_active_for``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cyrenza.rollout.phase7 import (
    CANARY_MIN_DAYS,
    CANARY_MIN_TENANTS,
    DRIFT_THRESHOLD,
    INDUSTRIES,
    POST_FLIP_WATCH_DAYS,
    ROLLOUT_FLAG_NAMES,
    WORKLOAD_CONSECUTIVE_GREEN_NIGHTS,
    canary_checklist,
    industry_flag_name,
    phase7_active_for,
)


# ---------------------------------------------------------------------------
# Flag naming
# ---------------------------------------------------------------------------


def test_industries_covers_all_eight_domains():
    """The rollout module's industry list must match Domain.* 1:1 so no
    domain falls outside the gate."""
    from cyrenza.tools.artifact_synthesis.spec import Domain
    # Domain has a 'general' catch-all that we don't need to gate — it
    # means "no industry-specific tone"; Phase 7 templates don't target
    # it. Everything else must appear.
    expected = set(Domain.all()) - {"general"}
    assert set(INDUSTRIES) == expected, (
        f"rollout INDUSTRIES out of sync with Domain.*: "
        f"missing {expected - set(INDUSTRIES)}, "
        f"extra {set(INDUSTRIES) - expected}"
    )


def test_flag_names_follow_convention():
    for ind, flag in zip(INDUSTRIES, ROLLOUT_FLAG_NAMES):
        assert flag == f"phase7_{ind}_enabled"
        assert flag == industry_flag_name(ind)


def test_flag_names_are_unique():
    assert len(ROLLOUT_FLAG_NAMES) == len(set(ROLLOUT_FLAG_NAMES))


def test_eight_industries():
    assert len(INDUSTRIES) == 8
    assert len(ROLLOUT_FLAG_NAMES) == 8


# ---------------------------------------------------------------------------
# Policy constants
# ---------------------------------------------------------------------------


def test_policy_constants_are_reasonable():
    assert CANARY_MIN_TENANTS >= 1
    assert CANARY_MIN_DAYS >= 7          # at least one full week
    assert WORKLOAD_CONSECUTIVE_GREEN_NIGHTS >= 3
    assert POST_FLIP_WATCH_DAYS >= 7
    assert 0.0 < DRIFT_THRESHOLD < 0.2   # drift 5% range is sane


def test_canary_checklist_mentions_flag_and_thresholds():
    steps = canary_checklist("finance")
    joined = " \n".join(steps)
    assert "phase7_finance_enabled" in joined
    assert str(CANARY_MIN_DAYS) in joined
    assert str(WORKLOAD_CONSECUTIVE_GREEN_NIGHTS) in joined
    assert f"{DRIFT_THRESHOLD:.2f}" in joined
    # Check list has ≥ 5 steps (canary → flip → post-watch).
    assert len(steps) >= 5


# ---------------------------------------------------------------------------
# Gate resolution
# ---------------------------------------------------------------------------


class TestGate:
    @pytest.mark.asyncio
    async def test_defaults_true_when_no_tenant(self):
        assert await phase7_active_for("finance", tenant_id=None) is True
        assert await phase7_active_for("finance", tenant_id="") is True

    @pytest.mark.asyncio
    async def test_defaults_true_when_no_db(self):
        assert await phase7_active_for(
            "finance", tenant_id="t1", db=None,
        ) is True

    @pytest.mark.asyncio
    async def test_unknown_industry_defaults_true(self, db_session):
        assert await phase7_active_for(
            "some-unknown", tenant_id="t1", db=db_session,
        ) is True

    @pytest.mark.asyncio
    async def test_no_row_defaults_true(self, db_session):
        assert await phase7_active_for(
            "finance", tenant_id="tenant-fresh", db=db_session,
        ) is True

    @pytest.mark.asyncio
    async def test_disabled_row_returns_false(self, db_session):
        from cyrenza.models import TenantFeatureFlagRow

        db_session.add(TenantFeatureFlagRow(
            tenant_id="tenant-optout",
            flag_name="phase7_finance_enabled",
            enabled=False,
            scoped_agent_ids=[],
        ))
        await db_session.commit()

        assert await phase7_active_for(
            "finance", tenant_id="tenant-optout", db=db_session,
        ) is False

    @pytest.mark.asyncio
    async def test_enabled_row_no_scope_returns_true(self, db_session):
        from cyrenza.models import TenantFeatureFlagRow

        db_session.add(TenantFeatureFlagRow(
            tenant_id="tenant-optin",
            flag_name="phase7_legal_enabled",
            enabled=True,
            scoped_agent_ids=[],
        ))
        await db_session.commit()

        assert await phase7_active_for(
            "legal", tenant_id="tenant-optin", db=db_session,
        ) is True

    @pytest.mark.asyncio
    async def test_scoped_agents_only_enable_for_listed(self, db_session):
        from cyrenza.models import TenantFeatureFlagRow

        db_session.add(TenantFeatureFlagRow(
            tenant_id="tenant-scoped",
            flag_name="phase7_consulting_enabled",
            enabled=True,
            scoped_agent_ids=["strategy-development"],
        ))
        await db_session.commit()

        # Agent in scope → True
        assert await phase7_active_for(
            "consulting", tenant_id="tenant-scoped",
            db=db_session, agent_id="strategy-development",
        ) is True
        # Agent outside scope → False
        assert await phase7_active_for(
            "consulting", tenant_id="tenant-scoped",
            db=db_session, agent_id="benchmark-analysis",
        ) is False
        # No agent id → False (can't prove agent is in scope)
        assert await phase7_active_for(
            "consulting", tenant_id="tenant-scoped", db=db_session,
        ) is False


# ---------------------------------------------------------------------------
# Rollout state file
# ---------------------------------------------------------------------------


_STATE_PATH = Path("cyrenza/rollout/phase7_state.yaml")


def test_rollout_state_file_exists():
    assert _STATE_PATH.is_file(), f"missing {_STATE_PATH}"


def test_rollout_state_parses_as_yaml():
    data = yaml.safe_load(_STATE_PATH.read_text())
    assert isinstance(data, dict)
    assert "stages" in data
    assert "phase" in data
    assert data["phase"] == 7


def test_rollout_state_covers_all_eight_industries():
    data = yaml.safe_load(_STATE_PATH.read_text())
    stages = data.get("stages", {})
    for ind in INDUSTRIES:
        assert ind in stages, f"industry {ind!r} missing from rollout state"


def test_every_stage_has_valid_status():
    data = yaml.safe_load(_STATE_PATH.read_text())
    valid = {"PLANNED", "CANARY", "GLOBAL", "RETIRED"}
    for ind, entry in data["stages"].items():
        assert isinstance(entry, dict), f"stage entry for {ind} must be a mapping"
        assert entry.get("status") in valid, (
            f"{ind} has invalid status {entry.get('status')!r}"
        )


def test_rollout_state_references_runbook():
    data = yaml.safe_load(_STATE_PATH.read_text())
    assert data.get("runbook") == "cyrenza/rollout/phase7.py"
    assert data.get("flag_naming") == "phase7_<industry>_enabled"


# ---------------------------------------------------------------------------
# Call-site wiring (create_artifact consults the gate)
# ---------------------------------------------------------------------------


class TestCallSiteWiring:
    def test_create_artifact_imports_rollout_gate(self):
        src = Path("cyrenza/tools/create_artifact.py").read_text()
        assert "from cyrenza.rollout.phase7 import phase7_active_for" in src
        assert "stage4_active" in src

    def test_create_artifact_has_gated_off_log_path(self):
        src = Path("cyrenza/tools/create_artifact.py").read_text()
        assert "phase7_stage4_gated_off" in src

    def test_rollout_module_exports_stable_surface(self):
        # Intentional import test — surface the module contract.
        import cyrenza.rollout.phase7 as mod
        required = [
            "INDUSTRIES", "ROLLOUT_FLAG_NAMES", "industry_flag_name",
            "phase7_active_for", "canary_checklist",
            "CANARY_MIN_TENANTS", "CANARY_MIN_DAYS",
            "WORKLOAD_CONSECUTIVE_GREEN_NIGHTS", "POST_FLIP_WATCH_DAYS",
            "DRIFT_THRESHOLD",
        ]
        for name in required:
            assert hasattr(mod, name), f"rollout module missing {name}"
