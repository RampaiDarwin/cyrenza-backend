"""DNA A/B smoke — proves the document-DNA work changes real output.

WHY THIS, NOT THE SEA POINT CMA: the CMA bellwether runs the whole agentic
pipeline (routing + vault RAG + multi-step tool-calls + synthesis + render).
On a local model with embeddings still offline and tool-calling flaky, a CMA
failure tells you nothing about the DNA. This isolates ONE variable: it runs
the SAME spec through the real synthesize_artifact twice —

    A) DNA stripped  (pre-DE-Phase-1 behaviour: the generic skeleton)
    B) DNA on        (current: blueprint + required-inputs injected)

— same artifact_type, same findings, same required sections. The only
difference is the document_dna block in the synthesis prompt. synthesize_artifact
is LLM-only (no DB, no vault, no embeddings, no tools), so this needs ONLY a
running model endpoint.

RUN IT (with Ollama up):
    export OPENAI_BASE_URL=http://localhost:11434/v1
    export LOCAL_MODEL=qwen2.5
    .venv/bin/python scripts/dna_smoke.py            # defaults to credit_memo
    SMOKE_TYPE=form_10k .venv/bin/python scripts/dna_smoke.py

It prints, for each run: the model used, word count, the section headings the
model actually produced, and a few DNA-specific tells (e.g. for credit_memo,
whether covenant math like DSCR / Debt-EBITDA shows up). The DNA-on run should
be visibly more structured and convention-correct than the stripped run.
"""

from __future__ import annotations

import asyncio
import os
import re

from cyrenza.tools.artifact_synthesis import prompts
from cyrenza.tools.artifact_synthesis.spec import ArtifactSpec

SMOKE_TYPE = os.environ.get("SMOKE_TYPE", "credit_memo")

# Realistic findings for a credit_memo (works for most finance types too).
# Override nothing — the point is to hold inputs constant across A/B.
FINDINGS = {
    "key_metrics": [
        {"name": "Revenue (LTM)", "value": "$120.0M", "source": "audited FY24"},
        {"name": "EBITDA (LTM)", "value": "$28.0M", "benchmark": "23.3% margin", "source": "audited FY24"},
        {"name": "Total leverage", "value": "4.2x Debt/EBITDA", "source": "pro forma close"},
        {"name": "DSCR", "value": "1.35x", "benchmark": "covenant 1.20x", "source": "base case"},
        {"name": "FCCR", "value": "1.20x", "benchmark": "covenant 1.10x", "source": "base case"},
    ],
    "recommendations": [
        {"action": "Approve $75M unitranche", "rationale": "Coverage clears covenants with cushion in base + downside",
         "owner": "Credit Committee", "timing": "this cycle"},
    ],
    "risks": [
        {"risk": "Customer concentration — top 3 = 41% of revenue", "probability": "med",
         "impact": "Revenue shock if one churns", "mitigation": "Quarterly concentration covenant"},
        {"risk": "2027 refinance wall", "probability": "med", "impact": "Liquidity", "mitigation": "Cash sweep"},
    ],
    "assumptions": [
        {"assumption": "Revenue flat in downside", "impact_if_wrong": "DSCR compresses toward covenant"},
    ],
}


def _make_spec() -> ArtifactSpec:
    return ArtifactSpec.from_tool_args(
        {
            "title": "Project Atlas — Senior Credit Facility",
            "artifact_type": SMOKE_TYPE,
            "audience": "investment_committee",
            "domain": "finance",
            "findings": FINDINGS,
            "narrative": (
                "Recommending approval of a $75M unitranche facility for Project Atlas. "
                "Base and downside both clear the maintenance covenants."
            ),
        },
        agent_name="smoke",
    )


def _headings(md: str) -> list[str]:
    return [m.strip() for m in re.findall(r"^#{1,3}\s+(.+)$", md, flags=re.MULTILINE)]


def _tells(md: str) -> dict[str, bool]:
    low = md.lower()
    return {
        "covenant math (DSCR/FCCR/Debt-EBITDA)": any(
            t in low for t in ("dscr", "fccr", "debt/ebitda", "debt / ebitda", "leverage")
        ),
        "explicit recommendation": any(t in low for t in ("recommend", "approve", "decline")),
        "downside / stress": any(t in low for t in ("downside", "stress", "base case")),
        "covenant cushion / headroom": any(t in low for t in ("cushion", "headroom")),
    }


async def _run(label: str, *, dna_on: bool) -> str:
    # Use the raw synthesize() call (one LLM round-trip) rather than the full
    # synthesize_artifact wrapper (shadow sampling + quality-gate retries) —
    # faster on a local model and a cleaner isolation of the DNA variable, since
    # the DNA lives in build_synthesis_messages either way.
    import time

    from cyrenza.tools.artifact_synthesis.synthesizer import synthesize

    print(f"\n{'=' * 70}\n{label}\n{'=' * 70}")
    print(
        f"  calling {os.environ.get('LOCAL_MODEL', '?')} "
        "(local model — typically 1-3 min on a 7B)...",
        flush=True,
    )

    spec = _make_spec()
    original = prompts._doc_meta
    if not dna_on:
        # Strip the DNA blueprint + required-inputs injection — exactly the
        # pre-DE-Phase-1 prompt for this type.
        prompts._doc_meta = lambda *a, **k: None  # type: ignore[assignment]
    t0 = time.monotonic()
    try:
        system_prompt, messages = prompts.build_synthesis_messages(spec)
        # Enough headroom for both arms to complete a fair comparison; the
        # parser salvages anyway if a slow model still truncates.
        result = await synthesize(
            spec, system_prompt, messages, max_output_tokens=3000
        )
        md = result.to_markdown()
    except Exception as exc:  # noqa: BLE001 — dev smoke; surface the cause plainly
        print(f"  FAILED after {time.monotonic() - t0:.0f}s: "
              f"{type(exc).__name__}: {exc}")
        print("  (small local models often emit malformed JSON — just rerun, "
              "or pull a bigger one: ollama pull qwen2.5:14b)")
        return ""
    finally:
        prompts._doc_meta = original  # type: ignore[assignment]

    print(f"  done in {time.monotonic() - t0:.0f}s")
    print(f"  model_used : {result.model_used}")
    print(f"  words      : {len(md.split())}")
    print("  section headings produced:")
    for h in _headings(md):
        print(f"    - {h}")
    print("  DNA tells:")
    for tell, present in _tells(md).items():
        print(f"    [{'x' if present else ' '}] {tell}")
    return md


async def main() -> None:
    print(f"DNA A/B smoke — artifact_type = {SMOKE_TYPE!r}")
    print(f"  OPENAI_BASE_URL = {os.environ.get('OPENAI_BASE_URL', '(unset)')}")
    print(f"  LOCAL_MODEL     = {os.environ.get('LOCAL_MODEL', '(unset)')}")
    if not os.environ.get("LOCAL_MODEL"):
        print("\n  WARNING: LOCAL_MODEL is unset — calls will try the cloud "
              "redirect (gpt-5.4) and fail if no key. Set LOCAL_MODEL=qwen2.5.")
    try:
        md_a = await _run("A) DNA STRIPPED (generic skeleton)", dna_on=False)
        md_b = await _run("B) DNA ON (blueprint injected)", dna_on=True)
    except Exception as exc:  # noqa: BLE001 — smoke is a dev tool; surface the cause plainly
        print(f"\nSMOKE FAILED: {type(exc).__name__}: {exc}")
        print("Is Ollama running (curl http://localhost:11434/api/tags) and the "
              "model pulled (ollama list)?")
        raise SystemExit(1) from exc

    # Write both full docs so the difference can be READ. Section HEADINGS are
    # template-driven (identical A/B by design); the DNA acts inside the section
    # BODIES, which keyword tells can't measure — only a read (or a judge model)
    # reveals it.
    out_a = f"/tmp/dna_smoke_{SMOKE_TYPE}_A_stripped.md"
    out_b = f"/tmp/dna_smoke_{SMOKE_TYPE}_B_dna.md"
    if md_a:
        with open(out_a, "w") as fh:
            fh.write(md_a)
    if md_b:
        with open(out_b, "w") as fh:
            fh.write(md_b)
    print("\nFull docs written — open them side by side and READ the prose:")
    print(f"  A (DNA off): {out_a}")
    print(f"  B (DNA on):  {out_b}")
    print(
        "\nHonest note: identical section HEADINGS are EXPECTED — they come from "
        "the template, not the DNA. The DNA acts inside the section bodies "
        "(covenant cushion shown as math; stress moving growth AND margin). On "
        "a doc the model already knows (credit_memo) it writes a decent one "
        "either way. The DNA earns its keep most on SPECIALIST docs the model "
        "has no prior for — for a sharper test try:\n"
        "  SMOKE_TYPE=ils_cat_bond_memo bash scripts/run_dna_smoke.sh"
    )


if __name__ == "__main__":
    asyncio.run(main())
