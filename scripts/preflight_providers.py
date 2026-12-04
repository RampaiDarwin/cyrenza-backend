"""Pre-flight provider health check for the models Cyrenza actually routes.

Use before a demo: ``python -m scripts.preflight_providers``. No Redis
required. Provider credentials must be present in ``.env`` or the standard
AWS credential chain. Each active model receives one minimal live request.
"""

from __future__ import annotations

import asyncio
import sys
import time
from typing import Any

from cyrenza.llm.providers import MessageEnd, get_provider
from cyrenza.llm.registry import (
    MODELS,
    TIER_DEFAULTS,
    live_equivalent_model,
)

# ANSI colour helpers — disabled when stdout isn't a TTY so the output
# is grep-friendly in CI logs.
_IS_TTY = sys.stdout.isatty()


def _c(code: str, s: str) -> str:
    if not _IS_TTY:
        return s
    return f"\033[{code}m{s}\033[0m"


def _green(s: str) -> str:
    return _c("32", s)


def _red(s: str) -> str:
    return _c("31", s)


def _yellow(s: str) -> str:
    return _c("33", s)


def _dim(s: str) -> str:
    return _c("2", s)


def _bold(s: str) -> str:
    return _c("1", s)


async def _probe(model) -> dict[str, Any]:
    start = time.monotonic()
    try:
        provider = get_provider(model.provider)
        async with asyncio.timeout(45):
            from cyrenza.llm.providers import stream_model

            events = await stream_model(
                provider=provider,
                model=model,
                system_prompt="You are a connectivity probe.",
                messages=[{"role": "user", "content": "Reply only OK."}],
                tools=None,
                temperature=0,
                max_tokens=1,
                egress_purpose="connectivity_probe",
                egress_data_class="operational_probe",
            )
            async for event in events:
                if isinstance(event, MessageEnd):
                    break
        latency_ms = (time.monotonic() - start) * 1000.0
        return {
            "ok": True,
            "provider": model.provider,
            "model_id": model.model_id,
            "latency_ms": round(latency_ms, 1),
            "error": None,
            "error_class": None,
        }
    # rationale: preflight classifies every provider error the same
    # way the executor does; we want to see the mapped class on stdout.
    except Exception as exc:
        latency_ms = (time.monotonic() - start) * 1000.0
        return {
            "ok": False,
            "provider": model.provider,
            "model_id": model.model_id,
            "latency_ms": round(latency_ms, 1),
            "error": str(exc)[:120],
            "error_class": type(exc).__name__,
        }


async def main(only_models: list[str] | None = None) -> int:
    # Probe the concrete models the five capability tiers resolve to in the
    # current environment. Call-time redirects (Bedrock, Gemini-compatible or
    # local deployments) are applied before deduplication so the result reports
    # the production route rather than obsolete registry entries.
    requested = (
        [MODELS[model_id] for model_id in only_models if model_id in MODELS]
        if only_models
        else [MODELS[model_id] for model_id in TIER_DEFAULTS.values()]
    )
    active = [live_equivalent_model(model) for model in requested]
    targets = list({(model.provider, model.model_id): model for model in active}.values())
    if not targets:
        print(_red(f"No models matched {only_models!r}"))
        return 2

    # API-key presence sanity check — dead keys show up as AuthFailedError
    # below, but a MISSING key reports a clearer failure up front.
    from cyrenza.config import get_settings
    s = get_settings()
    key_status = {
        "anthropic": bool(s.anthropic_api_key),
        "openai": bool(s.openai_api_key),
        "google": bool(s.google_api_key),
    }
    for prov, have in key_status.items():
        marker = _green("✓") if have else _red("✗ MISSING")
        print(f"  {prov:10s} api_key: {marker}")
    print()

    # Fan out in parallel — each probe is bounded by the provider SDK's
    # own timeout; the slowest probe gates total wall clock.
    print(_bold(f"Probing {len(targets)} model(s) in parallel..."))
    results = await asyncio.gather(*(_probe(m) for m in targets))

    # Summary table
    print()
    header = f"  {'PROVIDER':10s} {'MODEL':30s} {'STATUS':8s} {'LATENCY':>10s}  NOTE"
    print(_bold(header))
    print(_dim("  " + "-" * (len(header) - 2)))

    green = 0
    red = 0
    for r in sorted(results, key=lambda r: (r["provider"], r["model_id"])):
        if r["ok"]:
            green += 1
            status = _green("OK")
            note = ""
        else:
            red += 1
            status = _red(r["error_class"] or "FAIL")
            note = _dim(r["error"] or "")
        print(
            f"  {r['provider']:10s} {r['model_id']:30s} {status:8s} "
            f"{r['latency_ms']:>8.1f}ms  {note}"
        )

    print()
    if red == 0:
        print(_green(f"✓ All {green} models healthy — demo should fly."))
        return 0

    # Break down by provider so ops sees "all Anthropic dead" cleanly.
    by_provider: dict[str, list[dict]] = {}
    for r in results:
        by_provider.setdefault(r["provider"], []).append(r)
    print(_bold("Breakdown by provider:"))
    for prov, rows in by_provider.items():
        ok = sum(1 for r in rows if r["ok"])
        total = len(rows)
        if ok == total:
            print(f"  {prov}: {_green(f'{ok}/{total} healthy')}")
        elif ok == 0:
            print(f"  {prov}: {_red(f'0/{total} — PROVIDER DOWN')}")
        else:
            print(f"  {prov}: {_yellow(f'{ok}/{total} partial — some models failing')}")

    # Demo-readiness call: if at least one provider has one healthy
    # model, the fallback chain can rescue the turn.
    any_healthy = green > 0
    if any_healthy:
        print()
        print(_yellow(
            "⚠ Some models failing but at least one provider is alive — "
            "fallback chain should rescue turns, but demo narration needs "
            "to know which flow routes around the dead provider."
        ))
        return 1

    print()
    print(_red(
        "✗ NO healthy model. Every provider is down or mis-configured. "
        "Do NOT start the demo until this clears."
    ))
    return 3


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    code = asyncio.run(main(only_models=args or None))
    sys.exit(code)
