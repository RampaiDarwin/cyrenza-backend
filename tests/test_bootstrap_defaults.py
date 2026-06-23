"""Tests for T-AE Phase 1 P1.3 + P1.4 tenant-bootstrap seeding.

Covers:

* house-style seed installs the expected FirmHouseStyleRow with
  industry-appropriate content.
* workflow-library seed installs one WorkflowRow + one
  WorkflowRevisionRow per default workflow with validated spec.
* bootstrap is idempotent — re-running does not duplicate rows.
* bootstrap with no industries returns an empty result without error.
* bootstrap without workspace + user skips workflow installation.
* unknown industries are filtered out silently.
* bootstrap never raises — errors surface via BootstrapResult.errors.
"""

from __future__ import annotations

import pytest

from cyrenza.models import (
    FirmHouseStyleRow,
    TenantRow,
    UserRow,
    WorkflowRevisionRow,
    WorkflowRow,
    WorkspaceRow,
)
from cyrenza.rollout.bootstrap import (
    SUPPORTED_INDUSTRIES,
    BootstrapResult,
    install_defaults_for_tenant,
)


@pytest.fixture
async def tenant_fixture(db_session):
    """Create a tenant + user + workspace and yield the ids."""
    tenant_id = "tenant-bootstrap-test"
    user_id = "user-bootstrap-test"
    workspace_id = "workspace-bootstrap-test"

    db_session.add(
        TenantRow(
            id=tenant_id,
            name="Test Tenant",
            slug="test-tenant",
            enabled_industries=["legal"],
        )
    )
    db_session.add(
        UserRow(
            id=user_id,
            tenant_id=tenant_id,
            email="test@example.com",
            username="tester",
            password_hash="x",
            role="admin",
            status="active",
        )
    )
    db_session.add(
        WorkspaceRow(
            id=workspace_id,
            tenant_id=tenant_id,
            name="Default Workspace",
            slug="default",
            owner_id=user_id,
            is_personal=True,
        )
    )
    await db_session.commit()

    yield {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "workspace_id": workspace_id,
    }


@pytest.mark.asyncio
async def test_supported_industries_covers_eight_verticals():
    """SUPPORTED_INDUSTRIES must cover the platform's 8 core verticals."""
    expected = {
        "legal", "finance", "insurance", "commercial_real_estate",
        "residential_real_estate", "consulting", "marketing", "business",
    }
    assert set(SUPPORTED_INDUSTRIES) == expected


@pytest.mark.asyncio
async def test_house_style_installed_for_legal_tenant(db_session, tenant_fixture):
    """A legal tenant gets the legal house-style seed."""
    from sqlalchemy import select

    result = await install_defaults_for_tenant(
        tenant_id=tenant_fixture["tenant_id"],
        industries=["legal"],
        session=db_session,
        workspace_id=tenant_fixture["workspace_id"],
        user_id=tenant_fixture["user_id"],
    )
    await db_session.commit()

    assert isinstance(result, BootstrapResult)
    assert result.house_style_installed is True
    assert result.house_style_skipped_existing is False

    row = (
        await db_session.execute(
            select(FirmHouseStyleRow).where(
                FirmHouseStyleRow.tenant_id == tenant_fixture["tenant_id"]
            )
        )
    ).scalar_one()

    # Legal seed cites Bluebook citation style + the opinion-letter
    # disclaimer. If the seed file changes, this test points at it.
    assert "Bluebook" in (row.drafting_conventions or {}).get("citation_style", "")
    assert "opinion_letter" in (row.boilerplate_disclaimers or {})


@pytest.mark.asyncio
async def test_workflows_installed_for_legal_tenant(db_session, tenant_fixture):
    """A legal tenant gets the legal workflow library installed."""
    from sqlalchemy import select

    result = await install_defaults_for_tenant(
        tenant_id=tenant_fixture["tenant_id"],
        industries=["legal"],
        session=db_session,
        workspace_id=tenant_fixture["workspace_id"],
        user_id=tenant_fixture["user_id"],
    )
    await db_session.commit()

    # Legal workflow library ships 4 workflows (see
    # cyrenza/agents/definitions/_defaults/workflows/legal/workflows.yaml).
    assert result.workflows_installed == 4
    assert result.workflows_skipped_existing == 0

    workflows = (
        await db_session.execute(
            select(WorkflowRow).where(
                WorkflowRow.tenant_id == tenant_fixture["tenant_id"]
            )
        )
    ).scalars().all()
    assert len(workflows) == 4

    # Each workflow has a matching revision 1.
    for wf in workflows:
        rev = (
            await db_session.execute(
                select(WorkflowRevisionRow).where(
                    WorkflowRevisionRow.workflow_id == wf.id
                )
            )
        ).scalars().all()
        assert len(rev) == 1
        assert rev[0].revision_number == 1
        assert rev[0].spec.get("agent_id")  # spec present + has agent_id
        assert wf.current_revision_id == rev[0].id


@pytest.mark.asyncio
async def test_bootstrap_is_idempotent(db_session, tenant_fixture):
    """Re-running bootstrap skips existing rows instead of duplicating."""
    from sqlalchemy import func, select

    # First run — installs.
    r1 = await install_defaults_for_tenant(
        tenant_id=tenant_fixture["tenant_id"],
        industries=["legal"],
        session=db_session,
        workspace_id=tenant_fixture["workspace_id"],
        user_id=tenant_fixture["user_id"],
    )
    await db_session.commit()
    assert r1.workflows_installed == 4
    assert r1.house_style_installed is True

    # Second run — skips.
    r2 = await install_defaults_for_tenant(
        tenant_id=tenant_fixture["tenant_id"],
        industries=["legal"],
        session=db_session,
        workspace_id=tenant_fixture["workspace_id"],
        user_id=tenant_fixture["user_id"],
    )
    await db_session.commit()
    assert r2.house_style_skipped_existing is True
    assert r2.house_style_installed is False
    assert r2.workflows_installed == 0
    assert r2.workflows_skipped_existing == 4

    # Row counts unchanged.
    hs_count = (
        await db_session.execute(
            select(func.count()).select_from(FirmHouseStyleRow).where(
                FirmHouseStyleRow.tenant_id == tenant_fixture["tenant_id"]
            )
        )
    ).scalar()
    wf_count = (
        await db_session.execute(
            select(func.count()).select_from(WorkflowRow).where(
                WorkflowRow.tenant_id == tenant_fixture["tenant_id"]
            )
        )
    ).scalar()
    assert hs_count == 1
    assert wf_count == 4


@pytest.mark.asyncio
async def test_bootstrap_no_industries_returns_empty(db_session, tenant_fixture):
    """A tenant with no industries gets nothing installed but no error."""
    result = await install_defaults_for_tenant(
        tenant_id=tenant_fixture["tenant_id"],
        industries=[],
        session=db_session,
        workspace_id=tenant_fixture["workspace_id"],
        user_id=tenant_fixture["user_id"],
    )
    assert result.house_style_installed is False
    assert result.workflows_installed == 0
    assert result.industries_considered == []
    assert result.errors == []


@pytest.mark.asyncio
async def test_bootstrap_without_workspace_skips_workflows(db_session, tenant_fixture):
    """Without workspace_id + user_id, workflow install is skipped cleanly."""
    result = await install_defaults_for_tenant(
        tenant_id=tenant_fixture["tenant_id"],
        industries=["legal"],
        session=db_session,
        workspace_id=None,
        user_id=None,
    )
    await db_session.commit()
    # House style still installs (only needs tenant_id).
    assert result.house_style_installed is True
    # Workflows skipped because no workspace + user context.
    assert result.workflows_installed == 0
    assert result.workflows_skipped_existing == 0


@pytest.mark.asyncio
async def test_bootstrap_unknown_industries_filtered(db_session, tenant_fixture):
    """Unknown industries silently filtered out; supported ones still seed."""
    result = await install_defaults_for_tenant(
        tenant_id=tenant_fixture["tenant_id"],
        industries=["unknown_vertical", "legal", "fake_industry"],
        session=db_session,
        workspace_id=tenant_fixture["workspace_id"],
        user_id=tenant_fixture["user_id"],
    )
    await db_session.commit()
    assert result.industries_considered == ["legal"]
    assert result.house_style_installed is True
    assert result.workflows_installed == 4


@pytest.mark.asyncio
async def test_multi_industry_tenant_installs_workflows_per_industry(
    db_session, tenant_fixture
):
    """A multi-industry tenant gets workflows for each industry + one house style."""
    from sqlalchemy import select

    result = await install_defaults_for_tenant(
        tenant_id=tenant_fixture["tenant_id"],
        industries=["legal", "finance"],
        session=db_session,
        workspace_id=tenant_fixture["workspace_id"],
        user_id=tenant_fixture["user_id"],
    )
    await db_session.commit()

    # House style installed once (first industry = legal).
    assert result.house_style_installed is True

    # Workflows installed for both industries.
    # Legal = 4, Finance = 4 → total 8.
    assert result.workflows_installed == 8

    workflows = (
        await db_session.execute(
            select(WorkflowRow).where(
                WorkflowRow.tenant_id == tenant_fixture["tenant_id"]
            )
        )
    ).scalars().all()
    assert len(workflows) == 8


@pytest.mark.asyncio
async def test_all_industry_defaults_load_cleanly():
    """Every industry's house-style + workflow-library YAML parses +
    workflow specs validate against WorkflowSpec."""
    from cyrenza.models import WorkflowSpec
    from cyrenza.rollout.bootstrap import (
        _load_house_style_yaml,
        _load_workflow_library_yaml,
    )

    for industry in SUPPORTED_INDUSTRIES:
        house_style = _load_house_style_yaml(industry)
        assert house_style is not None, f"missing house style for {industry}"
        assert "drafting_conventions" in house_style
        assert "boilerplate_disclaimers" in house_style

        workflows = _load_workflow_library_yaml(industry)
        assert workflows, f"no workflows for {industry}"

        for wf in workflows:
            name = wf.get("name", "").strip()
            assert name, f"workflow missing name in {industry}"
            spec_payload = wf.get("spec") or {}
            # Validates — raises if invalid.
            WorkflowSpec(**spec_payload)
