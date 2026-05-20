"""Pre-flight provider health check — hits every registered LLM
provider with a real 1-token "ping" and reports green/red + latency.

Use before a demo: ``python -m scripts.preflight_providers``. No Redis
required; breakers reset at process start. Provider API keys must be
in ``.env``.

The probe is the same one the 5-minute scheduler tick runs (Phase 4),
so this also doubles as a "did the probe infrastructure wire up"
confidence check without waiting 5 minutes for the first tick.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from typing import Any

from cyrenza.llm.registry import MODELS
from cyrenza.llm.routing.probes import _send_ping
from cyrenza.llm.routing.classifier import wrap
from cyrenza.observability.circuit_breaker import reset_all_breakers


# ANSI colour helpers — disabled when stdout isn't a TTY so the output
# is grep-friendly in CI logs.
_IS_TTY = sys.stdout.isatty()


def _c(code: str, s: str) -> str:
    if not _IS_TTY:
        return s
    return f"\033[{code}m{s}\033[0m"


_GREEN = lambda s: _c("32", s)
_RED = lambda s: _c("31", s)
_YELLOW = lambda s: _c("33", s)
_DIM = lambda s: _c("2", s)
_BOLD = lambda s: _c("1", s)


async def _probe(model) -> dict[str, Any]:
    start = time.monotonic()
    try:
        await _send_ping(model)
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
        typed = wrap(exc, model.provider)
        return {
            "ok": False,
            "provider": model.provider,
            "model_id": model.model_id,
            "latency_ms": round(latency_ms, 1),
            "error": str(exc)[:120],
            "error_class": type(typed).__name__,
        }


async def main(only_models: list[str] | None = None) -> int:
    reset_all_breakers()

    # By default probe every registered model; filter when an arg list
    # was passed so ops can spot-check one provider cheaply.
    targets = [
        m for m in MODELS.values()
        if not only_models or m.model_id in only_models
    ]
    if not targets:
        print(_RED(f"No models matched {only_models!r}"))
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
        marker = _GREEN("✓") if have else _RED("✗ MISSING")
        print(f"  {prov:10s} api_key: {marker}")
    print()

    # Fan out in parallel — each probe is bounded by the provider SDK's
    # own timeout; the slowest probe gates total wall clock.
    print(_BOLD(f"Probing {len(targets)} model(s) in parallel..."))
    results = await asyncio.gather(*(_probe(m) for m in targets))

    # Summary table
    print()
    header = f"  {'PROVIDER':10s} {'MODEL':30s} {'STATUS':8s} {'LATENCY':>10s}  NOTE"
    print(_BOLD(header))
    print(_DIM("  " + "-" * (len(header) - 2)))

    green = 0
    red = 0
    for r in sorted(results, key=lambda r: (r["provider"], r["model_id"])):
        if r["ok"]:
            green += 1
            status = _GREEN("OK")
            note = ""
        else:
            red += 1
            status = _RED(r["error_class"] or "FAIL")
            note = _DIM(r["error"] or "")
        print(
            f"  {r['provider']:10s} {r['model_id']:30s} {status:8s} "
            f"{r['latency_ms']:>8.1f}ms  {note}"
        )

    print()
    if red == 0:
        print(_GREEN(f"✓ All {green} models healthy — demo should fly."))
        return 0

    # Break down by provider so ops sees "all Anthropic dead" cleanly.
    by_provider: dict[str, list[dict]] = {}
    for r in results:
        by_provider.setdefault(r["provider"], []).append(r)
    print(_BOLD("Breakdown by provider:"))
    for prov, rows in by_provider.items():
        ok = sum(1 for r in rows if r["ok"])
        total = len(rows)
        if ok == total:
            print(f"  {prov}: {_GREEN(f'{ok}/{total} healthy')}")
        elif ok == 0:
            print(f"  {prov}: {_RED(f'0/{total} — PROVIDER DOWN')}")
        else:
            print(f"  {prov}: {_YELLOW(f'{ok}/{total} partial — some models failing')}")

    # Demo-readiness call: if at least one provider has one healthy
    # model, the fallback chain can rescue the turn.
    any_healthy = green > 0
    if any_healthy:
        print()
        print(_YELLOW(
            "⚠ Some models failing but at least one provider is alive — "
            "fallback chain should rescue turns, but demo narration needs "
            "to know which flow routes around the dead provider."
        ))
        return 1

    print()
    print(_RED(
        "✗ NO healthy model. Every provider is down or mis-configured. "
        "Do NOT start the demo until this clears."
    ))
    return 3


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    code = asyncio.run(main(only_models=args or None))
    sys.exit(code)
