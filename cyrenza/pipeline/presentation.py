"""Bounded customer-facing projections for Assistant tool results."""

from __future__ import annotations

from typing import Any

_KINDS = {"collection", "comparison"}
_ALIGNMENTS = {"left", "right"}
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
    raw_columns = value.get("columns")
    raw_rows = value.get("rows")
    if not title or not isinstance(raw_columns, list) or not isinstance(raw_rows, list):
        return None

    columns: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for raw in raw_columns[:8]:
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
    if not columns:
        return None

    rows: list[dict[str, Any]] = []
    for raw in raw_rows[:25]:
        if not isinstance(raw, dict) or not isinstance(raw.get("values"), dict):
            continue
        values = {
            column["key"]: _primitive(raw["values"].get(column["key"]))
            for column in columns
        }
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

    result: dict[str, Any] = {
        "kind": value["kind"],
        "title": title,
        "columns": columns,
        "rows": rows,
    }
    for key, cap in (("summary", 500), ("empty_message", 200)):
        text = _text(value.get(key), cap)
        if text:
            result[key] = text
    presentation_id = _text(value.get("presentation_id"), 128)
    if presentation_id:
        result["presentation_id"] = presentation_id
    return result


def project_assistant_tool_call(value: Any) -> dict[str, Any] | None:
    """Return the customer-safe representation of one persisted tool call.

    Live ``tool_result`` events already expose a deliberately narrow wire
    contract.  Persisted ``MessageRow.tool_calls`` contain substantially more
    execution state so the model can continue a turn and authenticated
    diagnostics can inspect a result.  Conversation reload and stream-state
    recovery must not accidentally turn that private execution record into a
    second, broader client contract.

    The projection also normalises the historical ``id``/``name`` persistence
    keys into the same ``tool_use_id``/``tool_name`` keys used on the SSE wire.
    Raw input, result content, internal errors, and arbitrary dictionaries are
    intentionally omitted.
    """

    if not isinstance(value, dict):
        return None
    tool_use_id = _text(value.get("tool_use_id") or value.get("id"), 128)
    tool_name = _identifier(value.get("tool_name") or value.get("name"))
    if not tool_use_id or not tool_name:
        return None

    result: dict[str, Any] = {
        "tool_use_id": tool_use_id,
        "tool_name": tool_name,
        "is_error": bool(value.get("result_is_error", value.get("is_error", False))),
    }
    display_label = _text(value.get("display_label"), 240)
    if display_label:
        result["display_label"] = display_label
    preview_text = _text(
        value.get("preview_text") or value.get("result_preview"), 120,
    )
    if preview_text:
        result["preview_text"] = preview_text

    execution_time_ms = _bounded_number(
        value.get("execution_time_ms"), minimum=0.0, maximum=86_400_000.0,
    )
    if execution_time_ms is not None:
        result["execution_time_ms"] = round(execution_time_ms, 1)
    full_size_bytes = _bounded_integer(
        value.get("full_size_bytes", value.get("result_full_size_bytes")),
        minimum=0,
        maximum=1_073_741_824,
    )
    if full_size_bytes is not None:
        result["full_size_bytes"] = full_size_bytes

    presentation = normalize_assistant_presentation(value.get("presentation"))
    if presentation:
        result["presentation"] = presentation
    return result


def project_assistant_tool_calls(value: Any) -> list[dict[str, Any]]:
    """Project a persisted collection through :func:`project_assistant_tool_call`."""

    if not isinstance(value, list):
        return []
    projected: list[dict[str, Any]] = []
    for item in value[:100]:
        tool_call = project_assistant_tool_call(item)
        if tool_call:
            projected.append(tool_call)
    return projected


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


def _bounded_number(
    value: Any, *, minimum: float, maximum: float,
) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    if numeric != numeric or numeric in {float("inf"), float("-inf")}:
        return None
    return max(minimum, min(maximum, numeric))


def _bounded_integer(
    value: Any, *, minimum: int, maximum: int,
) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return max(minimum, min(maximum, value))


def _local_href(value: Any) -> str:
    candidate = _text(value, 500)
    return candidate if candidate.startswith("/") and not candidate.startswith("//") else ""


def _reference(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict) or value.get("kind") != "vault_file":
        return None
    reference_id = _text(value.get("id"), 128)
    title = _text(value.get("title"), 200)
    if not reference_id or not title:
        return None
    return {"kind": "vault_file", "id": reference_id, "title": title}


__all__ = [
    "normalize_assistant_presentation",
    "project_assistant_tool_call",
    "project_assistant_tool_calls",
]
