#!/usr/bin/env python3
"""Dormant-flag CI gate.

Fails when someone adds a new ``<flag>: bool = False`` to
``cyrenza/config.py`` without justifying it on the allowlist below.
The rule: every ``False``-defaulted boolean setting must be either

* a genuine **kill switch** (rollback-only, defaulted off because the
  feature is ON by code inlined at the call site), or
* a genuine **environment dependency** (requires an external
  credential / service that dev environments lack), or
* a genuine **cost gate** (turning it on incurs per-call money that
  tenants should opt into).

Anything else — a feature "shipped behind a flag" that nobody ever
enables — is the failure mode we killed across Days 1–2 of the
"Delete the Dormant" programme. This script is the tripwire that
stops the next one landing.

When adding a new ``bool = False`` setting:

1. Prefer flipping to ``bool = True`` and deleting any ``if settings.foo``
   gate that would short-circuit it. New features ship default-on.
2. If you genuinely need it off, add it to ``_ALLOWLIST`` below with
   a one-line reason. PR review sees the list diff and can push
   back.
3. If you can't write a single honest sentence describing why it's
   off, you shouldn't be shipping it.

Usage::

    python scripts/check_no_dormant_flags.py           # CI mode (exit 1 on violation)
    python scripts/check_no_dormant_flags.py --list    # report all bool=False settings + category
    python scripts/check_no_dormant_flags.py --audit   # flag allowlist entries that no longer exist in config

See ``CONTRIBUTING.md`` "How We Ship" for the policy.
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path
from typing import Literal

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "cyrenza" / "config.py"

Category = Literal["kill_switch", "env_dependency", "cost_gate", "env_control"]


# ---------------------------------------------------------------------------
# Allowlist
# ---------------------------------------------------------------------------
# Every ``bool = False`` in ``cyrenza/config.py`` must be listed here
# with a category and a one-sentence reason. New entries force a PR
# review conversation about whether the feature should ship default-on
# instead.
#
# Categories:
#   * kill_switch    — rollback-only; the feature runs unconditionally
#                      in code, this flag is the fire alarm.
#   * env_dependency — requires external credentials / services that
#                      dev environments legitimately lack.
#   * cost_gate      — turning it on incurs per-call money; tenants
#                      opt in via admin settings.
#   * env_control    — dev-vs-prod behaviour control; not a feature.
#
# Adding to this list is cheap. Adding without a real reason is how
# we got the dormant-flag graveyard the last time.
# ---------------------------------------------------------------------------

_ALLOWLIST: dict[str, tuple[Category, str]] = {
    # --- Security gates (False IS the feature: fail-closed authz) -----
    "enable_impersonation": (
        "env_control",
        "Cross-tenant impersonation stays off unless an operator "
        "deployment explicitly enables it — default-on would be the "
        "account-takeover hole remediation Phase 0.1 closed.",
    ),
    "allow_dev_auth": (
        "env_control",
        "Header-based dev auth bypass; must be opt-in even in "
        "development so a staging deploy can never inherit it.",
    ),

    # --- Env control (not features) -----------------------------------
    "debug": (
        "env_control",
        "Dev-vs-prod debug mode. Not a feature gate.",
    ),
    "require_weaviate_at_startup": (
        "env_control",
        "Fails prod startup on Weaviate outage; dev stays permissive.",
    ),
    "otel_enabled": (
        "env_dependency",
        "OpenTelemetry export requires OTLP endpoint config; off in dev.",
    ),
    "routing_audit_redact_messages": (
        "env_control",
        "PII-redact audit logs; enabled per environment regulatory need.",
    ),

    # --- Kill switches (feature runs unconditionally in code) ---------
    "vault_embedding_budget_enforced": (
        "kill_switch",
        "Observability-only initial rollout of the byte-budget "
        "limiter; ledger writes happen unconditionally.",
    ),

    # --- Cost gates (real money per call) ------------------------------
    # Remediation Phase 2b (April 2026) removed
    # ``artifact_synthesis_aggressive_retry`` — it was documented as a
    # third-retry Opus path but never wired to any code. The Phase 2a
    # failure-classification contract caps synthesis at two attempts.
    # 2026-07-02: ``ocr_vision_llm_fallback`` flipped default-ON (capability-
    # diagnosis fix — a scanned rent roll silently ingesting as garbage is a
    # worse failure than the ~$0.01/page vision cost) and left the allowlist.
    "rag_use_hyde": (
        "cost_gate",
        "Hypothetical-Document Embeddings adds an LLM call before "
        "every query; tenants opt in for RAG quality boost.",
    ),
    "deadline_extraction_enabled": (
        "cost_gate",
        "Haiku classifier per ingested document for deadline "
        "extraction; tenants opt in (law firms, regulated ops).",
    ),
    "delegation_ab_eval_enabled": (
        "cost_gate",
        "T-AE P0.6 delegate_agent A/B eval — doubles the weekly "
        "eval LLM spend by running each prompt in both delegation "
        "modes. Opt-in so staging can validate the harness before "
        "production absorbs the extra cost.",
    ),

    # --- Env dependency (requires external config) --------------------
    "watcher_email_for_high_severity": (
        "env_dependency",
        "Requires SMTP config; no-op without it.",
    ),
    "watcher_slack_for_high_severity": (
        "env_dependency",
        "Requires Slack adapter config per tenant.",
    ),

}


# ---------------------------------------------------------------------------
# Scanner
# ---------------------------------------------------------------------------


def _find_bool_false_settings(source: str) -> list[tuple[str, int]]:
    """Return ``(name, lineno)`` for every ``<name>: bool = False`` in
    the ``Settings`` class body."""
    tree = ast.parse(source)
    hits: list[tuple[str, int]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "Settings":
            for item in node.body:
                if not isinstance(item, ast.AnnAssign):
                    continue
                if not isinstance(item.target, ast.Name):
                    continue
                if item.annotation is None or item.value is None:
                    continue
                ann = ast.unparse(item.annotation)
                val = ast.unparse(item.value)
                if ann == "bool" and val == "False":
                    hits.append((item.target.id, item.lineno))
            # There's only one Settings class; stop walking.
            break

    return hits


def _run_check() -> int:
    source = CONFIG_PATH.read_text(encoding="utf-8")
    hits = _find_bool_false_settings(source)

    dormant = [
        (name, lineno)
        for name, lineno in hits
        if name not in _ALLOWLIST
    ]

    if not dormant:
        print(
            f"[dormant-flag-check] OK — {len(hits)} bool=False settings "
            f"all justified on the allowlist."
        )
        return 0

    print(
        "[dormant-flag-check] FAIL — found bool=False settings with no "
        "allowlist entry:",
        file=sys.stderr,
    )
    for name, lineno in dormant:
        print(
            f"  cyrenza/config.py:{lineno}  {name}: bool = False",
            file=sys.stderr,
        )
    print("", file=sys.stderr)
    print(
        "Fix by one of:", file=sys.stderr,
    )
    print(
        "  1. Flip default to True, delete any gating `if settings.foo:` "
        "branch. (Preferred — this is why the rule exists.)",
        file=sys.stderr,
    )
    print(
        "  2. Delete the flag entirely if the feature isn't worth "
        "shipping.",
        file=sys.stderr,
    )
    print(
        "  3. Add to _ALLOWLIST in scripts/check_no_dormant_flags.py "
        "with a category and a real one-sentence reason. Reviewers will "
        "push back on hollow justifications.",
        file=sys.stderr,
    )
    print("", file=sys.stderr)
    print(
        "See CONTRIBUTING.md \"How We Ship\" for the full policy.",
        file=sys.stderr,
    )
    return 1


def _run_list() -> int:
    source = CONFIG_PATH.read_text(encoding="utf-8")
    hits = _find_bool_false_settings(source)

    by_category: dict[str, list[str]] = {
        "kill_switch": [],
        "env_dependency": [],
        "cost_gate": [],
        "env_control": [],
        "UNALLOWLISTED": [],
    }
    for name, _ in hits:
        entry = _ALLOWLIST.get(name)
        cat = entry[0] if entry else "UNALLOWLISTED"
        by_category[cat].append(name)

    for cat in ("kill_switch", "env_dependency", "cost_gate", "env_control"):
        names = by_category[cat]
        if not names:
            continue
        print(f"\n{cat} ({len(names)}):")
        for name in sorted(names):
            reason = _ALLOWLIST[name][1]
            print(f"  {name} — {reason}")

    if by_category["UNALLOWLISTED"]:
        print(f"\nUNALLOWLISTED ({len(by_category['UNALLOWLISTED'])}):")
        for name in sorted(by_category["UNALLOWLISTED"]):
            print(f"  {name}  *** CI will fail on this ***")

    return 0


def _run_audit() -> int:
    """Flag allowlist entries that no longer exist in config.py."""
    source = CONFIG_PATH.read_text(encoding="utf-8")
    hits = {name for name, _ in _find_bool_false_settings(source)}

    stale = sorted(name for name in _ALLOWLIST if name not in hits)
    if not stale:
        print(
            f"[dormant-flag-check] OK — all {len(_ALLOWLIST)} allowlist "
            f"entries correspond to live config settings."
        )
        return 0

    print(
        "[dormant-flag-check] FAIL — allowlist has stale entries:",
        file=sys.stderr,
    )
    for name in stale:
        print(f"  {name}", file=sys.stderr)
    print(
        "\nRemove these from _ALLOWLIST in scripts/check_no_dormant_flags.py.",
        file=sys.stderr,
    )
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--list", action="store_true",
        help="Print every bool=False setting grouped by category.",
    )
    parser.add_argument(
        "--audit", action="store_true",
        help="Fail if the allowlist has entries that no longer exist "
        "in config.py (prevents allowlist rot).",
    )
    args = parser.parse_args()

    if args.list:
        return _run_list()
    if args.audit:
        return _run_audit()
    return _run_check()


if __name__ == "__main__":
    sys.exit(main())
