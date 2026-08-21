"""CoStar is a first-class CRE evidence source, not a generic web citation."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from cyrenza.tools.artifact_synthesis.provenance import (
    SOURCE_TYPE_COSTAR,
    parse_provenance,
    replace_markers,
)

MARKER = "[COSTAR:atlantic-quarter:2026-08-13]"


def test_costar_marker_parses_and_renders_as_cre_native_evidence():
    content = f"Market rent is R210/sqm {MARKER}."
    pmap = parse_provenance(content)

    assert pmap.costar_count == 1
    assert pmap.count == 1
    record = pmap.costar_records[0]
    assert record.provider == "costar"
    assert record.resource_id == "atlantic-quarter"
    assert record.qualifier == "2026-08-13"
    assert record.source_type == SOURCE_TYPE_COSTAR
    assert pmap.get(record.marker_id) is record
    assert list(pmap.all_records()) == [record]

    rendered = replace_markers(content, pmap, render_format="test")
    assert "[CS1]" in rendered
    assert "[COSTAR:" not in rendered


@pytest.mark.asyncio
async def test_costar_marker_persists_with_provider_detail(db_session):
    from cyrenza.models import ArtifactProvenanceRow
    from cyrenza.tools._artifact_persistence import persist_artifact

    ctx = SimpleNamespace(
        tenant_id="tenant-costar-provenance",
        workspace_id="workspace-costar-provenance",
        conversation_id="conversation-costar-provenance",
        deal_id="deal-costar-provenance",
        message_id="message-costar-provenance",
        agent_industry="commercial_real_estate",
        tool_results_this_turn={
            "market_data": [{
                "provider": "costar",
                "resource_id": "atlantic-quarter",
                "display_name": "Atlantic Quarter",
                "qualifier": "2026-08-13",
                "citation": MARKER,
            }],
        },
        db=db_session,
    )
    await persist_artifact(
        ctx=ctx,
        artifact_id="artifact-costar-provenance",
        title="Atlantic Quarter Market Evidence",
        fmt="markdown",
        storage_path="artifacts/atlantic-quarter.md",
        download_url=None,
        file_bytes=b"market evidence",
        content=f"Market rent is R210/sqm {MARKER}.",
        args={},
        synthesis_used=False,
        synthesis_result=None,
        review_status="not_reviewed",
        reviewer_model_used=None,
        review_issues_payload=None,
        review_retry_count_value=0,
        prov_resolution_report=None,
    )
    await db_session.flush()

    rows = list((await db_session.scalars(
        select(ArtifactProvenanceRow).where(
            ArtifactProvenanceRow.artifact_id == "artifact-costar-provenance",
        )
    )).all())
    assert len(rows) == 1
    row = rows[0]
    assert row.source_type == SOURCE_TYPE_COSTAR
    assert row.source_file_id == "atlantic-quarter"
    assert row.provenance_detail["provider"] == "costar"
    assert row.provenance_detail["resource_id"] == "atlantic-quarter"
    assert row.provenance_detail["qualifier"] == "2026-08-13"
    assert row.provenance_detail["display_name"] == "Atlantic Quarter"
