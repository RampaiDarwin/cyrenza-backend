"""Accepted work becomes real DOCX/PDF bytes and inspectable claims."""

import copy
import io

import pytest

from cyrenza.cre.tabular_outputs import build_tabular_document


def _context():
    return {
        "tabular_id": "review", "tabular_version": 3, "title": "Lender terms", "production_ready": True,
        "columns": [{"column_id": "rate", "key": "rate", "label": "All-in rate", "data_type": "percent",
                     "mode": "deterministic_calculation", "calculation": {"operation": "add"},
                     "format": {"ranking": "lower"}},
                    {"column_id": "condition", "key": "condition", "label": "Conditions", "data_type": "text",
                     "mode": "analysis", "format": {}}],
        "rows": [
            {"row_id": name, "label": name, "values": {"rate": rate, "condition": "Subject to credit approval"},
             "cells": {"rate": {"cell_id": name + "rate", "revision_number": 2}},
             "sources": {"rate": [{"vault_file_id": name + "file", "filename": name + ".pdf", "page_number": 1,
                                    "source_hash": "a" * 64, "quoted_text": "Spread: 2.5% plus reference rate",
                                    "source_locator": {"page": 1}}]}}
            for name, rate in [("Bank A", 0.0625), ("Bank B", 0.07)]
        ],
        "firm_standard_evaluations": [{"row_id": "Bank B", "column_id": "rate", "rule_id": "rate-limit",
                                       "status": "failed", "severity": "advisory", "message": "Above target rate"}],
    }


@pytest.mark.parametrize("output_format", ["docx", "pdf"])
def test_documents_render_real_values_sources_and_claim_types(output_format):
    from cyrenza.tools._artifact_helpers import _should_run_synthesis
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec

    document = build_tabular_document([_context()], title="Financing comparison", options={"format": output_format})
    request = document["artifact"]
    assert not _should_run_synthesis(request)
    data = RENDERERS[output_format].render(RenderSpec(title=request["title"], content=request["content"],
                                                   sections=request["sections"]))
    if output_format == "docx":
        from docx import Document

        text = "\n".join(paragraph.text for paragraph in Document(io.BytesIO(data)).paragraphs)
    else:
        import fitz

        with fitz.open(stream=data, filetype="pdf") as pdf:
            text = "\n".join(page.get_text() for page in pdf)
    assert "0.0625" in text
    assert "Bank A.pdf" in text
    assert "Spread: 2.5% plus reference rate" in text
    assert "E1" in text
    assert document["manifest"]["claims"][0]["kind"] == "calculation"
    assert document["manifest"]["claims"][0]["cell"]["revision_number"] == 2
    assert document["manifest"]["claims"][1]["kind"] == "interpretation"
    assert not document["manifest"]["human_decision"]


def test_recommendation_uses_accepted_criterion_and_handles_ties_without_inventing_winner():
    context = _context()
    context["rows"][1]["values"]["rate"] = 0.0625
    options = {"kind": "recommendation", "ranking": {"tabular_id": "review", "column_key": "rate"}}
    result = build_tabular_document([context], title="Lender review", options=options)
    content = result["artifact"]["content"]
    assert "tie for the leading position" in content
    assert "not an overall investment or credit recommendation" in content
    context["columns"][0]["format"] = {}
    with pytest.raises(ValueError, match="accepted ranking"):
        build_tabular_document([context], title="Lender review", options=options)


def test_issue_register_is_scoped_to_real_recorded_checks_and_claims():
    result = build_tabular_document([_context()], title="Recorded matters", options={"kind": "issue_register"})
    assert "Above target rate" in result["artifact"]["content"]
    assert "rule rate-limit, E3" in result["artifact"]["content"]


def test_selected_schedule_keeps_values_and_source_claims_without_mutating_original():
    context = _context()
    original = copy.deepcopy(context)
    result = build_tabular_document([context], title="Selected terms", options={
        "selection": {"review": {"row_ids": ["Bank A"], "column_keys": ["rate"]}},
    })
    assert len(result["manifest"]["claims"]) == 1
    assert "Bank B" not in result["artifact"]["content"]
    assert context == original
    with pytest.raises(ValueError, match="unknown"):
        build_tabular_document([context], title="Invalid", options={"selection": {"review": {"row_ids": ["unknown"]}}})


@pytest.mark.asyncio
async def test_claims_persist_in_existing_artifact_provenance(db_session, mock_redis):
    from sqlalchemy import select

    from cyrenza.models import ArtifactProvenanceRow, ArtifactRow
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.professional_production import _retain_tabular_claims

    artifact = ArtifactRow(id="output", tenant_id="tenant", title="Terms", format="docx", storage_path="output.docx")
    db_session.add(artifact)
    await db_session.flush()
    ctx = ToolContext(tenant_id="tenant", workspace_id="workspace", user_id="user", db=db_session, redis=mock_redis)
    manifest = build_tabular_document([_context()], title="Terms", options={})["manifest"]
    await _retain_tabular_claims(ctx, artifact, manifest)
    await db_session.commit()
    rows = list((await db_session.scalars(select(ArtifactProvenanceRow))).all())
    assert len(rows) == 2
    assert rows[0].source_file_id == "Bank Afile"
    assert rows[0].provenance_detail["reference"] == "E1"
    assert rows[0].provenance_detail["cell"]["revision_number"] == 2
    assert artifact.metadata_["tabular_document"] == manifest
