"""Measure a persisted CRE Tabular run against adjudicated cell-level truth.

Read-only. Counts come from actual cells, source bytes and durable events, not
submitted aggregate scores. This verifies execution, not legal permission or
the competence/independence of whoever supplied the ground truth.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.cre.tabular import build_tabular_output_context
from cyrenza.cre.tabular_terms import result_fingerprint
from cyrenza.models import (
    DealDocumentRow,
    TabularRunEventRow,
    TabularRunRow,
    TabularSubjectSourceRow,
    TabularTableRow,
    VaultFileRow,
)


async def measure_tabular_run(
    session: AsyncSession, *, tenant_id: str, workspace_id: str, run_id: str,
    ground_truth: dict[str, Any], read_source: Callable[[VaultFileRow], Awaitable[bytes]],
) -> dict[str, Any]:
    if ground_truth.get("schema_version") != "tabular-run-truth-v1":
        raise ValueError("Unsupported Tabular run ground truth")
    if ground_truth.get("source_kind") not in {
        "generated", "synthetic", "public_record", "controlled_mixed", "real_permissioned",
    }:
        raise ValueError("Ground truth must preserve the corpus evidence level")
    if ground_truth["source_kind"] == "real_permissioned" and not all(
        ground_truth.get(key) for key in ("permission_reference", "adjudicator_id", "adjudicated_at")
    ):
        raise ValueError("Real documents require a permission reference and adjudication record")
    run = await session.scalar(select(TabularRunRow).where(
        TabularRunRow.id == run_id, TabularRunRow.tenant_id == tenant_id,
        TabularRunRow.workspace_id == workspace_id,
    ))
    if run is None or run.status not in {"completed", "partial", "failed"} or not run.completed_at:
        raise ValueError("A terminal persisted run in this workspace is required")
    review = await session.get(TabularTableRow, run.tabular_id)
    if review is None or review.tenant_id != tenant_id or review.workspace_id != workspace_id:
        raise ValueError("Run Review is unavailable")
    events = list((await session.scalars(select(TabularRunEventRow).where(
        TabularRunEventRow.run_id == run.id, TabularRunEventRow.tenant_id == tenant_id,
        TabularRunEventRow.workspace_id == workspace_id,
    ).order_by(TabularRunEventRow.sequence))).all())
    if not events or events[0].event_type != "run_started" or events[0].payload.get("tabular_version") != review.version:
        raise ValueError("Run has no current durable start receipt; rerun before measuring")
    if events[-1].event_type not in {"run_completed", "run_failed"}:
        raise ValueError("Run has no durable terminal receipt")
    by_cell = {event.payload["cell_id"]: event for event in events if "cell_id" in event.payload}
    source_receipts = []
    permitted_sources: set[str] = set()
    for expected_source in ground_truth.get("sources") or []:
        identifier = expected_source["vault_file_id"]
        if identifier in permitted_sources:
            raise ValueError("Duplicate ground-truth source")
        file = await session.get(VaultFileRow, identifier)
        if file is None or file.tenant_id != tenant_id or file.workspace_id != workspace_id or file.deleted_at is not None:
            raise ValueError("Ground-truth source is unavailable in this workspace")
        content = await read_source(file)
        digest = hashlib.sha256(content).hexdigest()
        if digest != expected_source.get("sha256") or digest != file.content_hash:
            raise ValueError("Ground-truth source bytes differ from the executed Vault evidence")
        permitted_sources.add(identifier)
        source_receipts.append({"vault_file_id": identifier, "sha256": digest, "byte_count": len(content)})
    if not source_receipts:
        raise ValueError("At least one byte-verified source document is required")
    input_query = (select(DealDocumentRow.vault_file_id)
                   .join(TabularSubjectSourceRow, TabularSubjectSourceRow.deal_document_id == DealDocumentRow.id)
                   .where(TabularSubjectSourceRow.tabular_id == review.id,
                          DealDocumentRow.tenant_id == tenant_id, DealDocumentRow.workspace_id == workspace_id))
    if run.target_row_ids:
        input_query = input_query.where(TabularSubjectSourceRow.row_id.in_(run.target_row_ids))
    input_files = set((await session.scalars(input_query)).all())
    input_files.update(source["detail"]["file_id"] for source in review.context_sources or []
                       if source.get("source_type") == "vault" and (source.get("detail") or {}).get("file_id")
                       and (not run.target_row_ids or source.get("row_id") in [None, *run.target_row_ids]))
    if input_files != permitted_sources:
        raise ValueError("Ground truth must cover exactly the executed input files, including unsuccessful evidence")
    snapshot = await build_tabular_output_context(session, review)
    actual: dict[tuple[str, str], dict[str, Any]] = {}
    for row in snapshot["rows"]:
        for column in snapshot["columns"]:
            key = column["key"]
            cell = row["cells"].get(key)
            if cell is None or cell["cell_id"] not in by_cell:
                continue
            event = by_cell[cell["cell_id"]]
            sources = row["sources"].get(key, [])
            if event.event_type == "cell_completed":
                if event.payload.get("revision_number") != cell["revision_number"] or event.payload.get("result_fingerprint") != result_fingerprint(row["values"].get(key), sources):
                    raise ValueError("Cell evidence changed since this run; measure a new execution")
            elif event.event_type != "cell_failed" or cell["execution_status"] != "failed":
                raise ValueError("Cell execution no longer matches the requested run")
            if any(source.get("vault_file_id") and source["vault_file_id"] not in permitted_sources for source in sources):
                raise ValueError("The ground truth omits an executed source document")
            actual[(row["record_key"], key)] = {"value": row["values"].get(key), "sources": sources,
                                                 "status": cell["execution_status"], "cell_id": cell["cell_id"]}
    expected = {}
    for truth in ground_truth.get("cells") or []:
        position = (truth["record_key"], truth["column_key"])
        if position in expected:
            raise ValueError("Duplicate ground-truth cell")
        if truth.get("expected_status", "completed") not in {"completed", "failed", "not_applicable"}:
            raise ValueError("Unsupported expected cell status")
        expected[position] = truth
    if not expected or set(actual) - set(expected):
        raise ValueError("The adjudication must cover every executed cell")
    results = []
    for position, truth in expected.items():
        observed = actual.get(position)
        expected_status = truth.get("expected_status", "completed")
        correct = bool(observed and observed["status"] == expected_status)
        if expected_status == "completed" and observed is not None:
            correct = correct and result_fingerprint(observed["value"], []) == result_fingerprint(truth.get("value"), [])
        support = bool(observed and truth.get("sources"))
        for expected_source in truth.get("sources") or []:
            if observed is None or not any(
                source.get("vault_file_id") == expected_source.get("vault_file_id")
                and source.get("quoted_text") == expected_source.get("quoted_text")
                and all((source.get("source_locator") or {}).get(key) == value
                        for key, value in (expected_source.get("locator") or {}).items())
                for source in observed["sources"]
            ):
                support = False
        correct = correct and (support if expected_status == "completed" and truth.get("sources") else True)
        silently_wrong = bool(observed and observed["status"] == "completed" and not correct)
        results.append({"record_key": position[0], "column_key": position[1], "correct": correct,
                        "source_location_correct": support, "silent_false_admission": silently_wrong})
    professional_result = []
    for position, observed in sorted(actual.items()):
        semantic_sources = []
        for source in observed["sources"]:
            locator = dict(source.get("source_locator") or {})
            semantic_sources.append({
                "vault_file_id": source.get("vault_file_id"),
                "quoted_text": source.get("quoted_text"),
                "source_hash": source.get("source_hash"),
                "locator": {
                    key: locator.get(key)
                    for key in (
                        "page", "sheet", "table", "row", "column", "column_label",
                        "cell", "cell_range", "node_id", "node_kind", "node_hash",
                    )
                    if locator.get(key) is not None
                },
            })
        professional_result.append({
            "record_key": position[0],
            "column_key": position[1],
            "status": observed["status"],
            "value": observed["value"],
            "sources": sorted(
                semantic_sources,
                key=lambda item: json.dumps(item, sort_keys=True, default=str),
            ),
        })
    professional_result_fingerprint = hashlib.sha256(
        json.dumps(professional_result, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()
    return {
        "schema_version": "tabular-run-observation-v1", "run_id": run.id, "tabular_id": review.id,
        "tabular_version": review.version, "source_kind": ground_truth["source_kind"],
        "context_kind": "deal" if review.deal_id else "independent",
        "ground_truth_sha256": hashlib.sha256(json.dumps(ground_truth, sort_keys=True).encode()).hexdigest(),
        "professional_result_fingerprint": professional_result_fingerprint,
        "source_receipts": source_receipts, "cells": results, "expected_cell_count": len(expected),
        "observed_cell_count": len(actual), "correct_cell_count": sum(result["correct"] for result in results),
        "silent_false_admission_count": sum(result["silent_false_admission"] for result in results),
        "execution_verified": True, "permission_and_adjudication_independently_verified": False,
        "production_ready": False,
    }


def compare_tabular_context_observations(
    independent: dict[str, Any],
    deal: dict[str, Any],
) -> dict[str, Any]:
    """Verify that Deal context did not change the professional result."""
    observations = {independent.get("context_kind"): independent, deal.get("context_kind"): deal}
    if set(observations) != {"independent", "deal"}:
        raise ValueError("Context parity requires one independent and one Deal execution")
    if any(item.get("execution_verified") is not True for item in observations.values()):
        raise ValueError("Context parity requires byte-verified persisted executions")
    independent = observations["independent"]
    deal = observations["deal"]
    if independent.get("source_kind") != deal.get("source_kind"):
        raise ValueError("Context executions must use the same source kind")
    if independent.get("ground_truth_sha256") != deal.get("ground_truth_sha256"):
        raise ValueError("Context executions must use the same adjudicated truth")

    def source_package(observation: dict[str, Any]) -> tuple[tuple[str, str], ...]:
        return tuple(sorted(
            (str(source.get("vault_file_id") or ""), str(source.get("sha256") or ""))
            for source in observation.get("source_receipts") or []
        ))

    if not source_package(independent) or source_package(independent) != source_package(deal):
        raise ValueError("Context executions must use the same byte-verified source package")
    independent_fingerprint = str(independent.get("professional_result_fingerprint") or "")
    deal_fingerprint = str(deal.get("professional_result_fingerprint") or "")
    if not independent_fingerprint or independent_fingerprint != deal_fingerprint:
        raise ValueError("Deal context changed the professional result")
    pair_payload = {
        "source_package": source_package(independent),
        "ground_truth_sha256": independent["ground_truth_sha256"],
        "professional_result_fingerprint": independent_fingerprint,
        "run_ids": sorted((str(independent["run_id"]), str(deal["run_id"]))),
    }
    return {
        "schema_version": "tabular-context-parity-v1",
        "equivalent": True,
        "professional_result_fingerprint": independent_fingerprint,
        "pair_receipt_sha256": hashlib.sha256(
            json.dumps(pair_payload, sort_keys=True, default=str).encode()
        ).hexdigest(),
        "production_ready": False,
    }
