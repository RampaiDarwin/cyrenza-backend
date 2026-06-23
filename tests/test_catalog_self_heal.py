"""Self-healing catalog seed.

The upsert loop in ``seed_catalog_workflows`` only ever adds or updates.
Before this, a workflow removed from disk (e.g. the CRE-refocus chop that
archived 10 CRE procedures + 183 non-CRE ones) lingered as a stale
``status='active'`` catalog row — still shown in the gallery, still
424-ing on run — until a manual DB cleanup. The reconcile pass closes
that gap: any catalog row whose YAML is gone is flipped to
``status='archived'`` on the next seed. Reversible (status flip, not
delete; the gallery filters ``status == 'active'``), and skipped whenever
any YAML failed to parse so a transient bad edit can't archive good rows.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from cyrenza.models import WorkflowRow
from cyrenza.workflows import catalog_loader as cl
from cyrenza.workflows.catalog_loader import (
    PLATFORM_TENANT_ID,
    PLATFORM_USER_ID,
    PLATFORM_WORKSPACE_ID,
    seed_catalog_workflows,
)

GHOST_ID = "commercial_real_estate.underwriting.ghost-procedure"
# A workflow that genuinely ships on disk — used to prove the reconcile
# never touches live rows.
LIVE_ID = "commercial_real_estate.debt_placement.draft-credit-memo"


def _plant_ghost(db_session) -> None:
    """Insert a catalog row with no backing YAML."""
    db_session.add(WorkflowRow(
        id=GHOST_ID,
        tenant_id=PLATFORM_TENANT_ID,
        workspace_id=PLATFORM_WORKSPACE_ID,
        created_by=PLATFORM_USER_ID,
        name="Ghost Procedure",
        description="x" * 60,
        status="active",
        is_catalog_entry=True,
        catalog_vertical="commercial_real_estate",
        catalog_practice_area="underwriting",
        catalog_deliverable_type="memo",
    ))


@pytest.mark.asyncio
async def test_first_seed_lands_cre_catalog_with_nothing_to_archive(db_session):
    summary = await seed_catalog_workflows(db_session)
    await db_session.commit()
    # The live CRE catalog (post-chop) is 13 procedures; floor-guard at 13.
    assert summary["inserted"] >= 13, summary
    # A clean first seed against an empty DB has nothing stale to archive.
    assert summary["archived"] == 0, summary


@pytest.mark.asyncio
async def test_reseed_archives_row_whose_yaml_is_gone(db_session):
    await seed_catalog_workflows(db_session)
    await db_session.commit()

    _plant_ghost(db_session)
    await db_session.commit()

    summary = await seed_catalog_workflows(db_session)
    await db_session.commit()

    assert summary["archived"] == 1, summary

    ghost = await db_session.get(WorkflowRow, GHOST_ID)
    assert ghost is not None
    assert ghost.status == "archived"  # hidden from the gallery, not deleted

    live = await db_session.get(WorkflowRow, LIVE_ID)
    assert live is not None
    assert live.status == "active"  # a real on-disk workflow is untouched


@pytest.mark.asyncio
async def test_reconcile_skipped_when_any_yaml_fails_to_parse(db_session, monkeypatch):
    """A transient bad edit (one YAML fails to parse) must NOT archive
    good rows — we can't distinguish a deleted workflow from one whose
    YAML is momentarily broken, so the safe move is to leave every row
    alone until the parse is clean again."""
    await seed_catalog_workflows(db_session)
    await db_session.commit()

    _plant_ghost(db_session)
    await db_session.commit()

    real_iter = cl._iter_catalog_yamls

    def _iter_with_one_bad():
        yield from real_iter()
        yield Path("/nonexistent/definitely_not_a_real_catalog_file.yaml")

    monkeypatch.setattr(cl, "_iter_catalog_yamls", _iter_with_one_bad)

    summary = await seed_catalog_workflows(db_session)
    await db_session.commit()

    assert summary["failed"] >= 1, summary
    assert summary["archived"] == 0, "reconcile must be skipped on parse failure"

    ghost = await db_session.get(WorkflowRow, GHOST_ID)
    assert ghost.status == "active"  # NOT archived — reconcile was skipped
