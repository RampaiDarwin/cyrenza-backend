"""Evidence-based readiness metrics for the CRE document corpus.

Generated fixtures prove regression behavior. Only permissioned, adjudicated
real documents can support empirical readiness, and document families are
promoted independently instead of inheriting a global architecture claim.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cyrenza.cre.taxonomy import ASSET_CLASSES, DEAL_TYPES, DOCUMENT_KINDS

REQUIRED_CONDITIONS = frozenset({
    "digital", "scanned", "rotated", "damaged", "handwritten",
    "mixed_layout", "table_heavy", "large", "missing_pages", "conflicting",
})
DOCUMENT_CORPUS_SOURCE_KINDS = frozenset({
    "generated", "synthetic", "public_record", "controlled_mixed", "real_permissioned",
})
MIN_REAL_CASES_PER_DOCUMENT_KIND = 10
_SHA256 = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True)
class DocumentFamilyReadiness:
    document_kind: str
    real_permissioned_case_count: int
    metrics: dict[str, Any]
    covered_deal_types: tuple[str, ...]
    covered_asset_classes: tuple[str, ...]
    covered_conditions: tuple[str, ...]
    gaps: tuple[str, ...]
    promotion_status: str
    production_ready: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_kind": self.document_kind,
            "real_permissioned_case_count": self.real_permissioned_case_count,
            "metrics": self.metrics,
            "covered_deal_types": list(self.covered_deal_types),
            "covered_asset_classes": list(self.covered_asset_classes),
            "covered_conditions": list(self.covered_conditions),
            "gaps": list(self.gaps),
            "promotion_status": self.promotion_status,
            "production_ready": self.production_ready,
        }


@dataclass(frozen=True)
class DocumentReadinessReport:
    case_count: int
    fixture_case_count: int
    real_permissioned_case_count: int
    executed_case_count: int
    executed_real_permissioned_case_count: int
    unexecuted_real_permissioned_case_count: int
    classification_accuracy: float | None
    classification_autonomy_rate: float | None
    field_precision: float | None
    field_recall: float | None
    numeric_accuracy: float | None
    source_localization_accuracy: float | None
    admission_accuracy: float | None
    review_routing_accuracy: float | None
    silent_false_admission_count: int
    exception_rate: float | None
    zero_intervention_rate: float | None
    hierarchy_resolution_accuracy: float | None
    average_review_minutes: float | None
    diagnostic_metrics: dict[str, Any]
    covered_document_kinds: tuple[str, ...]
    covered_deal_types: tuple[str, ...]
    covered_asset_classes: tuple[str, ...]
    covered_conditions: tuple[str, ...]
    family_readiness: tuple[DocumentFamilyReadiness, ...]
    corpus_gaps: tuple[str, ...]
    production_ready: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_count": self.case_count,
            "fixture_case_count": self.fixture_case_count,
            "real_permissioned_case_count": self.real_permissioned_case_count,
            "executed_case_count": self.executed_case_count,
            "executed_real_permissioned_case_count": (
                self.executed_real_permissioned_case_count
            ),
            "unexecuted_real_permissioned_case_count": (
                self.unexecuted_real_permissioned_case_count
            ),
            "classification_accuracy": self.classification_accuracy,
            "classification_autonomy_rate": self.classification_autonomy_rate,
            "field_precision": self.field_precision,
            "field_recall": self.field_recall,
            "numeric_accuracy": self.numeric_accuracy,
            "source_localization_accuracy": self.source_localization_accuracy,
            "admission_accuracy": self.admission_accuracy,
            "review_routing_accuracy": self.review_routing_accuracy,
            "silent_false_admission_count": self.silent_false_admission_count,
            "exception_rate": self.exception_rate,
            "zero_intervention_rate": self.zero_intervention_rate,
            "hierarchy_resolution_accuracy": self.hierarchy_resolution_accuracy,
            "average_review_minutes": self.average_review_minutes,
            "diagnostic_metrics": self.diagnostic_metrics,
            "covered_document_kinds": list(self.covered_document_kinds),
            "covered_deal_types": list(self.covered_deal_types),
            "covered_asset_classes": list(self.covered_asset_classes),
            "covered_conditions": list(self.covered_conditions),
            "family_readiness": [row.to_dict() for row in self.family_readiness],
            "corpus_gaps": list(self.corpus_gaps),
            "production_ready": self.production_ready,
        }


def evaluate_document_corpus(path: Path) -> DocumentReadinessReport:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "document-readiness-v1":
        raise ValueError("Unsupported document-intelligence corpus schema")
    cases = list(payload.get("cases") or [])
    validate_document_cases(cases)
    return evaluate_document_cases(cases)


def validate_document_cases(
    cases: list[dict[str, Any]],
    *,
    require_sources: bool = False,
) -> None:
    if not cases:
        raise ValueError("Document-intelligence corpus has no cases")
    identifiers: set[str] = set()
    for case in cases:
        _validate_case(case, require_source=require_sources)
        if case["id"] in identifiers:
            raise ValueError(f"Duplicate corpus case id: {case['id']}")
        identifiers.add(case["id"])


def evaluate_document_cases(
    cases: list[dict[str, Any]],
) -> DocumentReadinessReport:
    """Measure observations, counting only source-bound executions as proof."""
    validate_document_cases(cases)
    all_real_cases = [
        case for case in cases if case.get("source_kind") == "real_permissioned"
    ]
    executed_cases = [case for case in cases if _has_execution_receipt(case)]
    real_cases = [
        case for case in all_real_cases if _has_execution_receipt(case)
    ]
    diagnostic_cases = [
        case for case in cases if isinstance(case.get("observed"), dict)
    ]
    empirical = _metrics(real_cases)
    diagnostic = _metrics(diagnostic_cases)
    covered_kinds = tuple(sorted({case["document_kind"] for case in real_cases}))
    covered_deals = tuple(sorted({case["deal_type"] for case in real_cases}))
    covered_assets = tuple(sorted({case["asset_class"] for case in real_cases}))
    covered_conditions = tuple(sorted({
        condition for case in real_cases for condition in case.get("conditions") or []
    }))
    gaps = _corpus_gaps(
        real_cases,
        covered_deals=set(covered_deals),
        covered_assets=set(covered_assets),
        covered_conditions=set(covered_conditions),
    )
    unexecuted_real_count = len(all_real_cases) - len(real_cases)
    if unexecuted_real_count:
        gaps.insert(
            0,
            f"{unexecuted_real_count} permissioned real case(s) have no "
            "source-bound production execution.",
        )
    families = tuple(
        _family_readiness(kind, [
            case for case in real_cases if case["document_kind"] == kind
        ])
        for kind in DOCUMENT_KINDS
    )
    production_ready = (
        bool(real_cases)
        and not unexecuted_real_count
        and not gaps
        and all(
        family.production_ready for family in families
        )
    )
    return DocumentReadinessReport(
        case_count=len(cases),
        fixture_case_count=len(cases) - len(all_real_cases),
        real_permissioned_case_count=len(all_real_cases),
        executed_case_count=len(executed_cases),
        executed_real_permissioned_case_count=len(real_cases),
        unexecuted_real_permissioned_case_count=unexecuted_real_count,
        classification_accuracy=empirical["classification_accuracy"],
        classification_autonomy_rate=empirical["classification_autonomy_rate"],
        field_precision=empirical["field_precision"],
        field_recall=empirical["field_recall"],
        numeric_accuracy=empirical["numeric_accuracy"],
        source_localization_accuracy=empirical["source_localization_accuracy"],
        admission_accuracy=empirical["admission_accuracy"],
        review_routing_accuracy=empirical["review_routing_accuracy"],
        silent_false_admission_count=empirical["silent_false_admission_count"],
        exception_rate=empirical["exception_rate"],
        zero_intervention_rate=empirical["zero_intervention_rate"],
        hierarchy_resolution_accuracy=empirical[
            "hierarchy_resolution_accuracy"
        ],
        average_review_minutes=empirical["average_review_minutes"],
        diagnostic_metrics=diagnostic,
        covered_document_kinds=covered_kinds,
        covered_deal_types=covered_deals,
        covered_asset_classes=covered_assets,
        covered_conditions=covered_conditions,
        family_readiness=families,
        corpus_gaps=tuple(gaps),
        production_ready=production_ready,
    )


def _metrics(cases: list[dict[str, Any]]) -> dict[str, Any]:
    if not cases:
        return {
            "classification_accuracy": None,
            "classification_autonomy_rate": None,
            "field_precision": None,
            "field_recall": None,
            "numeric_accuracy": None,
            "source_localization_accuracy": None,
            "admission_accuracy": None,
            "review_routing_accuracy": None,
            "silent_false_admission_count": 0,
            "exception_rate": None,
            "zero_intervention_rate": None,
            "hierarchy_resolution_accuracy": None,
            "average_review_minutes": None,
        }

    classification_correct = 0
    classification_autonomous = 0
    expected_field_count = 0
    observed_field_count = 0
    matched_field_count = 0
    numeric_expected = 0
    numeric_matched = 0
    source_expected = 0
    source_matched = 0
    admission_expected = 0
    admission_matched = 0
    review_routing_expected = 0
    review_routing_matched = 0
    false_admissions = 0
    cases_with_exceptions = 0
    zero_intervention = 0
    hierarchy_expected = 0
    hierarchy_matched = 0
    review_minutes: list[float] = []

    for case in cases:
        expected = dict(case["expected"])
        observed = dict(case["observed"])
        classification_correct += int(
            observed.get("document_kind") == expected.get("document_kind")
        )
        classification_autonomous += int(
            not observed.get("classification_requires_confirmation", True)
        )
        expected_fields = list(expected.get("fields") or [])
        observed_fields = list(observed.get("candidates") or [])
        expected_field_count += len(expected_fields)
        observed_field_count += len(observed_fields)
        matched_observed_ids: set[int] = set()
        for expected_field in expected_fields:
            value = expected_field.get("value")
            expected_review = bool(expected_field.get("requires_review", False))
            expected_admission = bool(
                expected_field.get("admitted", not expected_review)
            )
            numeric_expected += int(_is_number(value))
            source_expected += int(bool(expected_field.get("source_node_id")))
            admission_expected += 1
            review_routing_expected += 1
            match = next((
                (index, field) for index, field in enumerate(observed_fields)
                if index not in matched_observed_ids
                and field.get("canonical_key") == expected_field.get("canonical_key")
                and _equal_value(field.get("value"), value)
            ), None)
            if match is None:
                continue
            index, observed_field = match
            matched_observed_ids.add(index)
            matched_field_count += 1
            if _is_number(value):
                numeric_matched += int(
                    _numeric_equal(observed_field.get("value"), value)
                )
            if expected_field.get("source_node_id"):
                source_matched += int(
                    observed_field.get("source_node_id")
                    == expected_field.get("source_node_id")
                )
            observed_admission = bool(observed_field.get("admitted"))
            observed_review = bool(observed_field.get("requires_review"))
            admission_matched += int(observed_admission == expected_admission)
            review_routing_matched += int(observed_review == expected_review)
            false_admissions += int(
                observed_admission and not expected_admission
            )
        false_admissions += sum(
            bool(field.get("admitted")) and index not in matched_observed_ids
            for index, field in enumerate(observed_fields)
        )
        cases_with_exceptions += int(bool(observed.get("exceptions")))
        zero_intervention += int(
            not observed.get("exceptions")
            and not any(
                candidate.get("requires_review") for candidate in observed_fields
            )
        )
        expected_relationship = expected.get("relationship")
        if expected_relationship:
            hierarchy_expected += 1
            hierarchy_matched += int(
                observed.get("relationship") == expected_relationship
            )
        if observed.get("review_minutes") is not None:
            review_minutes.append(float(observed["review_minutes"]))

    return {
        "classification_accuracy": round(classification_correct / len(cases), 6),
        "classification_autonomy_rate": round(
            classification_autonomous / len(cases), 6,
        ),
        "field_precision": round(
            matched_field_count / observed_field_count, 6,
        ) if observed_field_count else None,
        "field_recall": round(matched_field_count / expected_field_count, 6) \
            if expected_field_count else None,
        "numeric_accuracy": round(numeric_matched / numeric_expected, 6) \
            if numeric_expected else None,
        "source_localization_accuracy": round(
            source_matched / source_expected, 6,
        ) if source_expected else None,
        "admission_accuracy": round(
            admission_matched / admission_expected, 6,
        ) if admission_expected else None,
        "review_routing_accuracy": round(
            review_routing_matched / review_routing_expected, 6,
        ) if review_routing_expected else None,
        "silent_false_admission_count": false_admissions,
        "exception_rate": round(cases_with_exceptions / len(cases), 6),
        "zero_intervention_rate": round(zero_intervention / len(cases), 6),
        "hierarchy_resolution_accuracy": round(
            hierarchy_matched / hierarchy_expected, 6,
        ) if hierarchy_expected else None,
        "average_review_minutes": (
            round(sum(review_minutes) / len(review_minutes), 2)
            if review_minutes else None
        ),
    }


def _family_readiness(
    document_kind: str,
    cases: list[dict[str, Any]],
) -> DocumentFamilyReadiness:
    metrics = _metrics(cases)
    gaps: list[str] = []
    if len(cases) < MIN_REAL_CASES_PER_DOCUMENT_KIND:
        gaps.append(
            f"Requires {MIN_REAL_CASES_PER_DOCUMENT_KIND} permissioned real cases; "
            f"has {len(cases)}."
        )
    thresholds = {
        "classification_accuracy": 0.98,
        "classification_autonomy_rate": 0.95,
        "field_precision": 0.995,
        "field_recall": 0.98,
        "numeric_accuracy": 0.999,
        "source_localization_accuracy": 0.995,
        "admission_accuracy": 0.999,
        "review_routing_accuracy": 0.995,
        "hierarchy_resolution_accuracy": 0.99,
    }
    for metric, threshold in thresholds.items():
        value = metrics[metric]
        if value is not None and value < threshold:
            gaps.append(f"{metric} {value:.4f} is below {threshold:.4f}.")
    if metrics["silent_false_admission_count"]:
        gaps.append(
            f"{metrics['silent_false_admission_count']} silent false admission(s)."
        )
    ready = not gaps and len(cases) >= MIN_REAL_CASES_PER_DOCUMENT_KIND
    if not cases:
        promotion_status = "modeled"
    elif len(cases) < MIN_REAL_CASES_PER_DOCUMENT_KIND:
        promotion_status = "empirical_evaluation"
    elif ready:
        promotion_status = "validated"
    else:
        promotion_status = "threshold_failed"
    return DocumentFamilyReadiness(
        document_kind=document_kind,
        real_permissioned_case_count=len(cases),
        metrics=metrics,
        covered_deal_types=tuple(sorted({case["deal_type"] for case in cases})),
        covered_asset_classes=tuple(sorted({case["asset_class"] for case in cases})),
        covered_conditions=tuple(sorted({
            condition for case in cases for condition in case.get("conditions") or []
        })),
        gaps=tuple(gaps),
        promotion_status=promotion_status,
        production_ready=ready,
    )


def _validate_case(
    case: dict[str, Any],
    *,
    require_source: bool = False,
) -> None:
    required = {
        "id", "source_kind", "document_kind", "deal_type", "asset_class",
        "conditions", "expected",
    }
    missing = required - set(case)
    if missing:
        raise ValueError(f"Corpus case is missing fields: {sorted(missing)}")
    if case["source_kind"] not in DOCUMENT_CORPUS_SOURCE_KINDS:
        raise ValueError("source_kind must preserve the document corpus evidence level")
    if case["document_kind"] not in DOCUMENT_KINDS:
        raise ValueError(f"Unknown document kind: {case['document_kind']}")
    if case["deal_type"] not in DEAL_TYPES:
        raise ValueError(f"Unknown Deal type: {case['deal_type']}")
    if case["asset_class"] not in ASSET_CLASSES:
        raise ValueError(f"Unknown asset class: {case['asset_class']}")
    unknown_conditions = set(case.get("conditions") or ()) - REQUIRED_CONDITIONS
    if unknown_conditions:
        raise ValueError(f"Unknown document conditions: {sorted(unknown_conditions)}")
    source = dict(case.get("source_document") or {})
    if require_source or case["source_kind"] == "real_permissioned":
        if not str(source.get("path") or "").strip():
            raise ValueError("Executed and real cases require source_document.path")
        if not _SHA256.fullmatch(str(source.get("sha256") or "")):
            raise ValueError("Executed and real cases require source_document.sha256")
    if "observed" not in case and not str(source.get("path") or "").strip():
        raise ValueError("Corpus cases require observations or an executable source")
    if case["source_kind"] == "real_permissioned":
        ground_truth = dict(case.get("ground_truth") or {})
        if not str(source.get("permission_reference") or "").strip():
            raise ValueError("Real cases require a permission reference")
        if not str(ground_truth.get("reviewer_id") or "").strip():
            raise ValueError("Real cases require a ground-truth reviewer")
        if not str(ground_truth.get("adjudicated_at") or "").strip():
            raise ValueError("Real cases require an adjudication timestamp")
        if ground_truth.get("representation_version") != "document-graph-v1":
            raise ValueError("Real cases require a ground-truth representation version")
        expected = dict(case.get("expected") or {})
        if expected.get("document_kind") != case["document_kind"]:
            raise ValueError("Ground truth document kind must match the corpus case")
        fields = list(expected.get("fields") or [])
        if not fields:
            raise ValueError("Real cases require adjudicated field ground truth")
        from cyrenza.cre.evidence_contracts import evidence_contract
        contract = evidence_contract(case["document_kind"])
        if ground_truth.get("evidence_contract_version") != contract.version:
            raise ValueError("Real-case ground truth uses a stale evidence contract")
        allowed_keys = {
            field.key for field in contract.fields
        }
        for field in fields:
            if field.get("canonical_key") not in allowed_keys:
                raise ValueError("Ground truth field is outside the evidence contract")
            if "value" not in field or not str(field.get("source_node_id") or ""):
                raise ValueError("Ground truth fields require values and source nodes")
            if not isinstance(field.get("admitted"), bool):
                raise ValueError("Ground truth fields require an admission decision")
            if not isinstance(field.get("requires_review"), bool):
                raise ValueError("Ground truth fields require a review-routing decision")


def _has_execution_receipt(case: dict[str, Any]) -> bool:
    observed = dict(case.get("observed") or {})
    execution = dict(observed.get("execution") or {})
    source = dict(case.get("source_document") or {})
    return bool(
        execution.get("pipeline_version") == "document-production-v1"
        and _SHA256.fullmatch(str(execution.get("source_sha256") or ""))
        and execution.get("source_sha256") == source.get("sha256")
        and str(execution.get("interpretation_run_id") or "").strip()
    )


def _corpus_gaps(
    real_cases: list[dict[str, Any]],
    *,
    covered_deals: set[str],
    covered_assets: set[str],
    covered_conditions: set[str],
) -> list[str]:
    gaps = []
    counts = {
        kind: sum(case["document_kind"] == kind for case in real_cases)
        for kind in DOCUMENT_KINDS
    }
    underrepresented = [
        kind for kind, count in counts.items()
        if count < MIN_REAL_CASES_PER_DOCUMENT_KIND
    ]
    if underrepresented:
        gaps.append(
            "Fewer than " + str(MIN_REAL_CASES_PER_DOCUMENT_KIND)
            + " permissioned real cases for: " + ", ".join(underrepresented)
        )
    if missing := set(DEAL_TYPES) - covered_deals:
        gaps.append("Missing real Deal types: " + ", ".join(sorted(missing)))
    if missing := set(ASSET_CLASSES) - covered_assets:
        gaps.append("Missing real asset classes: " + ", ".join(sorted(missing)))
    if missing := set(REQUIRED_CONDITIONS) - covered_conditions:
        gaps.append("Missing real document conditions: " + ", ".join(sorted(missing)))
    return gaps


def _equal_value(left: Any, right: Any) -> bool:
    if _is_number(right):
        return _numeric_equal(left, right)
    return left == right


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _numeric_equal(left: Any, right: Any) -> bool:
    try:
        observed = float(left)
        expected = float(right)
    except (TypeError, ValueError):
        return False
    tolerance = max(1e-9, abs(expected) * 1e-6)
    return abs(observed - expected) <= tolerance


__all__ = [
    "DOCUMENT_CORPUS_SOURCE_KINDS",
    "DocumentFamilyReadiness",
    "DocumentReadinessReport",
    "MIN_REAL_CASES_PER_DOCUMENT_KIND",
    "REQUIRED_CONDITIONS",
    "evaluate_document_cases",
    "evaluate_document_corpus",
    "validate_document_cases",
]
