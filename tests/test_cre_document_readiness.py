"""Readiness must be produced by the document system, not written by hand."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest


def _fixture_manifest() -> Path:
    return (
        Path(__file__).parent / "fixtures" / "document_intelligence"
        / "manifest.json"
    )


def test_static_sources_do_not_masquerade_as_executed_observations() -> None:
    from cyrenza.quality.document_readiness import evaluate_document_corpus

    report = evaluate_document_corpus(_fixture_manifest())

    assert report.executed_case_count == 0
    assert report.executed_real_permissioned_case_count == 0
    assert report.diagnostic_metrics["classification_accuracy"] is None
    assert report.diagnostic_metrics["field_precision"] is None
    assert report.real_permissioned_case_count == 0
    assert report.production_ready is False
    assert report.corpus_gaps
    assert "offering_memorandum" in report.corpus_gaps[0]
    assert len(report.family_readiness) == 33
    assert all(
        family.promotion_status == "modeled"
        for family in report.family_readiness
    )


@pytest.mark.asyncio
async def test_corpus_executes_the_actual_production_interpreter() -> None:
    from cyrenza.quality.document_execution import execute_document_corpus

    execution = await execute_document_corpus(_fixture_manifest())
    report = execution.report

    assert report.executed_case_count == 4
    assert report.executed_real_permissioned_case_count == 0
    assert report.diagnostic_metrics == {
        "classification_accuracy": 1.0,
        "classification_autonomy_rate": 1.0,
        "field_precision": 1.0,
        "field_recall": 1.0,
        "numeric_accuracy": 1.0,
        "source_localization_accuracy": 1.0,
        "admission_accuracy": 1.0,
        "review_routing_accuracy": 1.0,
        "silent_false_admission_count": 0,
        "exception_rate": 0.5,
        "zero_intervention_rate": 0.5,
        "hierarchy_resolution_accuracy": 1.0,
        "average_review_minutes": None,
    }
    assert all(
        case["observed"]["execution"]["pipeline_version"]
        == "document-production-v1"
        for case in execution.cases
    )
    loan = next(case for case in execution.cases if case["document_kind"] == "loan_agreement")
    covenant = next(
        candidate for candidate in loan["observed"]["candidates"]
        if candidate["canonical_key"] == "loan.covenants"
    )
    assert covenant["requires_review"] is True
    assert covenant["admitted"] is False
    amendment = next(
        case for case in execution.cases
        if case["document_kind"] == "lease_amendment"
    )
    assert amendment["observed"]["relationship"] == {
        "relationship_type": "amends",
        "target_document_kind": "lease",
    }


def test_real_case_requires_permission_and_adjudication(tmp_path: Path) -> None:
    from cyrenza.quality.document_readiness import evaluate_document_corpus

    case = _real_case(tmp_path)
    del case["source_document"]["permission_reference"]
    manifest = _write_manifest(tmp_path, case)

    with pytest.raises(ValueError, match="permission reference"):
        evaluate_document_corpus(manifest)


def test_public_contract_party_nouns_do_not_become_labeled_identity_facts() -> None:
    from cyrenza.cre.document_interpretation import _find_labeled_values
    from cyrenza.cre.evidence_contracts import evidence_contract

    tenant = evidence_contract("lease").field("lease.tenant_name")
    assert tenant is not None
    assert _find_labeled_values("Tenant: Nuance Communications, Inc.", tenant) == [
        ("Nuance Communications, Inc.", "Tenant: Nuance Communications, Inc."),
    ]
    assert _find_labeled_values("Tenant shall pay Base Rent when due.", tenant) == []
    assert _find_labeled_values("Tenant is not in default under this Lease.", tenant) == []


def test_unexecuted_real_case_is_excluded_from_empirical_metrics(
    tmp_path: Path,
) -> None:
    from cyrenza.quality.document_readiness import evaluate_document_corpus

    case = _real_case(tmp_path)
    case.pop("observed")
    report = evaluate_document_corpus(_write_manifest(tmp_path, case))

    assert report.real_permissioned_case_count == 1
    assert report.executed_real_permissioned_case_count == 0
    assert report.unexecuted_real_permissioned_case_count == 1
    assert report.field_precision is None
    assert "no source-bound production execution" in report.corpus_gaps[0]


def test_source_bound_wrong_admission_reduces_empirical_metrics(
    tmp_path: Path,
) -> None:
    from cyrenza.quality.document_readiness import evaluate_document_corpus

    case = _real_case(tmp_path)
    report = evaluate_document_corpus(_write_manifest(tmp_path, case))

    assert report.executed_real_permissioned_case_count == 1
    assert report.field_precision == 0.0
    assert report.field_recall == 0.0
    assert report.numeric_accuracy == 0.0
    assert report.source_localization_accuracy == 0.0
    assert report.silent_false_admission_count == 1
    rent_roll = next(
        row for row in report.family_readiness
        if row.document_kind == "rent_roll"
    )
    assert rent_roll.promotion_status == "empirical_evaluation"
    assert rent_roll.production_ready is False


@pytest.mark.asyncio
async def test_execution_rejects_source_hash_drift(tmp_path: Path) -> None:
    from cyrenza.quality.document_execution import execute_document_corpus

    case = _real_case(tmp_path)
    case.pop("observed")
    case["source_document"]["sha256"] = "0" * 64

    with pytest.raises(ValueError, match="source hash mismatch"):
        await execute_document_corpus(_write_manifest(tmp_path, case))


def _write_manifest(tmp_path: Path, case: dict) -> Path:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": "document-readiness-v1", "cases": [case],
    }))
    return manifest


def _real_case(tmp_path: Path) -> dict:
    source = tmp_path / "permissioned-rent-roll.csv"
    source.write_text(
        "Tenant,Monthly Base Rent\nNorth Quay Market,R125000\n",
        encoding="utf-8",
    )
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    return {
        "id": "permissioned-rent-roll-1",
        "source_kind": "real_permissioned",
        "source_document": {
            "path": source.name,
            "sha256": source_hash,
            "permission_reference": "design-partner-data-agreement-1",
        },
        "ground_truth": {
            "reviewer_id": "cre-reviewer-1",
            "adjudicated_at": "2026-08-24T10:00:00Z",
            "representation_version": "document-graph-v1",
            "evidence_contract_version": "2026-08-31.1",
        },
        "document_kind": "rent_roll",
        "deal_type": "acquisition",
        "asset_class": "office",
        "conditions": ["digital", "table_heavy"],
        "expected": {
            "document_kind": "rent_roll",
            "fields": [{
                "canonical_key": "lease.base_rent_monthly",
                "value": 125000.0,
                "source_node_id": "table:1:row:2:cell:2",
                "admitted": True,
                "requires_review": False,
            }],
        },
        # This is a saved execution-result fixture for metric failure testing;
        # execute_document_corpus always replaces it from source bytes.
        "observed": {
            "document_kind": "rent_roll",
            "classification_requires_confirmation": False,
            "candidates": [{
                "canonical_key": "lease.base_rent_monthly",
                "value": 152000.0,
                "source_node_id": "table:1:row:3:cell:2",
                "admitted": True,
                "requires_review": False,
            }],
            "exceptions": [],
            "review_minutes": 1.0,
            "execution": {
                "pipeline_version": "document-production-v1",
                "source_sha256": source_hash,
                "interpretation_run_id": "saved-execution-run-1",
            },
        },
    }
