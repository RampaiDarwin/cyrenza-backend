"""
Artifact preview generation — render first page as PNG for frontend display.
Async, non-blocking. Updates ArtifactRow.preview_url after generation.
"""

from __future__ import annotations

import io

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


async def generate_preview(
    artifact_id: str,
    format: str,
    storage_path: str,
    tenant_id: str,
) -> str | None:
    """
    Generate a preview image for an artifact. Returns preview_url or None.
    Called as an async background task after artifact creation.
    """
    try:
        from cyrenza.vault.storage import read_file_bytes, store_artifact

        content = await read_file_bytes(storage_path)
        if not content:
            return None

        preview_bytes: bytes | None = None

        if format == "pdf":
            preview_bytes = _preview_pdf(content)
        elif format in ("docx", "xlsx"):
            # For Office formats, generate a text-based preview
            preview_bytes = _preview_text_fallback(content, format)
        elif format in ("markdown", "html", "txt", "csv", "json"):
            # Text formats: first 500 chars as plain text preview
            text = content.decode("utf-8", errors="replace")[:500]
            preview_bytes = text.encode("utf-8")

        if not preview_bytes:
            return None

        # Store preview
        is_image = format == "pdf"
        ext = "png" if is_image else "txt"
        preview_path = f"artifacts/{tenant_id}/{artifact_id}/preview.{ext}"

        settings = get_settings()
        if settings.storage_backend == "gcs":
            from cyrenza.vault.storage import _store_gcs
            await _store_gcs(preview_path, preview_bytes, settings)
        elif settings.storage_backend == "s3":
            from cyrenza.vault.storage import _store_s3
            await _store_s3(preview_path, preview_bytes, settings)
        else:
            from cyrenza.vault.storage import _store_local
            await _store_local(preview_path, preview_bytes, settings)

        # Generate URL
        from cyrenza.vault.storage import get_download_url
        preview_url = await get_download_url(preview_path)

        # Update artifact row
        from cyrenza.db import _session_factory
        from cyrenza.models import ArtifactRow
        if _session_factory:
            async with _session_factory() as session:
                artifact = await session.get(ArtifactRow, artifact_id)
                if artifact:
                    artifact.preview_url = preview_url
                    await session.commit()

        logger.info("artifact_preview_generated", artifact_id=artifact_id,
                     format=format, preview_size=len(preview_bytes))
        return preview_url

    # rationale: preview generation best-effort; absence of preview is acceptable
    except Exception as e:
        logger.warning("artifact_preview_failed", artifact_id=artifact_id,
                        error=str(e)[:200])
        return None


def _preview_pdf(content: bytes) -> bytes | None:
    """Render first page of PDF as PNG image."""
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(stream=content, filetype="pdf")
        if doc.page_count == 0:
            return None

        page = doc[0]
        # Render at 150 DPI for preview (balance quality vs size)
        mat = fitz.Matrix(150 / 72, 150 / 72)
        pix = page.get_pixmap(matrix=mat)
        png_bytes = pix.tobytes("png")
        doc.close()
        return png_bytes

    except ImportError:
        logger.debug("pymupdf_not_available_for_preview")
        return None
    # rationale: preview generation best-effort; absence of preview is acceptable
    except Exception as e:
        logger.debug("pdf_preview_failed", error=str(e)[:100])
        return None


def _preview_text_fallback(content: bytes, format: str) -> bytes | None:
    """Generate a text preview for Office formats."""
    try:
        if format == "docx":
            import docx
            doc = docx.Document(io.BytesIO(content))
            text = "\n".join(p.text for p in doc.paragraphs[:20])
            return text[:500].encode("utf-8") if text else None

        elif format == "xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True)
            ws = wb.active
            rows = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i >= 10:
                    break
                rows.append(" | ".join(str(c or "") for c in row))
            wb.close()
            return "\n".join(rows).encode("utf-8") if rows else None

    # rationale: preview generation best-effort; absence of preview is acceptable
    except Exception as e:
        logger.debug("office_preview_failed", format=format, error=str(e)[:100])
    return None
