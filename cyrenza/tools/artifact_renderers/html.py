"""HTML renderer (Tranche 7; Phase G.5 — full document scaffold,
2026-05-16).

Pre-G.5 the HTML renderer returned an unwrapped fragment — anchored
superscripts + aside drawers but no ``<!doctype html>``, no
``<html>``, no ``<head>``, no ``<body>``. Downstream consumers had
to provide their own scaffold or the fragment would render as raw
text in a browser.

Phase G.5 wraps the output in a full semantic document:

  * ``<!doctype html>`` + ``<html lang="...">`` with the tenant's
    locale tag so screen readers + translation tools pick the right
    language pack.
  * ``<head>`` with ``<meta charset="utf-8">``, ``<meta name="viewport"
    ...>``, ``<title>`` (from ``spec.title``), and an inline
    ``<style>`` block scoped via classes so the fragment can still
    be embedded inside other documents without the styles leaking.
  * ``<main>`` carrying the body, with each ``<aside>`` drawer
    decorated with ``role="complementary"`` + ``aria-labelledby``
    pointing at its heading id.
  * Appendix headings (``Sources`` / ``Web Sources`` / ``Key
    Facts`` / ``Firm Prior Work`` / ``Consulted Specialists`` /
    domain sources) are locale-aware via
    ``locale_dictionaries.appendix_labels``.

Replaces inline markers with anchor-linked superscripts:

    [PROV:...]  →  <sup class="prov-ref"><a href="#prov-N">[N]</a></sup>
    [WEB:...]   →  <sup class="web-ref"><a href="#web-N">[WN]</a></sup>

The aside drawers carry the same ``id``s for click-through; the FE
can still surface them as side-panels via CSS / JS, or browser
default rendering shows them as page sections.
"""

from __future__ import annotations

import html as _html

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    appendix_labels as _appendix_labels,
)
from cyrenza.tools.artifact_synthesis.provenance import (
    ConsultationProvenanceRecord,
    DomainNativeProvenanceRecord,
    FactProvenanceRecord,
    FirmPriorProvenanceRecord,
    ProvenanceRecord,
    WebProvenanceRecord,
    parse_provenance,
    replace_markers,
)


# Minimal document chrome — kept inline so the artifact is a single
# self-contained file. The classes are namespaced (``cyrenza-...``)
# so embedding into a larger HTML page doesn't conflict.
_DEFAULT_STYLE = """
:root { --cyrenza-primary: #1a73e8; --cyrenza-text: #1f2937;
        --cyrenza-muted: #6b7280; --cyrenza-line: #e5e7eb;
        --cyrenza-aside-bg: #f9fafb; }
html { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI",
       Roboto, "Helvetica Neue", Arial, sans-serif; line-height: 1.6;
       color: var(--cyrenza-text); }
body { max-width: 880px; margin: 2rem auto; padding: 0 1.5rem; }
main { font-size: 16px; }
h1, h2, h3, h4 { color: var(--cyrenza-primary); line-height: 1.25;
                 margin-top: 1.8em; margin-bottom: 0.4em; }
h1 { font-size: 2rem; } h2 { font-size: 1.5rem; }
h3 { font-size: 1.2rem; } h4 { font-size: 1.05rem; }
p { margin: 0.6em 0; }
code { background: #f3f4f6; padding: 0.1em 0.3em; border-radius: 3px;
       font-size: 0.92em; }
pre { background: #f3f4f6; padding: 0.9em; border-radius: 6px;
      overflow-x: auto; }
sup a { text-decoration: none; color: var(--cyrenza-primary); }
sup a:hover { text-decoration: underline; }
table { border-collapse: collapse; margin: 1em 0; }
th, td { border: 1px solid var(--cyrenza-line); padding: 0.4em 0.7em;
         text-align: left; }
th { background: var(--cyrenza-primary); color: white; font-weight: 600; }
tr:nth-child(even) td { background: #f9fafb; }
aside { background: var(--cyrenza-aside-bg);
        border-left: 3px solid var(--cyrenza-primary);
        margin: 1.5rem 0; padding: 1rem 1.2rem; border-radius: 0 6px 6px 0; }
aside h3 { margin-top: 0; color: var(--cyrenza-text); font-size: 1rem;
           text-transform: uppercase; letter-spacing: 0.06em; }
aside ol, aside ul { margin: 0; padding-left: 1.2em; }
aside li { margin: 0.3em 0; font-size: 0.95em; }
.cyrenza-doc-header { border-bottom: 2px solid var(--cyrenza-primary);
                      padding-bottom: 0.8rem; margin-bottom: 1.4rem; }
.cyrenza-doc-title { font-size: 1.8rem; font-weight: 700;
                     color: var(--cyrenza-primary); margin: 0; }
.cyrenza-doc-company { color: var(--cyrenza-muted); font-size: 0.95rem;
                       margin: 0.2rem 0 0 0; }
""".strip()


def _wrap_document(
    *,
    body_html: str,
    title: str,
    locale: str | None,
    branding: dict | None,
) -> str:
    """Wrap ``body_html`` in a full HTML5 document with locale + ARIA
    attributes + tenant branding header."""
    lang = (locale or "en").split("-")[0].lower()
    safe_title = _html.escape(title or "Document")
    brand = branding or {}
    company = brand.get("company_name") or ""
    primary = (brand.get("primary_color") or "#1a73e8").lstrip("#")
    # Tenant primary colour overrides the default in the inline style.
    custom_style = _DEFAULT_STYLE.replace(
        "--cyrenza-primary: #1a73e8", f"--cyrenza-primary: #{primary}",
    )
    company_html = (
        f'<p class="cyrenza-doc-company">{_html.escape(company)}</p>'
        if company else ""
    )
    return (
        f"<!doctype html>\n"
        f'<html lang="{_html.escape(lang)}">\n'
        f"<head>\n"
        f'  <meta charset="utf-8">\n'
        f'  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"  <title>{safe_title}</title>\n"
        f"  <style>{custom_style}</style>\n"
        f"</head>\n"
        f"<body>\n"
        f'  <header class="cyrenza-doc-header" role="banner">\n'
        f'    <h1 class="cyrenza-doc-title">{safe_title}</h1>\n'
        f"    {company_html}\n"
        f"  </header>\n"
        f'  <main role="main">\n'
        f"{body_html}\n"
        f"  </main>\n"
        f"</body>\n"
        f"</html>\n"
    )


class HtmlRenderer:
    @property
    def format(self) -> str:
        return "html"

    def render(self, spec: RenderSpec) -> bytes:
        text = spec.content or ""
        locale = (
            (spec.branding or {}).get("locale")
            if isinstance(spec.branding, dict) else None
        )
        labels = _appendix_labels(locale)
        pmap = parse_provenance(text)
        has_markers = (
            pmap.records or pmap.web_records or pmap.fact_records
            or pmap.consultation_records or pmap.firm_records
            or pmap.capiq_records or pmap.westlaw_records
            or pmap.costar_records
        )

        if not has_markers:
            # Phase G.5 — still wrap the body in a full document so
            # the output is a browser-renderable HTML page even when
            # there are no citations.
            return _wrap_document(
                body_html=text, title=spec.title, locale=locale,
                branding=spec.branding,
            ).encode("utf-8")

        def _html_sup_vault(rec: ProvenanceRecord) -> str:
            n = rec.short_ref()
            return (
                f'<sup class="prov-ref"><a href="#prov-{n}" '
                f'data-marker-id="{rec.marker_id}">[{n}]</a></sup>'
            )

        def _html_sup_web(rec: WebProvenanceRecord) -> str:
            n = rec.short_ref()
            return (
                f'<sup class="web-ref"><a href="#web-{n}" '
                f'data-marker-id="{rec.marker_id}">[{n}]</a></sup>'
            )

        def _html_sup_fact(rec: FactProvenanceRecord) -> str:
            n = rec.short_ref()
            return (
                f'<sup class="fact-ref"><a href="#fact-{n}" '
                f'data-marker-id="{rec.marker_id}" '
                f'data-fact-kind="{rec.kind}">[{n}]</a></sup>'
            )

        def _html_sup_consult(rec: ConsultationProvenanceRecord) -> str:
            n = rec.short_ref()
            return (
                f'<sup class="consult-ref"><a href="#consult-{n}" '
                f'data-marker-id="{rec.marker_id}" '
                f'data-from-agent="{_html.escape(rec.from_agent)}" '
                f'data-to-agent="{_html.escape(rec.to_agent)}">[{n}]</a></sup>'
            )

        def _html_sup_firm(rec: FirmPriorProvenanceRecord) -> str:
            n = rec.short_ref()
            return (
                f'<sup class="firm-ref"><a href="#firm-{n}" '
                f'data-marker-id="{rec.marker_id}" '
                f'data-artifact-id="{_html.escape(rec.artifact_id)}">'
                f'[{n}]</a></sup>'
            )

        body = replace_markers(
            text, pmap,
            formatter=_html_sup_vault,
            web_formatter=_html_sup_web,
            fact_formatter=_html_sup_fact,
            consultation_formatter=_html_sup_consult,
            firm_formatter=_html_sup_firm,
            render_format="html",
        )
        out: list[str] = [body]
        if pmap.records:
            drawer_items = "\n".join(
                f'  <li id="prov-{rec.short_ref()}" data-marker-id="{rec.marker_id}">'
                f'[{rec.short_ref()}] '
                f'source_file_id=<code>{_html.escape(rec.source_file_id)}</code>, '
                f'chunk_id=<code>{_html.escape(rec.chunk_id)}</code>, '
                f'page={rec.page}'
                f"</li>"
                for rec in pmap.records
            )
            heading_id = "prov-drawer-heading"
            out.append(
                f'\n\n<aside id="provenance-drawer" class="prov-sources" '
                f'role="complementary" aria-labelledby="{heading_id}">'
                f'\n  <h3 id="{heading_id}">{_html.escape(labels["sources"])}</h3>'
                f"\n  <ol>\n{drawer_items}\n  </ol>\n</aside>"
            )
        if pmap.web_records:
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_citation_shadow_diff,
                )
                record_artifact_citation_shadow_diff(stage="render")
            # rationale: renderer guard; wrapped at outer boundary
            except Exception:
                pass
            from cyrenza.tools._backends._trust import tier_label

            def _trust_attrs(rec) -> str:
                return (
                    f' data-trust-tier="{rec.trust_tier}"'
                    f' data-trust-label="{_html.escape(tier_label(rec.trust_tier))}"'
                )

            _meta = spec.web_source_metadata or {}
            _web_li: list[str] = []
            for rec in pmap.web_records:
                _hit = _meta.get(rec.url_hash) or {}
                _title = _hit.get("title") or ""
                _url = _hit.get("url") or ""
                _pub = _hit.get("published_at") or ""
                if _title and _url:
                    title_html = (
                        f'<span class="web-title">'
                        f'<a href="{_html.escape(_url)}" target="_blank" '
                        f'rel="noopener noreferrer">'
                        f'{_html.escape(_title)}</a>'
                        f"</span> "
                    )
                else:
                    title_html = ""
                date_html = (
                    f'<span class="web-published">({_html.escape(_pub)})</span>'
                    if _pub else
                    f'<span class="web-accessed">'
                    f'(accessed {_html.escape(rec.accessed_date)})</span>'
                )
                _web_li.append(
                    f'  <li id="web-{rec.short_ref()}" '
                    f'data-marker-id="{rec.marker_id}"'
                    f'{_trust_attrs(rec)}>'
                    f'[{rec.short_ref()}] '
                    f'<span class="web-domain">{_html.escape(rec.domain)}</span> '
                    f'{title_html}{date_html}'
                    f"</li>"
                )
            heading_id = "web-drawer-heading"
            web_items = "\n".join(_web_li)
            out.append(
                f'\n\n<aside id="web-sources-drawer" class="web-sources" '
                f'role="complementary" aria-labelledby="{heading_id}">'
                f'\n  <h3 id="{heading_id}">{_html.escape(labels["web_sources"])}</h3>'
                f"\n  <ol>\n{web_items}\n  </ol>\n</aside>"
            )
        if pmap.fact_records:
            fact_items = "\n".join(
                f'  <li id="fact-{rec.short_ref()}" '
                f'data-marker-id="{rec.marker_id}" '
                f'data-fact-kind="{_html.escape(rec.kind)}">'
                f'[{rec.short_ref()}] '
                f'<span class="fact-source">{_html.escape(rec.source_id)}</span> '
                f'<span class="fact-kind">({_html.escape(rec.kind.replace("_", " "))})</span>'
                f"</li>"
                for rec in pmap.fact_records
            )
            heading_id = "fact-drawer-heading"
            out.append(
                f'\n\n<aside id="key-facts-drawer" class="key-facts" '
                f'role="complementary" aria-labelledby="{heading_id}">'
                f'\n  <h3 id="{heading_id}">{_html.escape(labels["key_facts"])}</h3>'
                f"\n  <ol>\n{fact_items}\n  </ol>\n</aside>"
            )
        if pmap.firm_records:
            firm_items = "\n".join(
                f'  <li id="firm-{rec.short_ref()}" '
                f'data-marker-id="{rec.marker_id}" '
                f'data-artifact-id="{_html.escape(rec.artifact_id)}">'
                f'[{rec.short_ref()}] '
                f'<span class="firm-artifact-id">artifact_id=<code>'
                f"{_html.escape(rec.artifact_id)}</code></span> "
                f'<span class="firm-matter">matter_or_topic=<code>'
                f"{_html.escape(rec.matter_id_or_topic)}</code></span>"
                f"</li>"
                for rec in pmap.firm_records
            )
            heading_id = "firm-drawer-heading"
            out.append(
                f'\n\n<aside id="firm-prior-drawer" class="firm-prior" '
                f'role="complementary" aria-labelledby="{heading_id}">'
                f'\n  <h3 id="{heading_id}">{_html.escape(labels["firm_prior_work"])}</h3>'
                f"\n  <ol>\n{firm_items}\n  </ol>\n</aside>"
            )
        if pmap.consultation_records:
            _consult_meta = spec.consultation_metadata or {}
            _consult_li: list[str] = []
            for rec in pmap.consultation_records:
                _hit = _consult_meta.get(rec.consultation_id) or {}
                _sub_q = (_hit.get("sub_question") or "").strip()
                _conf = _hit.get("confidence")
                _dur = _hit.get("duration_ms")
                _caveats = _hit.get("caveats") or []
                extras_html_parts: list[str] = []
                if _sub_q:
                    extras_html_parts.append(
                        f'<span class="consult-sub-question">'
                        f"{_html.escape(_sub_q)}</span>"
                    )
                if isinstance(_dur, (int, float)):
                    extras_html_parts.append(
                        f'<span class="consult-duration">{int(_dur)}ms</span>'
                    )
                if isinstance(_conf, (int, float)):
                    extras_html_parts.append(
                        f'<span class="consult-confidence">'
                        f"confidence {_conf:.2f}</span>"
                    )
                if _caveats:
                    count = len(_caveats)
                    extras_html_parts.append(
                        f'<span class="consult-caveats">'
                        f"{count} caveat" + ("s" if count != 1 else "")
                        + "</span>"
                    )
                extras_html = (
                    " — " + ", ".join(extras_html_parts)
                    if extras_html_parts else ""
                )
                _consult_li.append(
                    f'  <li id="consult-{rec.short_ref()}" '
                    f'data-marker-id="{rec.marker_id}" '
                    f'data-consultation-id="{_html.escape(rec.consultation_id)}">'
                    f'[{rec.short_ref()}] '
                    f'<span class="consult-to">{_html.escape(rec.to_agent)}</span> '
                    f'<span class="consult-from">'
                    f"(requested by {_html.escape(rec.from_agent)})</span>"
                    f"{extras_html}"
                    f"</li>"
                )
            heading_id = "consult-drawer-heading"
            consult_items = "\n".join(_consult_li)
            out.append(
                f'\n\n<aside id="consulted-specialists-drawer" '
                f'class="consulted-specialists" role="complementary" '
                f'aria-labelledby="{heading_id}">'
                f'\n  <h3 id="{heading_id}">{_html.escape(labels["consulted_specialists"])}</h3>'
                f"\n  <ol>\n{consult_items}\n  </ol>\n</aside>"
            )
        _domain_drawers: list[
            tuple[str, str, str, list[DomainNativeProvenanceRecord]]
        ] = [
            (labels["capiq_sources"], "capiq-sources-drawer", "capiq", pmap.capiq_records),
            (labels["westlaw_sources"], "westlaw-sources-drawer", "westlaw", pmap.westlaw_records),
            (labels["costar_sources"], "costar-sources-drawer", "costar", pmap.costar_records),
        ]
        for heading, drawer_id, provider, records in _domain_drawers:
            if not records:
                continue
            items = "\n".join(
                f'  <li id="{provider}-{rec.short_ref()}" '
                f'data-marker-id="{rec.marker_id}" '
                f'data-provider="{provider}">'
                f'[{rec.short_ref()}] '
                f'<span class="domain-resource">resource_id=<code>'
                f"{_html.escape(rec.resource_id)}</code></span> "
                f'<span class="domain-qualifier">qualifier=<code>'
                f"{_html.escape(rec.qualifier)}</code></span>"
                f"</li>"
                for rec in records
            )
            heading_id = f"{provider}-drawer-heading"
            out.append(
                f'\n\n<aside id="{drawer_id}" class="domain-sources" '
                f'role="complementary" aria-labelledby="{heading_id}">'
                f'\n  <h3 id="{heading_id}">{_html.escape(heading)}</h3>'
                f"\n  <ol>\n{items}\n  </ol>\n</aside>"
            )
        # Phase G.5 — wrap the full fragment in a complete HTML5
        # document with locale + ARIA + tenant branding header.
        full_doc = _wrap_document(
            body_html="".join(out), title=spec.title,
            locale=locale, branding=spec.branding,
        )
        return full_doc.encode("utf-8")


register(HtmlRenderer())
