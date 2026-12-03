#!/usr/bin/env python
"""Bedrock/Claude flip verifier — run AFTER setting the .env block.

Two stages, fail-loud at each:

  1. WIRING (offline): confirms settings + registry route every tier to
     the Anthropic provider with bedrock transport — no AWS call. Tells
     you the .env is correct before you spend a credit.
  2. LIVE: one minimal streamed Claude call through Cyrenza's real
     AnthropicProvider (AsyncAnthropicBedrock). Surfaces the exact AWS
     error (region / credentials / model-access) when it fails, instead
     of a generic boot degradation.

    .venv/bin/python -m scripts.verify_bedrock_synthesis
"""
from __future__ import annotations

import asyncio


def _stage(n: str) -> None:
    print(f"\n=== {n} ===", flush=True)


def _check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    return ok


async def main() -> int:
    from cyrenza.config import get_settings
    from cyrenza.llm.registry import live_equivalent_model, resolve_model

    s = get_settings()
    ok = True

    _stage("1. wiring (offline)")
    transport = (s.anthropic_transport or "api").strip().lower()
    ok &= _check("ANTHROPIC_TRANSPORT=bedrock", transport == "bedrock",
                 f"got '{transport}'")
    ok &= _check("BEDROCK_MODEL_ID set", bool((s.bedrock_model_id or "").strip()),
                 s.bedrock_model_id or "(empty)")
    ok &= _check("AWS_REGION set", bool((s.aws_region or "").strip()), s.aws_region or "(empty)")
    ok &= _check("LOCAL_MODEL cleared (else everything routes to it)",
                 not (s.local_model or "").strip(),
                 f"LOCAL_MODEL='{s.local_model}'" if (s.local_model or "").strip() else "")
    ok &= _check("CHAT_PROVIDER not 'gemini' (else routes to Gemini)",
                 (s.chat_provider or "").strip().lower() != "gemini",
                 s.chat_provider or "")

    routed_provider = None
    for tier in ("basic", "standard", "advanced", "expert", "frontier"):
        live = live_equivalent_model(resolve_model(tier))
        if live.provider != "anthropic":
            ok &= _check(f"tier '{tier}' routes to Anthropic", False,
                         f"got provider '{live.provider}' / {live.model_id}")
        routed_provider = live.provider
    ok &= _check("all tiers route to Anthropic/Bedrock", routed_provider == "anthropic")

    if not ok:
        print("\nWIRING INCOMPLETE — fix .env above before the live call. "
              "No AWS call attempted.")
        return 1

    _stage("2. live Claude call through AnthropicProvider")
    try:
        from cyrenza.llm.providers import AnthropicProvider, stream_model
        from cyrenza.llm.registry import resolve_model as _rm

        provider = AnthropicProvider()
        model = _rm("advanced")
        chunks: list[str] = []
        events = await stream_model(
            provider=provider,
            model=model,
            system_prompt="You are a terse assistant.",
            messages=[{"role": "user", "content": "Reply with exactly: BEDROCK_OK"}],
            tools=None,
            temperature=0.0,
            max_tokens=16,
            egress_purpose="connectivity_probe",
            egress_data_class="operational_probe",
        )
        async for ev in events:
            text = getattr(ev, "text", None) or (
                ev.get("text") if isinstance(ev, dict) else None
            )
            if text:
                chunks.append(text)
        out = "".join(chunks).strip()
        if not _check("streamed a response from Bedrock", bool(out), out[:80] or "(empty)"):
            return 1
        print(f"\nBEDROCK LIVE — Cyrenza synthesis can run on Claude "
              f"(model id: {get_settings().bedrock_model_id}).")
        print("Next: re-run scripts/verify_firm_compounding.py — the "
              "compounding demo should pass first try on a frontier model.")
        return 0
    except Exception as e:
        print(f"\n  [FAIL] live call raised: {type(e).__name__}: {str(e)[:400]}")
        print("\n  Common causes, in order:")
        print("   - AccessDeniedException / model access: enable the Claude")
        print("     model in Bedrock -> Model access for AWS_REGION.")
        print("   - Could not connect / region: BEDROCK_MODEL_ID is an")
        print("     inference-profile id (e.g. us.anthropic.claude-...-v1:0)")
        print("     that must match AWS_REGION's prefix (us./eu./apac.).")
        print("   - NoCredentialsError: set AWS_ACCESS_KEY_ID +")
        print("     AWS_SECRET_ACCESS_KEY (or run on an instance role).")
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
