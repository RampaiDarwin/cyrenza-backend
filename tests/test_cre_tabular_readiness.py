"""Empirical promotion boundaries for CRE Tabular work."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cyrenza.quality.tabular_readiness import evaluate_tabular_corpus
from cyrenza.quality.tabular_run_evidence import compare_tabular_context_observations


def _real_case(index: int, *, context_kind: str = "deal") -> dict:
    return {
        "id": f"real-rent-roll-{index}-{context_kind}",
        "source_kind": "real_permissioned",
        "family": "rent_roll_reconciliation",
        "context_kind": context_kind,
        "deal_type": "acquisition" if context_kind == "deal" else None,
        "row_subject_type": "tenant",
        "source_package": {
            "held_out": True,
            "permission_reference": f"permission-{index}",
            "sha256": [f"{index:064x}"],
        },
        "adjudication": {
            "reviewer_id": "cre-reviewer",
            "adjudicated_at": "2026-08-27T12:00:00Z",
        },
        "expected": {
            "subject_count": 10,
            "material_cell_count": 50,
            "authority_check_count": 2,
            "calculation_check_count": 5,
            "standard_check_count": 2,
        },
        "observed": {
            "subject_count": 10,
            "correct_subject_count": 10,
            "correct_material_cell_count": 50,
            "source_supported_cell_count": 50,
            "silent_false_admission_count": 0,
            "correct_authority_check_count": 2,
            "correct_calculation_check_count": 5,
            "correct_standard_check_count": 2,
            "output_produced": True,
            "professional_accepted": True,
            "first_pass_accepted": True,
            "review_minutes": 5,
            "execution": {
                "engine_version": "tabular-production-v1",
                "run_id": f"run-{index}-{context_kind}",
                "professional_result_fingerprint": hashlib.sha256(
                    f"professional-result-{index}".encode()
                ).hexdigest(),
            },
        },
    }


def test_generated_tabular_cases_never_establish_production_readiness() -> None:
    report = evaluate_tabular_corpus(Path("tests/fixtures/tabular/manifest.json"))
    assert report.case_count == 2
    assert report.fixture_case_count == 2
    assert report.real_permissioned_case_count == 0
    assert report.production_ready is False
    assert report.family_readiness[0].promotion_status == "modeled"
    assert "No permissioned" in report.corpus_gaps[0]


def test_self_reported_measurements_cannot_grant_production_readiness(tmp_path: Path) -> None:
    manifest = tmp_path / "tabular.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "tabular-readiness-v2",
                "cases": [
                    _real_case(index, context_kind=context_kind)
                    for index in range(1, 11)
                    for context_kind in ("independent", "deal")
                ],
            }
        ),
        encoding="utf-8",
    )
    report = evaluate_tabular_corpus(manifest)
    assert report.production_ready is False
    assert report.metrics["material_cell_accuracy"] == 1.0
    assert report.family_readiness[0].promotion_status == "thresholds_met_unverified"


def test_real_cases_fail_closed_without_permission_and_execution_receipts(tmp_path: Path) -> None:
    case = _real_case(1)
    case["source_package"]["permission_reference"] = ""
    manifest = tmp_path / "invalid.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "tabular-readiness-v2",
                "cases": [case],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="permission reference"):
        evaluate_tabular_corpus(manifest)


@pytest.mark.parametrize(("field", "value"), [
    ("correct_material_cell_count", 51), ("subject_count", -1),
    ("correct_subject_count", 10.5), ("review_minutes", float("nan")),
    ("review_minutes", -1), ("output_produced", "true"),
])
def test_invalid_measurements_fail_closed(tmp_path: Path, field, value) -> None:
    case = _real_case(1)
    case["observed"][field] = value
    manifest = tmp_path / "invalid.json"
    manifest.write_text(json.dumps({"schema_version": "tabular-readiness-v2", "cases": [case]}))
    with pytest.raises(ValueError):
        evaluate_tabular_corpus(manifest)


def test_empty_populations_and_extra_subjects_do_not_count_as_success(tmp_path: Path) -> None:
    cases = [_real_case(index) for index in range(1, 11)]
    for case in cases:
        case["observed"]["subject_count"] = 20
        case["expected"]["authority_check_count"] = 0
        case["observed"]["correct_authority_check_count"] = 0
    manifest = tmp_path / "missing-coverage.json"
    manifest.write_text(json.dumps({"schema_version": "tabular-readiness-v2", "cases": cases}))
    report = evaluate_tabular_corpus(manifest)
    assert report.metrics["working_set_precision"] == 0.5
    assert report.metrics["working_set_recall"] == 1.0
    assert report.family_readiness[0].promotion_status == "threshold_failed"
    assert any("no measured population" in gap for gap in report.family_readiness[0].gaps)


@pytest.mark.parametrize("duplicate", ["source_package", "execution"])
def test_repeated_documents_or_runs_do_not_inflate_case_counts(tmp_path: Path, duplicate: str) -> None:
    first, second = _real_case(1), _real_case(2)
    if duplicate == "source_package":
        second["source_package"] = first["source_package"]
    else:
        second["observed"]["execution"] = first["observed"]["execution"]
    manifest = tmp_path / "duplicated.json"
    manifest.write_text(json.dumps({"schema_version": "tabular-readiness-v2", "cases": [first, second]}))
    with pytest.raises(ValueError, match="independent"):
        evaluate_tabular_corpus(manifest)


def test_independent_tabular_is_measured_without_manufacturing_a_deal(tmp_path: Path) -> None:
    case = _real_case(1, context_kind="independent")
    manifest = tmp_path / "independent.json"
    manifest.write_text(json.dumps({"schema_version": "tabular-readiness-v2", "cases": [case]}))
    report = evaluate_tabular_corpus(manifest)
    assert report.metrics["context_case_counts"] == {"independent": 1, "deal": 0}
    assert any("identical professional result" in gap for gap in report.family_readiness[0].gaps)


def test_context_result_mismatch_blocks_a_tabular_family(tmp_path: Path) -> None:
    cases = [
        _real_case(index, context_kind=context_kind)
        for index in range(1, 11)
        for context_kind in ("independent", "deal")
    ]
    cases[-1]["observed"]["execution"]["professional_result_fingerprint"] = "f" * 64
    manifest = tmp_path / "context-mismatch.json"
    manifest.write_text(json.dumps({"schema_version": "tabular-readiness-v2", "cases": cases}))
    report = evaluate_tabular_corpus(manifest)
    readiness = report.family_readiness[0]
    assert readiness.promotion_status == "threshold_failed"
    assert readiness.metrics["context_mismatch_package_count"] == 1
    assert any("identical professional result" in gap for gap in readiness.gaps)


@pytest.mark.parametrize(
    ("context_kind", "deal_type", "message"),
    (
        ("independent", "acquisition", "must not manufacture"),
        ("deal", None, "require a valid Deal type"),
    ),
)
def test_tabular_context_and_deal_type_cannot_contradict(
    tmp_path: Path,
    context_kind: str,
    deal_type: str | None,
    message: str,
) -> None:
    case = _real_case(1, context_kind=context_kind)
    case["deal_type"] = deal_type
    manifest = tmp_path / "contradictory.json"
    manifest.write_text(json.dumps({"schema_version": "tabular-readiness-v2", "cases": [case]}))
    with pytest.raises(ValueError, match=message):
        evaluate_tabular_corpus(manifest)


def _context_observation(context_kind: str) -> dict:
    return {
        "schema_version": "tabular-run-observation-v1",
        "run_id": f"run-{context_kind}",
        "source_kind": "real_permissioned",
        "context_kind": context_kind,
        "ground_truth_sha256": "a" * 64,
        "professional_result_fingerprint": "b" * 64,
        "source_receipts": [{
            "vault_file_id": "rent-roll",
            "sha256": "c" * 64,
            "byte_count": 100,
        }],
        "execution_verified": True,
    }


def test_context_parity_receipt_requires_the_same_professional_result() -> None:
    receipt = compare_tabular_context_observations(
        _context_observation("independent"),
        _context_observation("deal"),
    )
    assert receipt["equivalent"] is True
    assert len(receipt["pair_receipt_sha256"]) == 64
    assert receipt["production_ready"] is False


def test_context_parity_fails_when_deal_context_changes_the_work() -> None:
    independent = _context_observation("independent")
    deal = _context_observation("deal")
    deal["professional_result_fingerprint"] = "d" * 64
    with pytest.raises(ValueError, match="changed the professional result"):
        compare_tabular_context_observations(independent, deal)
