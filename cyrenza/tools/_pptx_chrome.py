"""PPTXBuilder chrome — logo, footer, page numbers, asset fetching.

Plan-3 Item #9 split: extracted from
:mod:`cyrenza.tools.pptx_builder` per Core Principle #5. The
``PPTXBuilder`` class kept all of these as instance methods which
mixed three concerns (visual chrome, asset I/O, footer finalisation).
This module pulls them out as module-level functions that take the
builder as their first argument — the builder still owns the shared
state (``prs``, ``branding``, layout consts, colors, ``_logo_bytes``).

No behaviour change. The originals on ``PPTXBuilder`` become 1-line
dispatchers to the helpers here, keeping the class API byte-identical.
"""

from __future__ import annotations

import io
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:  # pragma: no cover
    from cyrenza.tools.pptx_builder import PPTXBuilder

logger = structlog.get_logger(__name__)


# Token replaced at finalize time with "Page N of M". Chosen to be
# unlikely to appear in legitimate content.
_PAGE_TOKEN = "\u2063Page \u2063"  # invisible-separator-wrapped sentinel


# ---------------------------------------------------------------------------
# Asset fetching
# ---------------------------------------------------------------------------


def fetch_asset(builder: PPTXBuilder, url: str) -> bytes | None:
    """Fetch bytes for a logo or master reference. Accepts:
      * http(s)://...
      * vault://{file_id}
      * local filesystem paths (tests)
    Returns None on any failure — callers must tolerate a missing asset.

    The two transport calls go through the ``PPTXBuilder._fetch_http`` /
    ``_fetch_vault`` dispatchers (not the module-level functions
    directly) so tests that monkey-patch the methods continue to work.
    """
    if not url:
        return None
    try:
        if url.startswith("vault://"):
            return builder._fetch_vault(url[len("vault://") :])
        if url.startswith(("http://", "https://")):
            return builder._fetch_http(url)
        # Local path (tests + dev).
        from pathlib import Path

        p = Path(url)
        if p.exists() and p.is_file():
            return p.read_bytes()
        return None
    # rationale: rendering best-effort; partial slide content beats no deliverable
    except Exception as e:
        logger.warning("pptx_asset_fetch_failed", url=url[:120], error=str(e))
        return None


def fetch_http(builder: PPTXBuilder, url: str) -> bytes | None:
    try:
        import httpx

        with httpx.Client(timeout=3.0) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                return resp.content
            logger.warning(
                "pptx_asset_http_status",
                url=url[:120],
                status=resp.status_code,
            )
            return None
    # rationale: rendering best-effort; partial slide content beats no deliverable
    except Exception as e:
        logger.warning("pptx_asset_http_error", url=url[:120], error=str(e))
        return None


def fetch_vault(builder: PPTXBuilder, file_id: str) -> bytes | None:
    """Pull raw bytes for a vault file by id. Best-effort — returns None if
    vault is unavailable or the id is unknown."""
    try:
        from cyrenza.vault.storage import read_file_bytes

        # read_file_bytes accepts a storage_path. We can't easily resolve
        # file_id → storage_path without a DB session here. The intended
        # usage is `vault://<storage_path>` — callers that want file_id
        # resolution should pre-resolve in the tool layer. Accept both.
        return read_file_bytes(file_id)
    # rationale: rendering best-effort; partial slide content beats no deliverable
    except Exception as e:
        logger.warning("pptx_asset_vault_error", ref=file_id[:120], error=str(e))
        return None


def resolve_logo(builder: PPTXBuilder) -> bytes | None:
    """Fetch the branding logo once; cache across instances. Goes
    through ``builder._fetch_asset`` (not the module function) so
    tests that patch the dispatcher still intercept."""
    url = (builder.branding or {}).get("logo_url")
    if not url:
        return None
    cache_key = f"{builder.tenant_id}|{url}"
    if cache_key in builder._logo_cache:
        return builder._logo_cache[cache_key]
    raw = builder._fetch_asset(url)
    builder._logo_cache[cache_key] = raw
    return raw


# ---------------------------------------------------------------------------
# Visual chrome
# ---------------------------------------------------------------------------


def render_logo(builder: PPTXBuilder, slide) -> None:
    """Top-right brand logo. No-op when no logo configured. Best-effort —
    logs and continues on render failure."""
    if not builder._logo_bytes:
        return
    Inches = builder._Inches
    try:
        LOGO_H = Inches(0.5)
        LOGO_PAD = Inches(0.3)
        # Placeholder width; python-pptx respects aspect ratio when only height is given.
        pic = slide.shapes.add_picture(
            io.BytesIO(builder._logo_bytes),
            builder.SW - LOGO_PAD - Inches(1.0),
            LOGO_PAD,
            height=LOGO_H,
        )
        # Now re-align left edge given actual width.
        pic.left = int(builder.SW - LOGO_PAD - pic.width)
    # rationale: rendering best-effort; partial slide content beats no deliverable
    except Exception as e:
        logger.warning("pptx_logo_render_failed", error=str(e))


def render_footer(builder: PPTXBuilder, slide, *, page_token: str) -> None:
    """Write the footer with a `{page_token}` placeholder we replace at
    finalize time once the total slide count is known."""
    Inches, Pt = builder._Inches, builder._Pt
    tb = slide.shapes.add_textbox(
        Inches(0.5),
        builder.SH - Inches(0.4),
        builder.SW - Inches(1.0),
        Inches(0.3),
    )
    p = tb.text_frame.paragraphs[0]
    p.alignment = builder._align("CENTER")
    bits: list[str] = []
    if builder.company_name:
        bits.append(builder.company_name)
    if builder._current_section:
        bits.append(builder._current_section)
    bits.append(page_token)
    footer_text = "  |  ".join(bits)
    r = p.add_run()
    r.text = footer_text
    r.font.name = builder.font_family
    r.font.size = Pt(9)
    r.font.color.rgb = builder.LIGHT


def branded_chrome(
    builder: PPTXBuilder,
    slide,
    *,
    title: str,
    render_footer_too: bool,
) -> None:
    """Apply the common skeleton to a non-cover slide: title bar, logo,
    (page-number placeholder handled in finalize_footers)."""
    Inches, Pt = builder._Inches, builder._Pt

    # Title bar — colored rectangle + title text.
    builder._rect(slide, 0, 0, builder.SW, builder.TITLE_BAR_H, builder.primary_rgb)
    tb = slide.shapes.add_textbox(
        builder.MARGIN,
        Inches(0.15),
        builder.CW - Inches(1.0),  # leave room for logo
        Inches(0.9),
    )
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = title
    r.font.name = builder.font_family
    r.font.size = Pt(24)
    r.font.bold = True
    r.font.color.rgb = builder.WHITE

    # Logo — top-right, small.
    render_logo(builder, slide)

    # Footer placeholder — we fill in page N of M at finalize.
    if render_footer_too:
        render_footer(builder, slide, page_token=_PAGE_TOKEN)


def finalize_footers(builder: PPTXBuilder) -> None:
    """Walk every slide, replace ``_PAGE_TOKEN`` with "Page N of M".
    Dividers + covers don't carry the placeholder so they're naturally skipped."""
    total = len(builder.prs.slides)
    for idx, slide in enumerate(builder.prs.slides, start=1):
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    if _PAGE_TOKEN in (run.text or ""):
                        run.text = run.text.replace(_PAGE_TOKEN, f"Page {idx} of {total}")


__all__ = [
    "_PAGE_TOKEN",
    "branded_chrome",
    "fetch_asset",
    "fetch_http",
    "fetch_vault",
    "finalize_footers",
    "render_footer",
    "render_logo",
    "resolve_logo",
]
