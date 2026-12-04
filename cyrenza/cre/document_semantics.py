"""Deterministic long-form structure derived from citeable source nodes.

This layer does not interpret commercial meaning. It exposes the legal and
professional-document structures that a constrained extractor needs: section
headings, numbered clauses, defined terms, exhibits, and cross-references.
Every derived node retains the exact source node and locator.
"""
from __future__ import annotations

import re
from typing import Any

_SOURCE_KINDS = frozenset({
    "page", "region", "paragraph", "text_block", "email_body",
    "speaker_notes", "footnote", "endnote",
})
_HEADING_PATTERN = re.compile(
    r"^(?P<label>(?:section|article)\s+[a-z0-9ivx.-]+|"
    r"(?:exhibit|schedule|annex|appendix)\s+[a-z0-9ivx.-]+)\b(?P<title>.*)$",
    re.IGNORECASE,
)
_NUMBERED_CLAUSE_PATTERN = re.compile(
    r"^(?P<label>(?:\d+(?:\.\d+){0,5}|[a-z]|[ivxlcdm]+)[.)])\s+\S",
    re.IGNORECASE,
)
_DEFINED_TERM_PATTERNS = (
    re.compile(
        r"^[\"“](?P<term>[^\"”]{2,100})[\"”]\s+"
        r"(?:(?:shall\s+)?mean|means|has\s+the\s+meaning)\b(?P<definition>.+)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?P<term>[A-Z][A-Za-z0-9 /&'()-]{1,80})\s+"
        r"(?:(?:shall\s+)?mean|means)\b(?P<definition>.+)$",
    ),
)
_REFERENCE_PATTERN = re.compile(
    r"\b(?P<label>(?:section|article)\s+[a-z0-9ivx.-]+|"
    r"(?:exhibit|schedule|annex|appendix)\s+[a-z0-9ivx.-]+)\b",
    re.IGNORECASE,
)


def derive_semantic_nodes(
    source_nodes: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return source-linked semantic nodes and complete graph metrics."""
    readable = _atomic_sources(source_nodes)
    derived: list[dict[str, Any]] = []
    headings: dict[str, str] = {}
    definitions: dict[str, str] = {}
    pending_references: list[dict[str, Any]] = []
    for source in readable:
        source_id = str(source["id"])
        locator = dict(source.get("locator") or {})
        lines = [
            line.strip() for line in str(source.get("text") or "").splitlines()
            if line.strip()
        ] or [str(source.get("text") or "").strip()]
        for line_position, line in enumerate(lines, start=1):
            suffix = f"{source_id}:line:{line_position}"
            heading = _HEADING_PATTERN.match(line)
            heading_label = None
            if heading:
                label = _normalize_label(heading.group("label"))
                heading_label = label
                kind = (
                    "exhibit"
                    if label.startswith(("exhibit ", "schedule ", "annex ", "appendix "))
                    else "section"
                )
                node_id = f"semantic:{suffix}:{kind}"
                derived.append(_semantic_node(
                    node_id,
                    kind,
                    line,
                    source=source,
                    locator=locator,
                    attributes={"label": label},
                ))
                headings.setdefault(label, node_id)
            if _NUMBERED_CLAUSE_PATTERN.match(line):
                derived.append(_semantic_node(
                    f"semantic:{suffix}:clause",
                    "clause",
                    line,
                    source=source,
                    locator=locator,
                ))
            for pattern in _DEFINED_TERM_PATTERNS:
                match = pattern.match(line)
                if match is None:
                    continue
                term = re.sub(r"\s+", " ", match.group("term")).strip()
                definition = match.group("definition").strip()
                node_id = f"semantic:{suffix}:defined-term"
                derived.append(_semantic_node(
                    node_id,
                    "defined_term",
                    line,
                    source=source,
                    locator=locator,
                    attributes={"term": term, "definition": definition},
                ))
                definitions.setdefault(term.casefold(), node_id)
                break
            seen_references: set[str] = set()
            for position, reference in enumerate(
                _REFERENCE_PATTERN.finditer(line), start=1,
            ):
                label = _normalize_label(reference.group("label"))
                if heading_label == label and reference.start() == 0:
                    continue
                if label in seen_references:
                    continue
                seen_references.add(label)
                pending_references.append(_semantic_node(
                    f"semantic:{suffix}:reference:{position}",
                    "cross_reference",
                    reference.group("label"),
                    source=source,
                    locator=locator,
                    attributes={"label": label},
                ))
    unresolved = 0
    for reference_node in pending_references:
        label = str(reference_node["attributes"]["label"])
        target_id = headings.get(label)
        if target_id:
            reference_node["attributes"]["target_node_id"] = target_id
        else:
            reference_node["attributes"]["unresolved"] = True
            unresolved += 1
        derived.append(reference_node)
    metrics = {
        "source_node_count": len(readable),
        "semantic_node_count": len(derived),
        "section_count": sum(node["kind"] == "section" for node in derived),
        "clause_count": sum(node["kind"] == "clause" for node in derived),
        "defined_term_count": len(definitions),
        "exhibit_count": sum(node["kind"] == "exhibit" for node in derived),
        "cross_reference_count": len(pending_references),
        "resolved_cross_reference_count": len(pending_references) - unresolved,
        "unresolved_cross_reference_count": unresolved,
    }
    return derived, metrics


def _atomic_sources(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    parent_ids = {
        str(node.get("parent_id")) for node in nodes if node.get("parent_id")
    }
    return [
        node for node in nodes
        if node.get("kind") in _SOURCE_KINDS
        and str(node.get("text") or "").strip()
        and not (node.get("kind") == "page" and str(node.get("id")) in parent_ids)
    ]


def _semantic_node(
    node_id: str,
    kind: str,
    text: str,
    *,
    source: dict[str, Any],
    locator: dict[str, Any],
    attributes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "kind": kind,
        "text": text,
        "locator": locator,
        "parent_id": str(source["id"]),
        "attributes": {
            "source_node_id": str(source["id"]),
            **{
                key: value
                for key, value in dict(source.get("attributes") or {}).items()
                if key in {
                    "review_required", "text_truncated", "confidence",
                    "source_resolution", "extraction_method",
                }
            },
            **dict(attributes or {}),
        },
    }


def _normalize_label(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


__all__ = ["derive_semantic_nodes"]
