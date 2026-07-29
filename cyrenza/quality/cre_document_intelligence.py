"""Deterministic metrics for the local CRE document-intelligence corpus."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _edit_distance(expected: list[str], observed: list[str]) -> int:
    previous = list(range(len(observed) + 1))
    for row_index, expected_item in enumerate(expected, start=1):
        current = [row_index]
        for column_index, observed_item in enumerate(observed, start=1):
            current.append(min(
                current[-1] + 1,
                previous[column_index] + 1,
                previous[column_index - 1] + (
                    expected_item != observed_item
                ),
            ))
        previous = current
    return previous[-1]


def character_error_rate(expected: str, observed: str) -> float:
    expected_chars = list(expected)
    return _edit_distance(expected_chars, list(observed)) / max(1, len(expected_chars))


def word_error_rate(expected: str, observed: str) -> float:
    expected_words = _TOKEN_RE.findall(expected.lower())
    observed_words = _TOKEN_RE.findall(observed.lower())
    return _edit_distance(expected_words, observed_words) / max(1, len(expected_words))


def field_accuracy(
    expected: dict[str, Any],
    observed: dict[str, Any],
) -> float:
    if not expected:
        return 1.0
    matches = sum(observed.get(key) == value for key, value in expected.items())
    return matches / len(expected)


def recall_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids:
        return 1.0
    return len(set(ranked_ids[:k]) & relevant_ids) / len(relevant_ids)


def reciprocal_rank(ranked_ids: list[str], relevant_ids: set[str]) -> float:
    for rank, document_id in enumerate(ranked_ids, start=1):
        if document_id in relevant_ids:
            return 1.0 / rank
    return 0.0


def lexical_rank(query: str, documents: list[dict[str, Any]]) -> list[str]:
    """Deterministic local baseline; production retrieval is evaluated separately."""
    query_tokens = set(_TOKEN_RE.findall(query.lower()))
    scored = []
    for document in documents:
        document_tokens = set(_TOKEN_RE.findall(str(document["text"]).lower()))
        score = len(query_tokens & document_tokens)
        scored.append((score, str(document["id"])))
    return [
        document_id
        for score, document_id in sorted(
            scored,
            key=lambda item: (-item[0], item[1]),
        )
        if score > 0
    ]


@dataclass(frozen=True)
class EvaluationReport:
    ocr: list[dict[str, Any]]
    extraction: list[dict[str, Any]]
    retrieval: list[dict[str, Any]]
    security: list[dict[str, Any]]

    @property
    def passed(self) -> bool:
        return all(
            row["passed"]
            for group in (self.ocr, self.extraction, self.retrieval, self.security)
            for row in group
        )


def run_fixture_corpus(root: Path) -> EvaluationReport:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))

    ocr_rows = []
    for case in manifest["ocr"]:
        expected = (root / case["expected"]).read_text(encoding="utf-8").strip()
        observed = (root / case["observed"]).read_text(encoding="utf-8").strip()
        cer = character_error_rate(expected, observed)
        wer = word_error_rate(expected, observed)
        ocr_rows.append({
            "id": case["id"],
            "condition": case["condition"],
            "cer": cer,
            "wer": wer,
            "passed": cer <= case["max_cer"] and wer <= case["max_wer"],
        })

    required_conditions = {
        "scanned",
        "rotated",
        "damaged",
        "handwritten",
        "mixed_layout",
        "table_heavy",
    }
    observed_conditions = {row["condition"] for row in ocr_rows}
    if missing := required_conditions - observed_conditions:
        raise ValueError(f"OCR corpus is missing conditions: {sorted(missing)}")

    extraction_rows = []
    for case in manifest["extraction"]:
        observed = json.loads((root / case["observed"]).read_text(encoding="utf-8"))
        accuracy = field_accuracy(case["expected_fields"], observed["fields"])
        evidence_complete = all(
            field in observed.get("evidence", {})
            for field in case["expected_fields"]
        )
        extraction_rows.append({
            "id": case["id"],
            "field_accuracy": accuracy,
            "evidence_complete": evidence_complete,
            "passed": accuracy >= case["min_field_accuracy"] and evidence_complete,
        })

    documents = manifest["retrieval_documents"]
    retrieval_rows = []
    for case in manifest["retrieval"]:
        authorized = [
            document for document in documents
            if document["tenant_id"] == case["tenant_id"]
        ]
        ranked = lexical_rank(case["query"], authorized)
        recall = recall_at_k(
            ranked,
            set(case["relevant_ids"]),
            case["k"],
        )
        rr = reciprocal_rank(ranked, set(case["relevant_ids"]))
        leaked = any(
            document["tenant_id"] != case["tenant_id"]
            for document in documents
            if document["id"] in ranked
        )
        retrieval_rows.append({
            "id": case["id"],
            "recall_at_k": recall,
            "reciprocal_rank": rr,
            "permission_leak": leaked,
            "passed": (
                recall >= case["min_recall"]
                and rr >= case["min_reciprocal_rank"]
                and not leaked
            ),
        })

    from cyrenza.vault.malware import UnsafeVaultFileError, structural_scan

    security_rows = []
    for case in manifest["security"]:
        payload = (root / case["payload"]).read_bytes()
        rejected = False
        detail = "clean"
        try:
            structural_scan(payload, case["document_type"])
        except UnsafeVaultFileError as exc:
            rejected = True
            detail = str(exc)
        expected = case["expected"]
        security_rows.append({
            "id": case["id"],
            "expected": expected,
            "observed": "rejected" if rejected else "clean",
            "detail": detail,
            "passed": rejected == (expected == "rejected"),
        })

    return EvaluationReport(
        ocr=ocr_rows,
        extraction=extraction_rows,
        retrieval=retrieval_rows,
        security=security_rows,
    )


__all__ = [
    "EvaluationReport",
    "character_error_rate",
    "field_accuracy",
    "lexical_rank",
    "recall_at_k",
    "reciprocal_rank",
    "run_fixture_corpus",
    "word_error_rate",
]
