"""
Artifact preview generation — render first page as PNG for frontend display.
Async, non-blocking. Updates ArtifactRow.preview_url after generation.
"""

from __future__ import annotations

import asyncio
import io
import os
import shutil
import subprocess
import sys
import tempfile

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
        from cyrenza.vault.storage import read_file_bytes

        content = await read_file_bytes(storage_path)
        if not content:
            return None

        preview_bytes: bytes | None = None
        is_image = False

        if format == "pdf":
            preview_bytes = await asyncio.to_thread(_preview_pdf, content)
            is_image = preview_bytes is not None
        elif format in ("docx", "xlsx", "pptx"):
            # Partner-grade preview: render the REAL first page as a PNG via
            # LibreOffice (office → pdf → png), the same crisp thumbnail PDFs
            # get — so a Word/Excel/PowerPoint deliverable shows the document,
            # not a bare filename chip. soffice is slow + blocking, so run it
            # off the event loop. Falls back to a text snippet when soffice is
            # unavailable (e.g. a container without LibreOffice) so the card
            # still has something to show.
            png = await asyncio.to_thread(_preview_office_png, content, format)
            if png:
                preview_bytes = png
                is_image = True
            else:
                preview_bytes = _preview_text_fallback(content, format)
        elif format in ("markdown", "html", "txt", "csv", "json"):
            # Text formats: first 500 chars as plain text preview
            text = content.decode("utf-8", errors="replace")[:500]
            preview_bytes = text.encode("utf-8")

        if not preview_bytes:
            return None

        # Store preview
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

        # Update artifact row.
        # RLS (2026-06-07 fix): this runs as a background task with NO request
        # tenant context, so the per-transaction hook bound app.current_tenant_id
        # to NULL and the UPDATE matched ZERO rows — preview_url silently never
        # persisted, breaking thumbnails for EVERY format. Bind the tenant before
        # the transaction begins so the write lands.
        from cyrenza.db import _session_factory, set_current_tenant
        from cyrenza.models import ArtifactRow
        if _session_factory:
            set_current_tenant(tenant_id)
            async with _session_factory() as session:
                artifact = await session.get(ArtifactRow, artifact_id)
                # Defense-in-depth (restored 2026-07-02): RLS already scopes the
                # get to the bound tenant, but a misrouted background task must
                # never mutate another tenant's row. Only write when the row's
                # tenant matches; warn loudly if it ever doesn't.
                if artifact and artifact.tenant_id == tenant_id:
                    artifact.preview_url = preview_url
                    await session.commit()
                elif artifact:
                    logger.warning(
                        "artifact_preview_tenant_mismatch",
                        artifact_id=artifact_id, expected_tenant=tenant_id,
                        actual_tenant=artifact.tenant_id,
                    )

        logger.info("artifact_preview_generated", artifact_id=artifact_id,
                     format=format, preview_size=len(preview_bytes))
        return preview_url

    # rationale: preview generation best-effort; absence of preview is acceptable
    except Exception as e:
        logger.warning("artifact_preview_failed", artifact_id=artifact_id,
                        error=str(e)[:200])
        return None


def _preview_pdf(content: bytes) -> bytes | None:
    """Render page one without loading a native PDF extension in the API."""
    return _rasterize_pdf_page(content, dpi=150)


def _rasterize_pdf_page(content: bytes, *, dpi: int) -> bytes | None:
    """Rasterise page one in a short-lived process at the requested DPI."""
    with tempfile.TemporaryDirectory(prefix="cyrenza-preview-") as td:
        source = os.path.join(td, "artifact.pdf")
        output = os.path.join(td, "preview.png")
        with open(source, "wb") as handle:
            handle.write(content)
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyrenza.tools.artifact_preview_worker",
                    source,
                    output,
                    str(dpi),
                ],
                capture_output=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.debug("pdf_preview_worker_failed", error=str(exc)[:100])
            return None
        if result.returncode != 0 or not os.path.isfile(output):
            logger.debug(
                "pdf_preview_worker_failed",
                returncode=result.returncode,
                error=result.stderr.decode("utf-8", errors="replace")[-200:],
            )
            return None
        with open(output, "rb") as handle:
            return handle.read()


def _preview_office_png(content: bytes, format: str) -> bytes | None:
    """Render the first page of an office doc (docx/xlsx/pptx) as a PNG.

    LibreOffice headless converts the office file to PDF, then PyMuPDF
    rasterises page 1 — the same crisp thumbnail the PDF path produces.
    Best-effort: returns None when soffice is missing (prod containers may
    not ship LibreOffice), conversion fails, or the timeout trips, so the
    caller falls back to a text snippet.
    """
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, f"artifact.{format}")
        with open(src, "wb") as fh:
            fh.write(content)
        # Per-call user profile dir avoids LibreOffice's single-profile lock
        # contention when multiple previews convert concurrently.
        profile = os.path.join(td, "profile")
        try:
            subprocess.run(
                [
                    soffice, "--headless", "--nologo", "--nofirststartwizard",
                    f"-env:UserInstallation=file://{profile}",
                    "--convert-to", "pdf", "--outdir", td, src,
                ],
                capture_output=True, timeout=90, check=False,
            )
        # rationale: preview generation best-effort; soffice failure → text fallback
        except Exception as e:
            logger.debug("soffice_convert_failed", format=format, error=str(e)[:120])
            return None

        pdf_path = os.path.join(td, "artifact.pdf")
        if not os.path.exists(pdf_path):
            logger.debug("soffice_no_pdf_output", format=format)
            return None
        try:
            with open(pdf_path, "rb") as handle:
                return _preview_pdf(handle.read())
        except OSError as exc:
            logger.debug("office_png_rasterise_failed", format=format, error=str(exc)[:120])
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
            if ws is None:
                wb.close()
                return None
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
