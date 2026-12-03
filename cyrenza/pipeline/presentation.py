"""Bounded customer-facing projections for Assistant tool results."""

from __future__ import annotations

import hashlib
import json
from typing import Any

_TABLE_KINDS = {"collection", "comparison", "schedule"}
_RESOURCE_KINDS = {"document", "resource"}
_KINDS = _TABLE_KINDS | _RESOURCE_KINDS | {"analysis", "attention"}
_ALIGNMENTS = {"left", "right"}
_REFERENCE_KINDS = {
    "artifact",
    "deal",
    "deal_precedent",
    "firm_standard",
    "performance_learning",
    "tabular",
    "vault_file",
}
_VALUE_KINDS = {
    "assumption",
    "calculation",
    "fact",
    "interpretation",
    "precedent",
    "standard",
}
_SEVERITIES = {"information", "material", "blocking"}
_PRIMITIVES = (str, int, float, bool, type(None))


def normalize_assistant_presentation(value: Any) -> dict[str, Any] | None:
    """Return the safe wire subset or ``None`` for an invalid projection.

    Tools opt into this contract. The normalizer is deliberately lossy: raw
    tool dictionaries, arbitrary markup, external URLs, and unbounded content
    never become customer-facing merely because a tool returned them.
    """

    if not isinstance(value, dict) or value.get("kind") not in _KINDS:
        return None
    title = _text(value.get("title"), 160)
    if not title:
        return None

    columns: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    raw_columns = value.get("columns")
    if not isinstance(raw_columns, list):
        raw_columns = []
    for raw in raw_columns[:12]:
        if not isinstance(raw, dict):
            continue
        key = _identifier(raw.get("key"))
        label = _text(raw.get("label"), 80)
        if not key or not label or key in seen_keys:
            continue
        column = {"key": key, "label": label}
        if raw.get("align") in _ALIGNMENTS:
            column["align"] = raw["align"]
        columns.append(column)
        seen_keys.add(key)
    rows: list[dict[str, Any]] = []
    raw_rows = value.get("rows")
    if not isinstance(raw_rows, list):
        raw_rows = []
    for raw in raw_rows[:50]:
        if not isinstance(raw, dict) or not isinstance(raw.get("values"), dict):
            continue
        values = {column["key"]: _primitive(raw["values"].get(column["key"])) for column in columns}
        row: dict[str, Any] = {"values": values}
        row_id = _text(raw.get("id"), 128)
        if row_id:
            row["id"] = row_id
        href = _local_href(raw.get("href"))
        if href:
            row["href"] = href
        reference = _reference(raw.get("reference"))
        if reference:
            row["reference"] = reference
        rows.append(row)

    reference = _reference(value.get("reference"))
    metrics = _metrics(value.get("metrics"))
    attention = _attention(value.get("attention"))

    kind = value["kind"]
    if kind in _TABLE_KINDS and not columns:
        return None
    if kind in _RESOURCE_KINDS and not reference:
        return None
    if kind == "analysis" and not metrics:
        return None
    if kind == "attention" and not attention:
        return None

    result: dict[str, Any] = {
        "kind": kind,
        "title": title,
    }
    if columns:
        result["columns"] = columns
        result["rows"] = rows
    if reference:
        result["reference"] = reference
    if metrics:
        result["metrics"] = metrics
    if attention:
        result["attention"] = attention
    for key, cap in (("summary", 500), ("empty_message", 200)):
        text = _text(value.get(key), cap)
        if text:
            result[key] = text
    presentation_id = _text(value.get("presentation_id"), 128)
    if presentation_id:
        result["presentation_id"] = presentation_id
    return result


def public_assistant_result_id(
    value: Any,
    presentation: dict[str, Any],
) -> str | None:
    """Return a stable opaque result key without exposing tool identity."""

    if not isinstance(value, dict):
        return None
    basis = _text(
        presentation.get("presentation_id") or value.get("tool_use_id") or value.get("id"),
        256,
    )
    if not basis:
        return None
    digest = hashlib.sha256(f"assistant-result:{basis}".encode()).hexdigest()[:24]
    return f"result-{digest}"


def normalize_assistant_document(value: Any) -> dict[str, Any] | None:
    """Return the one bounded document-result shape used on every read path.

    Renderer telemetry, internal authority identity, material-state names and raw
    synthesis payloads are intentionally excluded. The download target must be
    a local authenticated route; a tool cannot turn an arbitrary external URL
    into a trusted Cyrenza output.
    """

    if not isinstance(value, dict):
        return None
    artifact_id = _text(value.get("artifact_id"), 128)
    title = _text(value.get("title"), 240)
    fmt = _identifier(str(value.get("format") or "").lower())[:24]
    filename = _text(value.get("filename"), 260)
    download_url = _local_href(value.get("download_url"))
    if not all((artifact_id, title, fmt, filename, download_url)):
        return None
    try:
        size_bytes = max(0, int(value.get("size_bytes") or 0))
    except (TypeError, ValueError):
        return None
    document: dict[str, Any] = {
        "artifact_id": artifact_id,
        "title": title,
        "format": fmt,
        "filename": filename,
        "download_url": download_url,
        "size_bytes": size_bytes,
        "actions": [],
    }
    artifact_type = _identifier(value.get("artifact_type"))[:80]
    if artifact_type:
        document["artifact_type"] = artifact_type
    # Ordinary documents are already durable and findable in their conversation
    # and Collection. Do not resurrect manual Vault/Deal filing on reprojection.
    return document


def project_assistant_results(value: Any) -> list[dict[str, Any]]:
    """Return durable customer results without the tool call that produced them.

    The same presentation appears in the live ``result`` SSE event and on a
    conversation reload.  Tool ids, names, inputs, timings, byte sizes and
    errors remain private execution records.
    """

    if not isinstance(value, list):
        return []
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in value[:100]:
        if not isinstance(item, dict):
            continue
        presentation = normalize_assistant_presentation(item.get("presentation"))
        if presentation:
            result_id = public_assistant_result_id(item, presentation)
            if result_id and result_id not in seen:
                seen.add(result_id)
                results.append(
                    {
                        "result_id": result_id,
                        "kind": "presentation",
                        "presentation": presentation,
                    }
                )
        document = normalize_assistant_document(item.get("artifact"))
        if document is None and item.get("name") == "professional_production" and item.get("result_is_error") is False:
            # Some saved turns predate the document projection. Read the exact
            # successful private receipt, never infer a file from prose or
            # mutate the historical message. Read-path authorization still
            # covers every receipt reference before this projection is used.
            try:
                result = json.loads(item.get("result_content") or "{}")
            except (TypeError, ValueError, RecursionError):
                result = None
            document = normalize_assistant_document(result)
        if document:
            result_id = str(document["artifact_id"])
            if result_id not in seen:
                seen.add(result_id)
                results.append(
                    {
                        "result_id": result_id,
                        "kind": "document",
                        "document": document,
                    }
                )
    return results


def project_assistant_message_metadata(value: Any) -> dict[str, Any]:
    """Allow only user-meaningful terminal state onto a restored message."""

    if not isinstance(value, dict):
        return {}
    projected: dict[str, Any] = {}
    duration = value.get("duration_ms")
    if isinstance(duration, int) and not isinstance(duration, bool) and duration >= 0:
        projected["duration_ms"] = duration
    notes = value.get("work_notes")
    if isinstance(notes, list):
        projected["work_notes"] = [note[:4000] for note in notes[:8] if isinstance(note, str) and note.strip()]
    stop_reason = _text(value.get("stop_reason") or value.get("finish_reason"), 40)
    if stop_reason:
        projected["stop_reason"] = stop_reason
    for key in ("partial", "recoverable", "stale"):
        if isinstance(value.get(key), bool):
            projected[key] = value[key]
    raw_error = value.get('error')
    error = (_text(raw_error, 500) if isinstance(raw_error, str) else
             'This response could not be completed.' if raw_error is not None else '')
    if error:
        projected["error"] = error
    stale_reason = _text(value.get("stale_reason"), 500)
    if stale_reason:
        projected["stale_reason"] = stale_reason
    warnings = value.get("safety_warnings")
    if isinstance(warnings, list):
        projected["safety_warnings"] = [
            {
                "type": _text(item.get("type"), 80),
                "message": _text(item.get("message"), 500),
                "severity": _text(item.get("severity") or "warning", 24),
            }
            for item in warnings[:20]
            if isinstance(item, dict) and item.get("message")
        ]
    return projected


def project_assistant_row_metadata(row: Any) -> dict[str, Any]:
    """Restore terminal state even for older rows without public metadata."""
    source = dict(getattr(row, "metadata_", None) or {})
    stop_reason = getattr(row, "stop_reason", None)
    if stop_reason in {"error", "timeout", "interrupted", "cancelled"}:
        source.update({"stop_reason": stop_reason, "partial": True,
            "error": source.get("error") or
            "The response did not finish. Any saved result remains available to inspect."})
    return project_assistant_message_metadata(source)


def _text(value: Any, cap: int) -> str:
    return str(value or "").strip()[:cap]


def _identifier(value: Any) -> str:
    candidate = _text(value, 64)
    return candidate if candidate.replace("_", "").replace("-", "").isalnum() else ""


def _primitive(value: Any) -> str | int | float | bool | None:
    if not isinstance(value, _PRIMITIVES):
        return None
    if isinstance(value, str):
        return value[:500]
    return value


def _local_href(value: Any) -> str:
    candidate = _text(value, 500)
    return candidate if candidate.startswith("/") and not candidate.startswith("//") else ""


def _reference(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict) or value.get("kind") not in _REFERENCE_KINDS:
        return None
    reference_id = _text(value.get("id"), 128)
    title = _text(value.get("title"), 200)
    if not reference_id or not title:
        return None
    result = {"kind": value["kind"], "id": reference_id, "title": title}
    href = _local_href(value.get("href"))
    if href:
        result["href"] = href
    return result


def _metrics(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    metrics: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for raw in value[:24]:
        if not isinstance(raw, dict):
            continue
        key = _identifier(raw.get("key"))
        label = _text(raw.get("label"), 100)
        if not key or not label or key in seen_keys:
            continue
        metric: dict[str, Any] = {
            "key": key,
            "label": label,
            "value": _primitive(raw.get("value")),
        }
        unit = _text(raw.get("unit"), 32)
        if unit:
            metric["unit"] = unit
        if raw.get("value_kind") in _VALUE_KINDS:
            metric["value_kind"] = raw["value_kind"]
        reference = _reference(raw.get("reference"))
        if reference:
            metric["reference"] = reference
        metrics.append(metric)
        seen_keys.add(key)
    return metrics


def _attention(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    items: list[dict[str, Any]] = []
    for raw in value[:24]:
        if not isinstance(raw, dict):
            continue
        title = _text(raw.get("title"), 160)
        if not title:
            continue
        item: dict[str, Any] = {
            "title": title,
            "severity": (raw["severity"] if raw.get("severity") in _SEVERITIES else "material"),
        }
        item_id = _text(raw.get("id"), 128)
        detail = _text(raw.get("detail"), 500)
        status = _text(raw.get("status"), 64)
        reference = _reference(raw.get("reference"))
        if item_id:
            item["id"] = item_id
        if detail:
            item["detail"] = detail
        if status:
            item["status"] = status
        if reference:
            item["reference"] = reference
        items.append(item)
    return items


__all__ = [
    "normalize_assistant_presentation",
    "public_assistant_result_id",
    "project_assistant_message_metadata",
    "project_assistant_row_metadata",
    "project_assistant_results",
]
