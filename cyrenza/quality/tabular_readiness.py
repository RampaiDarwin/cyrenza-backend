"""Empirical readiness gates for source-connected CRE Tabular work.

This report validates submitted measurements; it does not authenticate them.
Neither fixture counts nor a manifest claiming real runs can grant production
readiness. Permission, independent adjudication, and runtime evidence must be
verified separately before a family is promoted.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from cyrenza.cre.tabular import TABULAR_ROW_SUBJECT_TYPES
from cyrenza.cre.taxonomy import DEAL_TYPES

MIN_REAL_CASES_PER_FAMILY = 10
_SHA256 = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True)
class TabularFamilyReadiness:
    family: str
    real_permissioned_case_count: int
    metrics: dict[str, Any]
    gaps: tuple[str, ...]
    promotion_status: str
    production_ready: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "real_permissioned_case_count": self.real_permissioned_case_count,
            "metrics": self.metrics,
            "gaps": list(self.gaps),
            "promotion_status": self.promotion_status,
            "production_ready": self.production_ready,
        }


@dataclass(frozen=True)
class TabularReadinessReport:
    case_count: int
    fixture_case_count: int
    real_permissioned_case_count: int
    metrics: dict[str, Any]
    family_readiness: tuple[TabularFamilyReadiness, ...]
    corpus_gaps: tuple[str, ...]
    production_ready: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_count": self.case_count,
            "fixture_case_count": self.fixture_case_count,
            "real_permissioned_case_count": self.real_permissioned_case_count,
            "metrics": self.metrics,
            "family_readiness": [family.to_dict() for family in self.family_readiness],
            "corpus_gaps": list(self.corpus_gaps),
            "production_ready": self.production_ready,
        }


def evaluate_tabular_corpus(path: Path) -> TabularReadinessReport:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "tabular-readiness-v2":
        raise ValueError("Unsupported Tabular readiness corpus schema")
    cases = list(payload.get("cases") or [])
    _validate_cases(cases)
    real_cases = [case for case in cases if case["source_kind"] == "real_permissioned"]
    represented_families = sorted({str(case["family"]) for case in cases})
    family_readiness = tuple(
        _family_readiness(
            family,
            [case for case in real_cases if case["family"] == family],
        )
        for family in represented_families
    )
    gaps: list[str] = []
    if not real_cases:
        gaps.append("No permissioned, adjudicated real-document Tabular cases have been executed.")
    if not represented_families:
        gaps.append("The corpus contains no Tabular work families.")
    not_ready = [family.family for family in family_readiness if not family.production_ready]
    if not_ready:
        gaps.append("Families below promotion threshold: " + ", ".join(not_ready))
    return TabularReadinessReport(
        case_count=len(cases),
        fixture_case_count=len(cases) - len(real_cases),
        real_permissioned_case_count=len(real_cases),
        metrics=_metrics(real_cases),
        family_readiness=family_readiness,
        corpus_gaps=tuple(gaps),
        production_ready=bool(real_cases and family_readiness and not gaps),
    )


def _validate_cases(cases: list[dict[str, Any]]) -> None:
    if not cases:
        raise ValueError("Tabular readiness corpus has no cases")
    identifiers: set[str] = set()
    packages: dict[tuple[str, tuple[str, ...]], set[str]] = {}
    run_ids: set[str] = set()
    for case in cases:
        required = {
            "id",
            "source_kind",
            "family",
            "context_kind",
            "row_subject_type",
            "expected",
            "observed",
        }
        missing = required - set(case)
        if missing:
            raise ValueError(f"Tabular corpus case is missing fields: {sorted(missing)}")
        identifier = str(case["id"])
        if identifier in identifiers:
            raise ValueError(f"Duplicate Tabular corpus case id: {identifier}")
        identifiers.add(identifier)
        if case["source_kind"] not in {
            "generated", "synthetic", "public_record", "controlled_mixed", "real_permissioned",
        }:
            raise ValueError("source_kind must preserve the Tabular corpus evidence level")
        context_kind = case["context_kind"]
        if context_kind not in {"independent", "deal"}:
            raise ValueError("context_kind must be independent or deal")
        deal_type = case.get("deal_type")
        if context_kind == "deal":
            if deal_type not in DEAL_TYPES:
                raise ValueError("Deal-context cases require a valid Deal type")
        elif deal_type is not None:
            raise ValueError("Independent Tabular cases must not manufacture a Deal type")
        if case["row_subject_type"] not in TABULAR_ROW_SUBJECT_TYPES:
            raise ValueError(f"Unknown Tabular row subject type: {case['row_subject_type']}")
        expected = dict(case.get("expected") or {})
        observed = dict(case.get("observed") or {})
        for field in {
            "subject_count",
            "material_cell_count",
            "authority_check_count",
            "calculation_check_count",
            "standard_check_count",
        }:
            if type(expected.get(field)) is not int or expected[field] < 0:
                raise ValueError(f"expected.{field} must be a non-negative integer")
        for field in {
            "subject_count",
            "correct_subject_count",
            "correct_material_cell_count",
            "source_supported_cell_count",
            "silent_false_admission_count",
            "correct_authority_check_count",
            "correct_calculation_check_count",
            "correct_standard_check_count",
        }:
            if type(observed.get(field)) is not int or observed[field] < 0:
                raise ValueError(f"observed.{field} must be a non-negative integer")
        bounds = {
            "correct_subject_count": "subject_count",
            "correct_material_cell_count": "material_cell_count",
            "source_supported_cell_count": "material_cell_count",
            "silent_false_admission_count": "material_cell_count",
            "correct_authority_check_count": "authority_check_count",
            "correct_calculation_check_count": "calculation_check_count",
            "correct_standard_check_count": "standard_check_count",
        }
        if any(observed[measured] > expected[total] for measured, total in bounds.items()):
            raise ValueError("Correct/checked counts cannot exceed their expected population")
        if observed["correct_subject_count"] > observed["subject_count"]:
            raise ValueError("Correct subjects cannot exceed observed subjects")
        for field in ("output_produced", "professional_accepted", "first_pass_accepted"):
            if type(observed.get(field)) is not bool:
                raise ValueError(f"{field} must be a boolean")
        if (
            observed["first_pass_accepted"] and not observed["professional_accepted"]
            or observed["professional_accepted"] and not observed["output_produced"]
        ):
            raise ValueError("Acceptance measurements require a produced output")
        minutes = observed.get("review_minutes")
        if minutes is not None and (
            isinstance(minutes, bool) or not isinstance(minutes, (int, float))
            or not math.isfinite(minutes) or minutes < 0
        ):
            raise ValueError("review_minutes must be finite and non-negative")
        if case["source_kind"] == "real_permissioned":
            source = dict(case.get("source_package") or {})
            adjudication = dict(case.get("adjudication") or {})
            execution = dict(observed.get("execution") or {})
            if not str(source.get("permission_reference") or "").strip():
                raise ValueError("Real Tabular cases require a permission reference")
            hashes = list(source.get("sha256") or [])
            if not hashes or any(not _SHA256.fullmatch(str(item)) for item in hashes):
                raise ValueError("Real Tabular cases require immutable source-package hashes")
            package = (str(case["family"]), tuple(sorted(set(hashes))))
            package_contexts = packages.setdefault(package, set())
            if case["context_kind"] in package_contexts:
                raise ValueError(
                    "A repeated source package and context cannot count as an independent case"
                )
            package_contexts.add(case["context_kind"])
            if source.get("held_out") is not True:
                raise ValueError("Real promotion cases must be held-out documents")
            if not str(adjudication.get("reviewer_id") or "").strip():
                raise ValueError("Real Tabular cases require an adjudicating CRE reviewer")
            if not str(adjudication.get("adjudicated_at") or "").strip():
                raise ValueError("Real Tabular cases require an adjudication timestamp")
            try:
                adjudicated_at = datetime.fromisoformat(adjudication["adjudicated_at"].replace("Z", "+00:00"))
                if adjudicated_at.tzinfo is None:
                    raise ValueError("Timestamp has no timezone")
            except (ValueError, TypeError) as exc:
                raise ValueError("Adjudication timestamp must be timezone-aware ISO 8601") from exc
            if execution.get("engine_version") != "tabular-production-v1":
                raise ValueError("Real Tabular cases require a Tabular execution receipt")
            if not str(execution.get("run_id") or "").strip():
                raise ValueError("Real Tabular cases require the durable run identifier")
            if not _SHA256.fullmatch(str(execution.get("professional_result_fingerprint") or "")):
                raise ValueError("Real Tabular cases require a professional result fingerprint")
            if execution["run_id"] in run_ids:
                raise ValueError("A durable run cannot count as multiple independent cases")
            run_ids.add(execution["run_id"])


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _metrics(cases: list[dict[str, Any]]) -> dict[str, Any]:
    expected_subjects = sum(int(case["expected"].get("subject_count") or 0) for case in cases)
    observed_subjects = sum(int(case["observed"].get("subject_count") or 0) for case in cases)
    correct_subjects = sum(int(case["observed"].get("correct_subject_count") or 0) for case in cases)
    expected_cells = sum(int(case["expected"].get("material_cell_count") or 0) for case in cases)
    correct_cells = sum(int(case["observed"].get("correct_material_cell_count") or 0) for case in cases)
    supported_cells = sum(int(case["observed"].get("source_supported_cell_count") or 0) for case in cases)
    authority_checks = sum(int(case["expected"].get("authority_check_count") or 0) for case in cases)
    correct_authority = sum(int(case["observed"].get("correct_authority_check_count") or 0) for case in cases)
    calculation_checks = sum(int(case["expected"].get("calculation_check_count") or 0) for case in cases)
    correct_calculations = sum(int(case["observed"].get("correct_calculation_check_count") or 0) for case in cases)
    standard_checks = sum(int(case["expected"].get("standard_check_count") or 0) for case in cases)
    correct_standards = sum(int(case["observed"].get("correct_standard_check_count") or 0) for case in cases)
    review_minutes = [
        float(case["observed"]["review_minutes"])
        for case in cases
        if case["observed"].get("review_minutes") is not None
    ]
    return {
        "context_case_counts": {
            context_kind: sum(case["context_kind"] == context_kind for case in cases)
            for context_kind in ("independent", "deal")
        },
        "working_set_precision": _ratio(correct_subjects, observed_subjects),
        "working_set_recall": _ratio(correct_subjects, expected_subjects),
        "material_cell_accuracy": _ratio(correct_cells, expected_cells),
        "source_support_accuracy": _ratio(supported_cells, expected_cells),
        "authority_resolution_accuracy": _ratio(correct_authority, authority_checks),
        "calculation_accuracy": _ratio(correct_calculations, calculation_checks),
        "standard_evaluation_accuracy": _ratio(correct_standards, standard_checks),
        "output_production_rate": _ratio(
            sum(bool(case["observed"].get("output_produced")) for case in cases),
            len(cases),
        ),
        "professional_acceptance_rate": _ratio(
            sum(bool(case["observed"].get("professional_accepted")) for case in cases),
            len(cases),
        ),
        "first_pass_acceptance_rate": _ratio(
            sum(bool(case["observed"].get("first_pass_accepted")) for case in cases),
            len(cases),
        ),
        "review_minutes_coverage": _ratio(len(review_minutes), len(cases)),
        "average_review_minutes": (sum(review_minutes) / len(review_minutes) if review_minutes else None),
        "silent_false_admission_count": sum(
            int(case["observed"].get("silent_false_admission_count") or 0) for case in cases
        ),
    }


def _family_readiness(
    family: str,
    cases: list[dict[str, Any]],
) -> TabularFamilyReadiness:
    metrics = _metrics(cases)
    gaps: list[str] = []
    packages: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for case in cases:
        package = tuple(sorted(set((case.get("source_package") or {}).get("sha256") or [])))
        packages.setdefault(package, []).append(case)
    parity_packages = 0
    mismatched_packages = 0
    for executions in packages.values():
        by_context = {case["context_kind"]: case for case in executions}
        if set(by_context) != {"independent", "deal"}:
            continue
        fingerprints = {
            str((case["observed"].get("execution") or {}).get("professional_result_fingerprint") or "")
            for case in executions
        }
        if len(fingerprints) == 1:
            parity_packages += 1
        else:
            mismatched_packages += 1
    metrics["source_package_count"] = len(packages)
    metrics["context_parity_package_count"] = parity_packages
    metrics["context_mismatch_package_count"] = mismatched_packages
    if len(packages) < MIN_REAL_CASES_PER_FAMILY:
        gaps.append(
            f"Requires {MIN_REAL_CASES_PER_FAMILY} permissioned real source packages; has {len(packages)}."
        )
    if packages and parity_packages != len(packages):
        gaps.append(
            "Every real source package must produce an identical professional result in independent and Deal contexts."
        )
    thresholds = {
        "working_set_precision": 0.99,
        "working_set_recall": 0.99,
        "material_cell_accuracy": 0.995,
        "source_support_accuracy": 0.995,
        "authority_resolution_accuracy": 0.99,
        "calculation_accuracy": 1.0,
        "standard_evaluation_accuracy": 1.0,
        "output_production_rate": 0.95,
        "professional_acceptance_rate": 0.80,
        "first_pass_acceptance_rate": 0.80,
        "review_minutes_coverage": 0.90,
    }
    for metric, threshold in thresholds.items():
        value = metrics.get(metric)
        if value is None:
            gaps.append(f"{metric} has no measured population.")
        elif value < threshold:
            gaps.append(f"{metric} {value:.4f} is below {threshold:.4f}.")
    if metrics["silent_false_admission_count"]:
        gaps.append(f"{metrics['silent_false_admission_count']} silent false admission(s).")
    thresholds_met = len(packages) >= MIN_REAL_CASES_PER_FAMILY and not gaps
    if cases:
        gaps.append("Manifest measurements are not authenticated execution evidence; independent verification is required.")
    if not cases:
        status = "modeled"
    elif thresholds_met:
        status = "thresholds_met_unverified"
    elif len(packages) < MIN_REAL_CASES_PER_FAMILY:
        status = "empirical_evaluation"
    else:
        status = "threshold_failed"
    return TabularFamilyReadiness(
        family=family,
        real_permissioned_case_count=len(cases),
        metrics=metrics,
        gaps=tuple(gaps),
        promotion_status=status,
        production_ready=False,
    )


__all__ = [
    "MIN_REAL_CASES_PER_FAMILY",
    "TabularFamilyReadiness",
    "TabularReadinessReport",
    "evaluate_tabular_corpus",
]
