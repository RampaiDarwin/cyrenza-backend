"""Native structural recovery for non-page Office and email documents.

The parser worker calls these functions inside its isolated process.  Output is
JSON-safe and bounded, with every node carrying a native locator.  Features we
cannot safely interpret (tracked revisions, comments, external relationships,
embedded objects) are surfaced as warnings instead of being flattened away.
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from typing import Any

_MAX_NODES = 20_000
_MAX_TEXT = 20_000
_MAX_ATTACHMENTS = 500


def inspect_native_structure(raw_bytes: bytes, document_type: str) -> dict[str, Any]:
    kind = str(document_type or "").lower()
    if kind == "docx":
        return _inspect_docx(raw_bytes)
    if kind == "pptx":
        return _inspect_pptx(raw_bytes)
    if kind == "eml":
        return _inspect_eml(raw_bytes)
    return {"status": "not_applicable", "nodes": [], "warnings": [], "metrics": {}}


def _inspect_docx(raw_bytes: bytes) -> dict[str, Any]:
    from docx import Document

    document = Document(io.BytesIO(raw_bytes))
    nodes: list[dict[str, Any]] = []
    warnings: list[str] = []
    for index, paragraph in enumerate(document.paragraphs, start=1):
        text = paragraph.text.strip()
        if text:
            nodes.append(_native_node(
                f"docx:paragraph:{index}",
                "paragraph",
                text,
                {"paragraph": index},
                attributes={
                    "style": getattr(paragraph.style, "name", None),
                },
            ))
    for table_index, table in enumerate(document.tables, start=1):
        table_id = f"docx:table:{table_index}"
        nodes.append(_native_node(
            table_id, "table", f"Table {table_index}", {"table": table_index},
        ))
        for row_index, row in enumerate(table.rows, start=1):
            values = [cell.text.strip() for cell in row.cells]
            row_id = f"{table_id}:row:{row_index}"
            nodes.append(_native_node(
                row_id,
                "table_row",
                " | ".join(values),
                {"table": table_index, "row": row_index},
                parent_id=table_id,
            ))
            for column_index, value in enumerate(values, start=1):
                if value:
                    nodes.append(_native_node(
                        f"{row_id}:cell:{column_index}",
                        "table_cell",
                        value,
                        {
                            "table": table_index,
                            "row": row_index,
                            "column": column_index,
                        },
                        parent_id=row_id,
                    ))
    for section_index, section in enumerate(document.sections, start=1):
        section_id = f"docx:section:{section_index}"
        nodes.append(_native_node(
            section_id,
            "section",
            f"Section {section_index}",
            {"section": section_index},
            attributes={
                "page_width": _emu(section.page_width),
                "page_height": _emu(section.page_height),
                "top_margin": _emu(section.top_margin),
                "bottom_margin": _emu(section.bottom_margin),
                "left_margin": _emu(section.left_margin),
                "right_margin": _emu(section.right_margin),
            },
        ))
        for area_name, area in (
            ("header", section.header),
            ("footer", section.footer),
            ("first_page_header", section.first_page_header),
            ("first_page_footer", section.first_page_footer),
            ("even_page_header", section.even_page_header),
            ("even_page_footer", section.even_page_footer),
        ):
            text = "\n".join(
                paragraph.text.strip() for paragraph in area.paragraphs
                if paragraph.text.strip()
            )
            if text:
                nodes.append(_native_node(
                    f"{section_id}:{area_name}",
                    area_name,
                    text,
                    {"section": section_index, "area": area_name},
                    parent_id=section_id,
                ))

    package = _office_package_features(raw_bytes, root="word/")
    warnings.extend(package["warnings"])
    nodes.extend(_docx_auxiliary_nodes(raw_bytes))
    return _bounded_result(
        nodes,
        warnings,
        metrics={
            "paragraph_count": len(document.paragraphs),
            "table_count": len(document.tables),
            "section_count": len(document.sections),
            **package["metrics"],
        },
    )


def _docx_auxiliary_nodes(raw_bytes: bytes) -> list[dict[str, Any]]:
    """Recover comment/footnote/endnote text from OOXML without applying it."""
    from defusedxml.ElementTree import ParseError, fromstring

    result: list[dict[str, Any]] = []
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
            for area, member, element_name in (
                ("comment", "word/comments.xml", "comment"),
                ("footnote", "word/footnotes.xml", "footnote"),
                ("endnote", "word/endnotes.xml", "endnote"),
            ):
                if member not in archive.namelist():
                    continue
                root = fromstring(archive.read(member))
                for position, element in enumerate(
                    root.findall(f"w:{element_name}", namespace), start=1,
                ):
                    text = "".join(
                        node.text or "" for node in element.findall(".//w:t", namespace)
                    ).strip()
                    if text:
                        result.append(_native_node(
                            f"docx:{area}:{position}",
                            area,
                            text,
                            {area: position},
                            attributes={"review_required": True},
                        ))
    except (OSError, zipfile.BadZipFile, ParseError):
        return []
    return result


def _inspect_pptx(raw_bytes: bytes) -> dict[str, Any]:
    from pptx import Presentation

    presentation = Presentation(io.BytesIO(raw_bytes))
    nodes: list[dict[str, Any]] = []
    warnings: list[str] = []
    for slide_index, slide in enumerate(presentation.slides, start=1):
        slide_id = f"pptx:slide:{slide_index}"
        title = ""
        if slide.shapes.title is not None:
            title = str(slide.shapes.title.text or "").strip()
        nodes.append(_native_node(
            slide_id,
            "slide",
            title or f"Slide {slide_index}",
            {"slide": slide_index},
        ))
        for shape_index, shape in enumerate(slide.shapes, start=1):
            shape_locator = {"slide": slide_index, "shape": shape_index}
            if getattr(shape, "has_text_frame", False):
                text = str(shape.text or "").strip()
                if text:
                    nodes.append(_native_node(
                        f"{slide_id}:shape:{shape_index}",
                        "text_block",
                        text,
                        shape_locator,
                        parent_id=slide_id,
                        attributes={
                            "name": str(getattr(shape, "name", "") or ""),
                            "left": _emu(getattr(shape, "left", None)),
                            "top": _emu(getattr(shape, "top", None)),
                            "width": _emu(getattr(shape, "width", None)),
                            "height": _emu(getattr(shape, "height", None)),
                        },
                    ))
            if getattr(shape, "has_table", False):
                table = shape.table
                table_id = f"{slide_id}:table:{shape_index}"
                nodes.append(_native_node(
                    table_id,
                    "table",
                    f"Slide {slide_index} table",
                    shape_locator,
                    parent_id=slide_id,
                ))
                for row_index, row in enumerate(table.rows, start=1):
                    values = [cell.text.strip() for cell in row.cells]
                    row_id = f"{table_id}:row:{row_index}"
                    nodes.append(_native_node(
                        row_id,
                        "table_row",
                        " | ".join(values),
                        {**shape_locator, "row": row_index},
                        parent_id=table_id,
                    ))
                    for column_index, value in enumerate(values, start=1):
                        if value:
                            nodes.append(_native_node(
                                f"{row_id}:cell:{column_index}",
                                "table_cell",
                                value,
                                {
                                    **shape_locator,
                                    "row": row_index,
                                    "column": column_index,
                                },
                                parent_id=row_id,
                            ))
            if getattr(shape, "has_chart", False):
                nodes.append(_native_node(
                    f"{slide_id}:chart:{shape_index}",
                    "chart",
                    str(getattr(shape, "name", "Chart") or "Chart"),
                    shape_locator,
                    parent_id=slide_id,
                    attributes={"review_required": True},
                ))
        try:
            notes = "\n".join(
                shape.text.strip()
                for shape in slide.notes_slide.shapes
                if getattr(shape, "has_text_frame", False) and shape.text.strip()
            )
        except (AttributeError, ValueError):
            notes = ""
        if notes:
            nodes.append(_native_node(
                f"{slide_id}:notes",
                "speaker_notes",
                notes,
                {"slide": slide_index, "area": "notes"},
                parent_id=slide_id,
                attributes={"review_required": True},
            ))
    package = _office_package_features(raw_bytes, root="ppt/")
    warnings.extend(package["warnings"])
    return _bounded_result(
        nodes,
        warnings,
        metrics={
            "slide_count": len(presentation.slides),
            "slide_width": _emu(presentation.slide_width),
            "slide_height": _emu(presentation.slide_height),
            **package["metrics"],
        },
    )


def _inspect_eml(raw_bytes: bytes) -> dict[str, Any]:
    message = BytesParser(policy=policy.default).parsebytes(raw_bytes)
    nodes: list[dict[str, Any]] = []
    warnings: list[str] = []
    for header in ("subject", "from", "to", "cc", "bcc", "date", "message-id"):
        value = str(message.get(header) or "").strip()
        if value:
            nodes.append(_native_node(
                f"eml:header:{header}",
                "email_header",
                f"{header.title()}: {value}",
                {"header": header},
                attributes={"header": header},
            ))
    body_index = 0
    attachments: list[dict[str, Any]] = []
    attachment_count = 0
    parts = list(message.walk()) if message.is_multipart() else [message]
    for part_index, part in enumerate(parts, start=1):
        disposition = str(part.get_content_disposition() or "")
        filename = str(part.get_filename() or "").strip()
        content_type = str(part.get_content_type() or "application/octet-stream")
        if disposition == "attachment" or filename:
            attachment_count += 1
            decoded_payload = part.get_payload(decode=True)
            payload = decoded_payload if isinstance(decoded_payload, bytes) else b""
            if len(attachments) < _MAX_ATTACHMENTS:
                attachments.append({
                    "part": part_index,
                    "filename": filename or f"attachment-{part_index}",
                    "content_type": content_type,
                    "size_bytes": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                })
            continue
        if content_type not in {"text/plain", "text/html"}:
            continue
        try:
            text = str(part.get_content() or "").strip()
        except (LookupError, UnicodeError):
            decoded_payload = part.get_payload(decode=True)
            payload = decoded_payload if isinstance(decoded_payload, bytes) else b""
            text = payload.decode("utf-8", errors="replace").strip()
        if text:
            if content_type == "text/html":
                text = _html_visible_text(text)
            body_index += 1
            nodes.append(_native_node(
                f"eml:body:{body_index}",
                "email_body",
                text,
                {"part": part_index},
                attributes={"content_type": content_type},
            ))
    if attachment_count > len(attachments):
        warnings.append("attachment_inventory_limit_reached")
    for position, attachment in enumerate(attachments, start=1):
        nodes.append(_native_node(
            f"eml:attachment:{position}",
            "email_attachment",
            attachment["filename"],
            {"part": attachment["part"], "attachment": position},
            attributes=attachment,
        ))
    return _bounded_result(
        nodes,
        warnings,
        metrics={
            "mime_part_count": len(parts),
            "body_part_count": body_index,
            "attachment_count": attachment_count,
            "inventoried_attachment_count": len(attachments),
        },
    )


_HTML_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "div", "dl", "dt", "dd",
    "figcaption", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "li", "main", "nav", "ol", "p", "pre", "section", "ul",
})
_HTML_IGNORED_TAGS = frozenset({"script", "style", "noscript", "svg"})


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.current: list[str] = []
        self.ignored_depth = 0
        self.table_row_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        del attrs
        tag = tag.casefold()
        if tag in _HTML_IGNORED_TAGS:
            self.ignored_depth += 1
            return
        if self.ignored_depth:
            return
        if tag == "tr":
            self._flush()
            self.table_row_depth += 1
        elif tag == "br":
            self._flush()
        elif tag in _HTML_BLOCK_TAGS and not self.table_row_depth:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.casefold()
        if tag in _HTML_IGNORED_TAGS:
            self.ignored_depth = max(0, self.ignored_depth - 1)
            return
        if self.ignored_depth:
            return
        if tag == "tr":
            self._flush()
            self.table_row_depth = max(0, self.table_row_depth - 1)
        elif tag in _HTML_BLOCK_TAGS and not self.table_row_depth:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self.ignored_depth:
            return
        value = re.sub(r"\s+", " ", data).strip()
        if value:
            self.current.append(value)

    def _flush(self) -> None:
        value = " ".join(self.current).strip()
        if value:
            self.lines.append(value)
        self.current.clear()

    def close(self) -> None:
        super().close()
        self._flush()


def _html_visible_text(value: str) -> str:
    parser = _VisibleTextParser()
    try:
        parser.feed(value)
        parser.close()
    except (ValueError, AssertionError):
        return value
    # Blank-line separation makes each visible HTML block a stable canonical
    # paragraph instead of merging an entire filing into one evidence node.
    return "\n\n".join(parser.lines)


def _office_package_features(raw_bytes: bytes, *, root: str) -> dict[str, Any]:
    warnings: list[str] = []
    metrics: dict[str, Any] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
            names = [name.lower() for name in archive.namelist()]
    except (OSError, zipfile.BadZipFile):
        return {"warnings": ["invalid_office_package"], "metrics": {}}
    metrics.update({
        "package_member_count": len(names),
        "comment_part_count": sum("comments" in name for name in names),
        "footnote_part_count": sum("footnotes" in name for name in names),
        "endnote_part_count": sum("endnotes" in name for name in names),
        "external_relationship_count": sum(
            name.endswith(".rels") for name in names
        ),
    })
    for warning, predicate in (
        ("tracked_revisions_require_review", lambda name: name == f"{root}document.xml"),
        ("comments_require_review", lambda name: "comments" in name),
        ("external_relationships_require_review", lambda name: "externallinks" in name),
        ("embedded_objects_require_review", lambda name: "embeddings/" in name),
    ):
        if any(predicate(name) for name in names):
            if warning == "tracked_revisions_require_review":
                try:
                    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
                        member = f"{root}document.xml"
                        if member not in archive.namelist():
                            continue
                        xml = archive.read(member).lower()
                        if b"<w:ins" not in xml and b"<w:del" not in xml:
                            continue
                except (OSError, zipfile.BadZipFile, KeyError):
                    continue
            warnings.append(warning)
    return {"warnings": warnings, "metrics": metrics}


def _bounded_result(
    nodes: list[dict[str, Any]],
    warnings: list[str],
    *,
    metrics: dict[str, Any],
) -> dict[str, Any]:
    source_count = len(nodes)
    truncated = source_count > _MAX_NODES
    text_truncated_count = sum(
        bool((node.get("attributes") or {}).get("text_truncated"))
        for node in nodes
    )
    if truncated:
        warnings.append("native_structure_node_limit_reached")
    if text_truncated_count:
        warnings.append("native_structure_text_limit_reached")
    bounded = nodes[:_MAX_NODES]
    return {
        "status": "partial" if warnings or truncated else "complete",
        "nodes": bounded,
        "warnings": sorted(set(warnings)),
        "metrics": {
            **metrics,
            "node_count": len(bounded),
            "source_node_count": source_count,
            "truncated": truncated,
            "text_truncated_count": text_truncated_count,
        },
    }


def _native_node(
    node_id: str,
    kind: str,
    text: Any,
    locator: dict[str, Any],
    *,
    parent_id: str | None = None,
    attributes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    value = str(text or "")
    truncated = len(value) > _MAX_TEXT
    return {
        "id": node_id,
        "kind": kind,
        "text": value[:_MAX_TEXT],
        "locator": locator,
        "parent_id": parent_id,
        "attributes": {
            **dict(attributes or {}),
            **({"text_truncated": True} if truncated else {}),
        },
    }


def _emu(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


__all__ = ["inspect_native_structure"]
