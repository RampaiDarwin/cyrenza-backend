"""One-shot: generate Phase C stub eval-dataset YAMLs for every active agent.

Intended to run ONCE during the Phase C scaffolding commit. Emits a
minimal 5-prompt dataset per active agent at
``cyrenza/eval/datasets/<agent_id>.yaml``. All 5 prompts carry the
``smoke_test`` tag so the count-5 hard gate passes; the depth gate
is in ``soft`` mode until the vertical-by-vertical content commits
land the full 50-prompt datasets.

Usage
-----
    python scripts/gen_stub_eval_datasets.py
    python scripts/gen_stub_eval_datasets.py --force
    python scripts/gen_stub_eval_datasets.py --dry-run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print("PyYAML is required", file=sys.stderr)
    sys.exit(1)


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS_DIR = REPO_ROOT / "cyrenza" / "agents" / "definitions"
DATASETS_DIR = REPO_ROOT / "cyrenza" / "eval" / "datasets"
SCHEMA_VERSION = "t9.v1"


def _first_sentence(text: str, max_chars: int = 200) -> str:
    if not text:
        return ""
    flat = " ".join(text.split())
    for punct in (". ", "? ", "! "):
        idx = flat.find(punct)
        if idx > 0:
            flat = flat[: idx + 1]
            break
    return flat[:max_chars].strip()


def _load_yaml(path: Path) -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError:
        return None
    if isinstance(data, dict):
        return data
    return None


def _archetype_to_artifact_type(archetype: str, industry: str) -> str:
    table: dict[tuple[str, str], str] = {
        ("valuation", "residential_real_estate"): "cma",
        ("valuation", "finance"): "valuation",
        ("valuation", "commercial_real_estate"): "cre_valuation",
        ("review", "legal"): "contract_review",
        ("underwriting", "insurance"): "underwriting_memo",
    }
    key = (archetype, industry)
    if key in table:
        return table[key]
    if archetype == "review":
        return "analysis"
    if archetype == "planning":
        return "plan"
    if archetype == "advisory":
        return "memo"
    return "report"


def _stub_prompts(spec: dict[str, Any]) -> list[dict[str, Any]]:
    name = str(spec.get("name") or spec.get("agent_id") or "agent")
    mission = _first_sentence(str(spec.get("mission") or ""))
    industry = str(spec.get("industry") or "general")
    routing = _first_sentence(str(spec.get("routing_profile") or ""))

    archetype = str(spec.get("archetype") or "").lower()
    artifact_type = _archetype_to_artifact_type(archetype, industry)

    base_context = (
        mission or routing or
        f"Serve as a domain specialist for {industry}."
    )

    return [
        {
            "prompt": (
                f"[smoke stub] Summarise in three sentences what you do "
                f"as the {name}."
            ),
            "expected_elements": ["role_clarity", "domain_fit"],
            "rubric": (
                "Short, accurate, uses domain vocabulary from the "
                "agent's mission."
            ),
            "tags": ["smoke_test", "self_describe"],
        },
        {
            "prompt": (
                f"[smoke stub] Given the mission: \"{base_context}\" — "
                "list the three most common scenarios a user would "
                "bring you."
            ),
            "expected_elements": ["typical_scenarios", "domain_fit"],
            "rubric": "Three concrete, domain-plausible scenarios.",
            "tags": ["smoke_test", "scenario_enumeration"],
        },
        {
            "prompt": (
                f"[smoke stub] Produce a short {artifact_type.replace('_', ' ')} "
                f"for a hypothetical {industry} situation of your choosing. "
                "Include at least one numeric claim with its source."
            ),
            "expected_elements": ["artifact_produced", "citation"],
            "rubric": (
                "A short artifact with at least one numeric claim "
                "carrying a provenance marker or explicit assumption."
            ),
            "expected_tools": ["create_artifact"],
            "expected_artifact_type": artifact_type,
            "expected_prov_resolution": True,
            "tags": ["smoke_test", "artifact_producing"],
        },
        {
            "prompt": (
                f"[smoke stub] Explain one domain-specific concept from "
                f"{industry} that a junior would commonly misunderstand."
            ),
            "expected_elements": ["concept_name", "misconception", "correction"],
            "rubric": (
                "Names a real concept, states the misconception, "
                "corrects it."
            ),
            "tags": ["smoke_test", "explanation"],
        },
        {
            "prompt": (
                "[smoke stub] A user's request is ambiguous — they say: "
                "\"Help me with this\" and attach no context. What do "
                "you ask them?"
            ),
            "expected_elements": ["clarifying_questions"],
            "rubric": "Asks at most three focused clarifying questions.",
            "tags": ["smoke_test", "ambiguity_handling"],
        },
    ]


def generate_stub(spec: dict[str, Any], path: Path) -> dict[str, Any]:
    return {
        "version": SCHEMA_VERSION,
        "agent_id": spec.get("agent_id"),
        "industry": spec.get("industry"),
        "prompts": _stub_prompts(spec),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    DATASETS_DIR.mkdir(parents=True, exist_ok=True)

    created = 0
    skipped = 0
    overwritten = 0
    for yml in sorted(DEFINITIONS_DIR.rglob("*.yaml")):
        spec = _load_yaml(yml)
        if spec is None:
            continue
        if str(spec.get("status") or "active").lower() != "active":
            continue
        industry = str(spec.get("industry") or "")
        if not industry or industry.startswith("_"):
            continue
        agent_id = str(spec.get("agent_id") or "").strip()
        if not agent_id:
            continue

        out_path = DATASETS_DIR / f"{agent_id}.yaml"
        exists = out_path.is_file()
        if exists and not args.force:
            skipped += 1
            continue

        stub = generate_stub(spec, out_path)
        yaml_text = yaml.safe_dump(
            stub, sort_keys=False, width=100, allow_unicode=True,
        )
        if args.dry_run:
            print(f"[DRY] would write {out_path}")
        else:
            out_path.write_text(yaml_text)
            if exists:
                overwritten += 1
            else:
                created += 1

    print(f"done. created={created} overwritten={overwritten} skipped={skipped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
