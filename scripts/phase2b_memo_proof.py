"""Phase 2b first-light proof (synthetic deal, free-tier Gemini).
Run from the repo root so config auto-loads .env (provider/key/model).
Routes Cyrenza's real synthesize_artifact engine at the authored
cre_investment_memo blueprint. No secrets in this file — GOOGLE_API_KEY /
CHAT_PROVIDER / CHAT_MODEL_GEMINI are passed via env at runtime.
"""
import asyncio
import re
import sys

sys.path.insert(0, "/Users/tumelorampai/Cyrenza-Backend-v4")

from cyrenza.tools.artifact_synthesis.engine import synthesize_artifact
from cyrenza.tools.artifact_synthesis.spec import ArtifactSpec, Findings

findings = Findings(
    key_metrics=[
        {"name": "Purchase Price", "value": "R185,000,000", "source": "Broker OM"},
        {"name": "In-place NOI", "value": "R15.73m", "source": "T-12 operating statement"},
        {"name": "Going-in Cap Rate", "value": "8.5%", "benchmark": "Cape Town office 8.0-9.0%", "source": "Rode Report Q1-2026"},
        {"name": "Stabilised Cap Rate", "value": "9.2%", "source": "Underwriting model"},
        {"name": "DSCR", "value": "1.35x", "benchmark": "Bank min 1.25x", "source": "Loan sizing"},
        {"name": "LTV", "value": "60%", "source": "Term sheet - Nedbank CIB"},
        {"name": "Unlevered IRR (5yr)", "value": "13.8%", "source": "DCF"},
        {"name": "Levered IRR (5yr)", "value": "18.5%", "source": "DCF"},
        {"name": "Equity Multiple", "value": "1.9x", "source": "DCF"},
        {"name": "WALT", "value": "4.2 years", "source": "Rent roll"},
        {"name": "Occupancy", "value": "91%", "source": "Rent roll"},
    ],
    tables=[{
        "title": "Rent Roll Summary",
        "headers": ["Tenant", "GLA (m2)", "Rent (R/m2)", "Escalation", "Expiry"],
        "rows": [
            ["Anchor Retailer", "3,200", "185", "8%", "2030-06"],
            ["Prof. Services Tenant", "2,100", "165", "8%", "2028-03"],
            ["Co-working Operator", "1,800", "150", "7.5%", "2027-11"],
            ["Various (8 SMEs)", "2,400", "140", "CPI+2%", "2026-2029"],
        ],
    }],
    risks=[
        {"risk": "Tenant concentration - anchor = 28% of income", "probability": "medium", "impact": "high", "mitigation": "5-yr WALT on anchor; pre-let talks underway"},
        {"risk": "Lease expiry cluster 2027-2028 (38% of GLA)", "probability": "medium", "impact": "medium", "mitigation": "Staggered renewals; market rents support re-let"},
        {"risk": "Load-shedding / energy cost escalation", "probability": "high", "impact": "medium", "mitigation": "400kVA solar + battery; recovered via utilities clause"},
        {"risk": "Cap-rate expansion on exit", "probability": "medium", "impact": "high", "mitigation": "Conservative 9.0% exit cap (50bps above going-in)"},
    ],
    recommendations=[
        {"action": "Approve acquisition at R185m, conditional", "rationale": "Levered IRR 18.5% clears the 16% hurdle on conservative exit assumptions", "owner": "Investment Committee", "timing": "Q3 2026"},
        {"action": "Conditions: confirm anchor renewal; Phase I environmental; lock debt <=11.5% all-in", "rationale": "De-risk the three material uncertainties before close", "owner": "Deal team", "timing": "45-day DD"},
    ],
    data_sources=[
        {"name": "Broker Offering Memorandum", "type": "vault_file", "confidence": 0.7, "accessed_at": "2026-06-09"},
        {"name": "T-12 Operating Statement", "type": "vault_file", "confidence": 0.9, "accessed_at": "2026-06-09"},
        {"name": "Rent Roll (as-at May 2026)", "type": "vault_file", "confidence": 0.95, "accessed_at": "2026-06-09"},
        {"name": "Rode Report Q1 2026 - Cape Town office", "type": "web", "confidence": 0.85, "accessed_at": "2026-06-09"},
    ],
    assumptions=[
        {"assumption": "8% p.a. contractual escalations (SA market norm)", "impact_if_wrong": "Each 1% miss cuts year-5 NOI ~R0.6m"},
        {"assumption": "5-year hold, R12m capex on lobby + HVAC", "impact_if_wrong": "Capex overrun compresses levered IRR"},
        {"assumption": "Exit at 9.0% cap", "impact_if_wrong": "+50bps exit cap drops equity multiple to ~1.7x"},
    ],
)

spec = ArtifactSpec(
    title="Atlantic Quarter, Cape Town - Investment Committee Memo",
    format="docx",
    artifact_type="cre_investment_memo",
    audience="board",
    domain="commercial_real_estate",
    findings=findings,
    narrative=("Synthetic mixed-use office/retail acquisition in Cape Town for an IC decision. "
               "Present unlevered AND levered returns; ground the thesis in tenancy, condition, "
               "and market; pair every risk with a mitigant."),
    agent_name="cre-investment-memo",
)


async def main():
    try:
        res = await synthesize_artifact(spec)
    except Exception as e:  # noqa
        print("SYNTHESIS ERROR:", type(e).__name__, str(e)[:400])
        return
    body = "\n\n".join(getattr(s, "body", "") for s in res.sections)
    markers = re.findall(r"\[(?:PROV|WEB|FACT|CONSULT|FIRM|CAPIQ|WESTLAW|COSTAR):[^\]]*\]", body)
    print("=== SYNTHESIS RESULT ===")
    print("model_used    :", getattr(res, "model_used", None))
    tw = res.total_words() if hasattr(res, "total_words") else len(body.split())
    print("total_words   :", tw)
    print("sections      :", len(res.sections))
    print("headings      :", [getattr(s, "heading", "") for s in res.sections])
    print("quality_score :", getattr(res, "quality_score", None))
    print("gate_failed   :", getattr(res, "quality_gate_failed", "n/a"))
    print("quality_notes :", getattr(res, "quality_notes", [])[:6])
    print("citation_markers:", len(markers), "->", markers[:6])
    print("tokens in/out :", getattr(res, "input_tokens", None), getattr(res, "output_tokens", None))
    if res.sections:
        s0 = res.sections[0]
        print("\n=== SAMPLE SECTION:", getattr(s0, "heading", ""), "===")
        print(getattr(s0, "body", "")[:1400])

    # --- Persist + render (2026-06-10): the demo asset -----------------
    # Earlier runs printed a preview and discarded the memo; the 1.0 run
    # was unrecoverable. Now every run saves the full sections JSON and a
    # rendered DOCX (native footnotes via the real renderer path), then
    # self-verifies the bytes: PK magic, footnote refs present, zero [?]
    # orphan sentinels, zero raw [PROV:/[WEB: leaks in document.xml.
    import io
    import json
    import pathlib
    import zipfile

    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
    from cyrenza.tools.artifact_synthesis.renderer_bridge import (
        to_renderer_inputs,
    )

    outdir = pathlib.Path(__file__).resolve().parent.parent / "docs" / "demo"
    outdir.mkdir(parents=True, exist_ok=True)
    inputs = to_renderer_inputs(res)
    (outdir / "cyrenza_demo_ic_memo.json").write_text(json.dumps({
        "model_used": res.model_used,
        "quality_score": getattr(res, "quality_score", None),
        "gate_failed": getattr(res, "quality_gate_failed", None),
        "total_words": tw,
        "headings": [s.heading for s in res.sections],
        "sections": [
            {"heading": s.heading, "body": s.body} for s in res.sections
        ],
    }, indent=1))

    render_spec = RenderSpec(
        title=inputs["title"],
        content=inputs["content"],   # markdown blob; sections=None so the
        sections=None,               # native-footnote path drives layout
        branding=None,
        charts=[],
        table_data=None,
        agent_name="cre-investment-memo",
        professional_format=True,
    )
    blob = RENDERERS["docx"].render(render_spec)
    docx_path = outdir / "cyrenza_demo_ic_memo.docx"
    docx_path.write_bytes(blob)

    z = zipfile.ZipFile(io.BytesIO(blob))
    docxml = z.read("word/document.xml").decode("utf-8", errors="replace")
    try:
        footxml = z.read("word/footnotes.xml").decode("utf-8", errors="replace")
    except KeyError:
        footxml = ""
    print("\n=== DOCX RENDER ===")
    print("path          :", docx_path)
    print("bytes         :", len(blob), "| PK magic:", blob[:2] == b"PK")
    print("footnote refs :", docxml.count("footnoteReference"))
    print("orphan [?]    :", docxml.count("[?]") + footxml.count("[?]"))
    leaks = sum(docxml.count(t) for t in ("[PROV:", "[WEB:", "[FACT:"))
    print("raw marker leaks in body:", leaks)

asyncio.run(main())
