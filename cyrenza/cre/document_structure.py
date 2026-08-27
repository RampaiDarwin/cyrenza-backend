"""Canonical document representation shared by every CRE extractor."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from cyrenza.models import VaultDocumentStructureRow, VaultFileRow

REPRESENTATION_VERSION = "document-graph-v1"
INTERPRETABLE_DOCUMENT_TYPES = frozenset({
    "pdf", "doc", "docx", "xlsx", "xls", "csv", "image", "txt", "markdown",
    "html", "json", "pptx", "eml",
})
_MAX_NODES = 25_000
_MAX_NODE_TEXT = 10_000


@dataclass(frozen=True)
class CanonicalDocument:
    status: str
    source_hash: str
    nodes: tuple[dict[str, Any], ...]
    metrics: dict[str, Any]
    error: str | None = None

    @property
    def by_id(self) -> dict[str, dict[str, Any]]:
        return {str(node["id"]): node for node in self.nodes}

    @property
    def text(self) -> str:
        return "\n".join(
            str(node.get("text") or "")
            for node in self.nodes
            if node.get("kind") in {
                "page", "paragraph", "table", "table_row", "table_cell",
                "slide", "text_block", "speaker_notes", "email_header",
                "email_body", "comment", "footnote", "endnote",
            }
        )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def _node(
    node_id: str,
    kind: str,
    text: Any,
    *,
    locator: dict[str, Any] | None = None,
    parent_id: str | None = None,
    attributes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cleaned = str(text or "").strip()[:_MAX_NODE_TEXT]
    location = dict(locator or {})
    return {
        "id": node_id,
        "kind": kind,
        "text": cleaned,
        "locator": location,
        "parent_id": parent_id,
        "attributes": dict(attributes or {}),
        "source_hash": _hash_text(
            f"{node_id}|{cleaned}|{sorted(location.items())}"
        ),
    }


def build_canonical_document(
    *,
    file_row: VaultFileRow,
    extraction: dict[str, Any],
) -> CanonicalDocument:
    """Normalize parser-specific output into stable, citeable document nodes."""
    document_type = str(file_row.document_type or "").lower()
    if document_type not in INTERPRETABLE_DOCUMENT_TYPES:
        source_hash = str(file_row.content_hash or _hash_text(file_row.storage_path))
        return CanonicalDocument(
            status="unsupported",
            source_hash=source_hash,
            nodes=(),
            metrics={"document_type": document_type, "node_count": 0},
            error=f"Unsupported document type: {document_type or 'unknown'}",
        )

    raw_text = str(extraction.get("text") or "")
    quality = dict(extraction.get("quality") or {})
    pages = list(extraction.get("pages") or [])
    tables = list(extraction.get("tables") or [])
    workbook = dict(extraction.get("workbook") or {})
    native_structure = dict(extraction.get("native_structure") or {})
    coverage = dict(extraction.get("coverage") or {})
    legacy_conversion = dict(extraction.get("legacy_conversion") or {})
    source_hash = str(file_row.content_hash or _hash_text(raw_text))
    nodes: list[dict[str, Any]] = []

    # Workbooks have executable and structural semantics beyond the values
    # visible in their rectangular tables. Keep formulas and names inspectable
    # without suggesting that Cyrenza can safely round-trip arbitrary models.
    if workbook:
        workbook_id = "workbook:1"
        nodes.append(_node(
            workbook_id,
            "workbook",
            str(file_row.filename or "Workbook"),
            attributes={
                "status": workbook.get("status"),
                "format": workbook.get("format"),
                "round_trip_status": workbook.get("round_trip_status"),
                "evidence_use": workbook.get("evidence_use"),
                "unsupported_features": list(
                    workbook.get("unsupported_features") or []
                ),
            },
        ))
        for position, sheet in enumerate(workbook.get("sheets") or (), start=1):
            sheet_name = str(sheet.get("name") or f"Sheet {position}")
            nodes.append(_node(
                f"{workbook_id}:sheet:{position}",
                "workbook_sheet",
                sheet_name,
                locator={"sheet": sheet_name},
                parent_id=workbook_id,
                attributes={
                    key: value for key, value in dict(sheet).items()
                    if key != "name"
                },
            ))
        for position, formula in enumerate(
            workbook.get("formula_locators") or (), start=1,
        ):
            sheet_name = str(formula.get("sheet") or "")
            formula_cell_range = str(formula.get("cell_range") or "")
            nodes.append(_node(
                f"{workbook_id}:formula:{position}",
                "formula_cell",
                formula.get("formula"),
                locator={"sheet": sheet_name, "cell_range": formula_cell_range},
                parent_id=workbook_id,
            ))
        for position, name in enumerate(
            workbook.get("defined_names") or (), start=1,
        ):
            nodes.append(_node(
                f"{workbook_id}:name:{position}",
                "defined_name",
                name.get("reference"),
                locator={"defined_name": str(name.get("name") or "")},
                parent_id=workbook_id,
                attributes={
                    key: value for key, value in dict(name).items()
                    if key not in {"name", "reference"}
                },
            ))

    # Native Office/email nodes preserve sections, slides, headers, notes,
    # comments, body parts, attachments, and their source-native locators.
    # They are recovered inside the same isolated parser process as text/OCR.
    for native in native_structure.get("nodes") or ():
        native_id = str(native.get("id") or f"native:{len(nodes) + 1}")
        nodes.append(_node(
            native_id,
            str(native.get("kind") or "native_block"),
            native.get("text"),
            locator=dict(native.get("locator") or {}),
            parent_id=(
                str(native.get("parent_id"))
                if native.get("parent_id") else None
            ),
            attributes=dict(native.get("attributes") or {}),
        ))

    # Page nodes retain readable context; region children preserve exact boxes.
    for page in pages:
        page_number = int(page.get("page_number") or len(nodes) + 1)
        regions = list(page.get("layout_regions") or [])
        page_text = "\n".join(
            str(region.get("text") or "").strip()
            for region in regions if str(region.get("text") or "").strip()
        ) or str(page.get("text") or "").strip()
        page_id = f"page:{page_number}"
        nodes.append(_node(
            page_id,
            "page",
            page_text,
            locator={"page": page_number},
            attributes={
                "processing_state": page.get("state"),
                "confidence": page.get("confidence"),
                "width": page.get("width"),
                "height": page.get("height"),
                "rotation": page.get("rotation"),
                "rotation_applied": page.get("rotation_applied"),
                "extraction_method": page.get("method"),
                "warnings": list(page.get("warnings") or ()),
                "truncated": bool(page.get("truncated")),
            },
        ))
        for position, region in enumerate(regions, start=1):
            text = str(region.get("text") or "").strip()
            if not text:
                continue
            nodes.append(_node(
                f"{page_id}:region:{position}",
                "region",
                text,
                locator={
                    "page": page_number,
                    "bounding_box": list(region.get("bbox") or []),
                },
                parent_id=page_id,
                attributes={
                    "region_kind": region.get("kind"),
                    "confidence": region.get("confidence"),
                    "source_resolution": region.get("source_resolution"),
                    "rotation_applied": region.get("rotation_applied"),
                    "ensemble_disagreements": list(
                        region.get("ensemble_disagreements") or ()
                    ),
                    "raw_ocr_text": region.get("raw_text"),
                    "normalizations": list(region.get("normalizations") or ()),
                },
            ))

    # Parser tables become row and cell nodes. Cell locations are exact for
    # spreadsheets and structurally exact for PDF/DOCX tables.
    for table_position, table in enumerate(tables, start=1):
        headers = [str(value or "").strip() for value in table.get("headers") or []]
        rows = [list(row) for row in table.get("rows") or [] if isinstance(row, (list, tuple))]
        sheet = str(table.get("sheet") or "") or None
        page = int(table["page"]) if table.get("page") is not None else None
        table_id = f"table:{table_position}"
        table_locator = {
            key: value for key, value in {
                "sheet": sheet,
                "page": page,
                "slide": table.get("slide"),
                "shape": table.get("shape"),
                "table": table_position,
            }.items() if value is not None
        }
        nodes.append(_node(
            table_id,
            "table",
            " | ".join(headers),
            locator=table_locator,
            attributes={
                "headers": headers,
                "row_count": len(rows),
                "extraction_method": table.get("extraction_method"),
                "source_resolution": table.get("source_resolution"),
                "confidence": table.get("confidence"),
            },
        ))
        cell_boxes = list(table.get("cell_boxes") or [])
        cell_confidences = list(table.get("cell_confidences") or [])
        for row_position, row in enumerate(rows, start=2):
            row_id = f"{table_id}:row:{row_position}"
            values = [row[index] if index < len(row) else None for index in range(len(headers))]
            nodes.append(_node(
                row_id,
                "table_row",
                " | ".join(str(value or "") for value in values),
                locator={**table_locator, "row": row_position},
                parent_id=table_id,
                attributes={"values": values},
            ))
            for column_position, header in enumerate(headers, start=1):
                value = values[column_position - 1]
                if value is None or str(value).strip() == "":
                    continue
                column_letter = _column_letter(column_position)
                cell_range = f"{column_letter}{row_position}" if sheet else None
                source_row_index = row_position - 2
                bounding_box = None
                if source_row_index < len(cell_boxes):
                    source_boxes = list(cell_boxes[source_row_index] or [])
                    if column_position - 1 < len(source_boxes):
                        bounding_box = list(source_boxes[column_position - 1] or [])
                source_confidence = table.get("confidence")
                if source_row_index < len(cell_confidences):
                    source_confidences = list(
                        cell_confidences[source_row_index] or []
                    )
                    if column_position - 1 < len(source_confidences):
                        source_confidence = source_confidences[column_position - 1]
                nodes.append(_node(
                    f"{row_id}:cell:{column_position}",
                    "table_cell",
                    value,
                    locator={
                        **table_locator,
                        "row": row_position,
                        "column": column_position,
                        "column_label": header,
                        **({"cell_range": cell_range} if cell_range else {}),
                        **({"bounding_box": bounding_box} if bounding_box else {}),
                    },
                    parent_id=row_id,
                    attributes={
                        "header": header,
                        "confidence": source_confidence,
                        "source_resolution": table.get("source_resolution"),
                        "extraction_method": table.get("extraction_method"),
                    },
                ))

    # DOCX, text, HTML, JSON and parser fallbacks do not always expose pages.
    # Preserve paragraph boundaries rather than one untraceable text blob.
    if (
        raw_text.strip()
        and not any(node["kind"] == "page" for node in nodes)
        and not native_structure.get("nodes")
    ):
        paragraphs = [
            _normalize_paragraph(paragraph)
            for paragraph in re.split(r"\n\s*\n|(?<=[.!?])\s+(?=[A-Z])", raw_text)
            if _normalize_paragraph(paragraph)
        ]
        for position, paragraph in enumerate(paragraphs[:5000], start=1):
            nodes.append(_node(
                f"paragraph:{position}",
                "paragraph",
                paragraph,
                locator={"paragraph": position},
            ))

    from cyrenza.cre.document_semantics import derive_semantic_nodes

    semantic_nodes, semantic_metrics = derive_semantic_nodes(nodes)
    for semantic in semantic_nodes:
        nodes.append(_node(
            str(semantic["id"]),
            str(semantic["kind"]),
            semantic.get("text"),
            locator=dict(semantic.get("locator") or {}),
            parent_id=str(semantic.get("parent_id") or "") or None,
            attributes=dict(semantic.get("attributes") or {}),
        ))

    truncated = len(nodes) > _MAX_NODES
    nodes = nodes[:_MAX_NODES]
    readable_nodes = [node for node in nodes if str(node.get("text") or "").strip()]
    unsafe_pages = sum(
        str(page.get("state") or "") in {
            "ocr_required", "unreadable", "ocr_low_confidence",
            "native_low_confidence",
        }
        or bool(page.get("truncated"))
        for page in pages
    )
    error_marker = raw_text.startswith("[Error reading file:")
    workbook_status = str(workbook.get("status") or "")
    native_status = str(native_structure.get("status") or "")
    coverage_complete = coverage.get("complete")
    if (
        legacy_conversion.get("status") in {"failed", "unavailable"}
        or quality.get("method") == "unsupported_legacy_binary"
    ):
        status = "unsupported"
    elif workbook_status in {"unsupported_legacy_binary", "unreadable"}:
        status = "unsupported" if workbook_status.startswith("unsupported") \
            else "unreadable"
    elif error_marker or not readable_nodes:
        status = "unreadable"
    elif (
        unsafe_pages
        or truncated
        or workbook_status == "partial"
        or native_status == "partial"
        or coverage_complete is False
        or "[EXTRACTION TRUNCATED" in raw_text
    ):
        status = "partial"
    else:
        status = "complete"
    metrics = {
        "document_type": document_type,
        "extraction_method": quality.get("method"),
        "quality_confidence": quality.get("confidence"),
        "ocr_used": bool(quality.get("ocr_used")),
        "high_fidelity_retry_attempted": bool(
            quality.get("high_fidelity_retry_attempted")
        ),
        "high_fidelity_retry_selected": bool(
            quality.get("high_fidelity_retry_selected")
        ),
        "page_count": len(pages) or quality.get("page_count"),
        "unsafe_page_count": unsafe_pages,
        "unreadable_page_count": sum(
            str(page.get("state") or "") in {"ocr_required", "unreadable"}
            for page in pages
        ),
        "low_confidence_page_count": sum(
            str(page.get("state") or "") in {
                "ocr_low_confidence", "native_low_confidence",
            }
            for page in pages
        ),
        "truncated_page_count": sum(bool(page.get("truncated")) for page in pages),
        "table_count": len(tables),
        "node_count": len(nodes),
        "region_count": sum(node["kind"] == "region" for node in nodes),
        "cell_count": sum(node["kind"] == "table_cell" for node in nodes),
        "workbook_status": workbook.get("status"),
        "formula_count": workbook.get("formula_count"),
        "defined_name_count": len(workbook.get("defined_names") or ()),
        "workbook_unsupported_features": list(
            workbook.get("unsupported_features") or []
        ),
        "workbook_round_trip_status": workbook.get("round_trip_status"),
        "native_structure_status": native_structure.get("status"),
        "native_structure_warnings": list(
            native_structure.get("warnings") or []
        ),
        "native_structure_metrics": dict(
            native_structure.get("metrics") or {}
        ),
        "structural_coverage": coverage,
        "legacy_conversion": legacy_conversion,
        "long_form_semantics": semantic_metrics,
        "structure_truncated": truncated,
        "char_count": len(raw_text),
    }
    return CanonicalDocument(
        status=status,
        source_hash=source_hash,
        nodes=tuple(nodes),
        metrics=metrics,
        error=("Parser returned unreadable content" if status == "unreadable" else None),
    )


async def create_or_replace_structure(
    session,
    *,
    file_row: VaultFileRow,
    extraction: dict[str, Any] | None = None,
) -> tuple[VaultDocumentStructureRow, CanonicalDocument]:
    if extraction is None:
        if str(file_row.document_type or "").lower() not in INTERPRETABLE_DOCUMENT_TYPES:
            extraction = {}
        else:
            from cyrenza.vault.reader import read_file_with_quality
            extraction = await read_file_with_quality(
                storage_path=file_row.storage_path,
                storage_backend=file_row.storage_backend,
                document_type=file_row.document_type,
            )
            document_type = str(file_row.document_type or "").lower()
            if (
                document_type in {"pdf", "image"}
                and _requires_high_fidelity_retry(extraction)
            ):
                retry = await read_file_with_quality(
                    storage_path=file_row.storage_path,
                    storage_backend=file_row.storage_backend,
                    document_type=file_row.document_type,
                    strategy="hi_fi",
                )
                extraction = _select_extraction(extraction, retry)
    canonical = build_canonical_document(file_row=file_row, extraction=extraction)
    row = await session.scalar(select(VaultDocumentStructureRow).where(
        VaultDocumentStructureRow.vault_file_id == file_row.id,
        VaultDocumentStructureRow.representation_version == REPRESENTATION_VERSION,
        VaultDocumentStructureRow.source_hash == canonical.source_hash,
    ))
    if row is None:
        row = VaultDocumentStructureRow(
            tenant_id=file_row.tenant_id,
            workspace_id=file_row.workspace_id,
            vault_file_id=file_row.id,
            representation_version=REPRESENTATION_VERSION,
            source_hash=canonical.source_hash,
            document_type=file_row.document_type,
            status=canonical.status,
            nodes=list(canonical.nodes),
            metrics=canonical.metrics,
            error=canonical.error,
        )
        session.add(row)
    else:
        row.status = canonical.status
        row.nodes = list(canonical.nodes)
        row.metrics = canonical.metrics
        row.error = canonical.error
    await session.flush()
    return row, canonical


def canonical_from_row(row: VaultDocumentStructureRow) -> CanonicalDocument:
    return CanonicalDocument(
        status=row.status,
        source_hash=row.source_hash,
        nodes=tuple(row.nodes or ()),
        metrics=dict(row.metrics or {}),
        error=row.error,
    )


def citable_nodes(canonical: CanonicalDocument) -> list[dict[str, Any]]:
    """Return every atomic readable node once, with its server-owned locator."""
    parent_ids = {
        str(node.get("parent_id")) for node in canonical.nodes
        if node.get("parent_id")
    }
    eligible = {
        "page", "region", "paragraph", "table_row", "table_cell",
        "text_block", "speaker_notes", "email_header", "email_body",
        "comment", "footnote", "endnote", "clause", "defined_term",
        "exhibit", "cross_reference", "formula_cell", "defined_name",
    }
    selected: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for node in canonical.nodes:
        node_id = str(node.get("id") or "")
        kind = str(node.get("kind") or "")
        content = str(node.get("text") or "").strip()
        if not node_id or not content or kind not in eligible:
            continue
        if kind in {"page", "table_row"} and node_id in parent_ids:
            continue
        locator = dict(node.get("locator") or {})
        signature = (kind, content, json.dumps(locator, sort_keys=True, default=str))
        if signature in seen:
            continue
        seen.add(signature)
        selected.append({
            "node_id": node_id,
            "kind": kind,
            "content": content,
            "locator": locator,
            "source_hash": node.get("source_hash"),
        })
    return selected


def _column_letter(position: int) -> str:
    result = ""
    current = position
    while current:
        current, remainder = divmod(current - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _normalize_paragraph(value: str) -> str:
    """Normalize horizontal noise without destroying source line boundaries.

    CRE schedules and agreements often encode field boundaries as successive
    labelled lines. Flattening them into one space lets a text value consume
    the next label and can create a silently false admitted fact.
    """
    return "\n".join(
        re.sub(r"[ \t\f\v]+", " ", line).strip()
        for line in value.splitlines()
        if line.strip()
    ).strip()


def _requires_high_fidelity_retry(extraction: dict[str, Any]) -> bool:
    text = str(extraction.get("text") or "")
    pages = list(extraction.get("pages") or [])
    return bool(
        text.startswith("[Error reading file:")
        or not text.strip()
        or any(page.get("state") in {
            "ocr_required", "ocr_low_confidence", "native_low_confidence",
            "unreadable",
        } or page.get("truncated") for page in pages)
        or (pages and (extraction.get("quality") or {}).get("complete") is False)
    )


def _select_extraction(
    primary: dict[str, Any], retry: dict[str, Any],
) -> dict[str, Any]:
    """Choose the stronger bounded OCR result and preserve retry telemetry."""
    primary_score = _extraction_score(primary)
    retry_score = _extraction_score(retry)
    selected = dict(retry if retry_score > primary_score else primary)
    primary_pages = _pages_by_number(primary)
    retry_pages = _pages_by_number(retry)
    if primary_pages and retry_pages:
        selected_pages = []
        for page_number in sorted(set(primary_pages) | set(retry_pages)):
            candidates = [
                page for page in (
                    primary_pages.get(page_number), retry_pages.get(page_number),
                ) if page is not None
            ]
            selected_pages.append(max(candidates, key=_page_extraction_score))
        selected["pages"] = selected_pages
        page_text = [_page_text(page) for page in selected_pages]
        if any(text.strip() for text in page_text):
            selected["text"] = "\n\n".join(page_text)
    quality = dict(selected.get("quality") or {})
    selected_pages = list(selected.get("pages") or ())
    confidences = [
        float(page.get("confidence") or 0) for page in selected_pages
    ]
    quality.update({
        "high_fidelity_retry_attempted": True,
        "high_fidelity_retry_selected": any(
            retry_pages.get(int(page.get("page_number") or 0)) is page
            for page in selected_pages
        ) if retry_pages else retry_score > primary_score,
        "primary_quality_score": primary_score,
        "retry_quality_score": retry_score,
        "confidence": min(confidences) if confidences else quality.get("confidence"),
        "complete": bool(selected_pages) and all(
            page.get("state") in {"native_text", "ocr_complete"}
            and not page.get("truncated")
            for page in selected_pages
        ),
    })
    if primary_pages and retry_pages:
        quality["method"] = "mixed_page_recovery"
    selected["quality"] = quality
    return selected


def _extraction_score(extraction: dict[str, Any]) -> tuple[int, int, int, float]:
    pages = list(extraction.get("pages") or [])
    readable_pages = sum(
        page.get("state") in {"native_text", "ocr_complete"}
        and not page.get("truncated") for page in pages
    )
    unresolved_pages = sum(
        page.get("state") in {
            "ocr_required", "ocr_low_confidence", "native_low_confidence",
            "unreadable",
        } or bool(page.get("truncated"))
        for page in pages
    )
    text = str(extraction.get("text") or "")
    confidence = float((extraction.get("quality") or {}).get("confidence") or 0)
    return (readable_pages, -unresolved_pages, len(text.strip()), confidence)


def _pages_by_number(extraction: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {
        int(page.get("page_number") or position): page
        for position, page in enumerate(extraction.get("pages") or (), start=1)
    }


def _page_extraction_score(page: dict[str, Any]) -> tuple[int, float, int, int]:
    state_rank = {
        "native_text": 5,
        "ocr_complete": 4,
        "native_low_confidence": 3,
        "ocr_low_confidence": 2,
        "ocr_required": 1,
        "unreadable": 0,
    }
    return (
        state_rank.get(str(page.get("state") or ""), 0)
        - int(bool(page.get("truncated"))) * 5,
        float(page.get("confidence") or 0),
        len(_page_text(page).strip()),
        len(page.get("layout_regions") or ()),
    )


def _page_text(page: dict[str, Any]) -> str:
    return str(page.get("text") or "") or "\n".join(
        str(region.get("text") or "")
        for region in page.get("layout_regions") or ()
    )


__all__ = [
    "CanonicalDocument",
    "INTERPRETABLE_DOCUMENT_TYPES",
    "REPRESENTATION_VERSION",
    "build_canonical_document",
    "citable_nodes",
    "canonical_from_row",
    "create_or_replace_structure",
]
