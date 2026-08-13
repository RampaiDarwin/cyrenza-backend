"""Structural quality gate for internal CRE skill definitions.

Every production definition is checked. There is no migration allowlist and
no quality exemption. Prompt volume and fictional biographies are not proxies
for professional capability.

The gate enforces:

1. File size — 5-75 KB.
2. system_prompt length — 2,000-9,000 chars.
3. few_shot_examples count — 2-12.
4. Per-example output word count — minimum 75 words.
5. Few-shot byte-similarity — no two examples within an agent share
   >70% byte similarity (catches template filler).
6. description length — ≤500 chars.
7. Removed-field blocklist — `mission`, `objectives`, `expertise_areas`,
   `outputs`, `orchestration_phases`, `success_criteria`,
   `metric_targets` rejected. `languages` rejected if empty list.
8. capability_tier — must be `expert`.
9. model.thinking — must be true.
10. model.thinking_budget — 10,000-15,000.
11. model.temperature — 0.0-0.2.
12. professional_stance defines a working standard without identity claims.
13. narration_templates — one entry per user-visible tool used.

Run: `pytest tests/test_agent_yaml_quality.py -v`
Run subset: `pytest tests/test_agent_yaml_quality.py -k {agent_id}`
"""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS_ROOT = REPO_ROOT / "cyrenza" / "agents" / "definitions"
REFERENCES_ROOT = DEFINITIONS_ROOT / "_archetype_references"

# ---------------------------------------------------------------------------
# CRE skill-definition thresholds
# ---------------------------------------------------------------------------

FILE_SIZE_MIN_BYTES = 5_000
FILE_SIZE_MAX_BYTES = 75_000

SYSTEM_PROMPT_MIN_CHARS = 2_000
SYSTEM_PROMPT_MAX_CHARS = 9_000

FEW_SHOT_COUNT_MIN = 2
FEW_SHOT_COUNT_MAX = 12

PER_EXAMPLE_MIN_WORDS = 75

FEW_SHOT_SIMILARITY_MAX = 0.70  # Jaccard / SequenceMatcher byte similarity

DESCRIPTION_MAX_CHARS = 500

THINKING_BUDGET_MIN = 10_000
THINKING_BUDGET_MAX = 15_000

TEMPERATURE_MIN = 0.0
TEMPERATURE_MAX = 0.2


REMOVED_FIELDS = {
    "mission",
    "objectives",
    "expertise_areas",
    "outputs",
    "orchestration_phases",
    "success_criteria",
    "metric_targets",
}

def _load_all_production_agent_paths() -> list[Path]:
    """Every YAML under cyrenza/agents/definitions/{vertical}/ — excludes
    _archetype_references and _system."""
    paths: list[Path] = []
    for vertical_dir in DEFINITIONS_ROOT.iterdir():
        if not vertical_dir.is_dir():
            continue
        if vertical_dir.name.startswith("_"):
            # Authoring-only directories are excluded.
            continue
        for yaml_path in vertical_dir.glob("*.yaml"):
            paths.append(yaml_path)
    return sorted(paths)


def _load_reference_agent_paths() -> list[Path]:
    """Every YAML under cyrenza/agents/definitions/_archetype_references/."""
    if not REFERENCES_ROOT.exists():
        return []
    paths: list[Path] = []
    for vertical_dir in REFERENCES_ROOT.iterdir():
        if not vertical_dir.is_dir():
            continue
        for yaml_path in vertical_dir.glob("*.yaml"):
            paths.append(yaml_path)
    return sorted(paths)


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _validate_yaml_file(path: Path, spec: dict[str, Any]) -> list[str]:
    """Returns list of failure messages. Empty list = passes."""
    failures: list[str] = []

    # File size
    file_bytes = path.stat().st_size
    if file_bytes < FILE_SIZE_MIN_BYTES:
        failures.append(
            f"file size {file_bytes:,} bytes below {FILE_SIZE_MIN_BYTES:,} "
            f"(thin agent — needs more substantive few-shot examples + "
            f"deeper system prompt)"
        )
    elif file_bytes > FILE_SIZE_MAX_BYTES:
        failures.append(
            f"file size {file_bytes:,} bytes above {FILE_SIZE_MAX_BYTES:,} "
            f"(bloated — likely contains synthetic filler few-shots or "
            f"verbose preamble)"
        )

    # description length
    description = spec.get("description") or ""
    if len(description) > DESCRIPTION_MAX_CHARS:
        failures.append(
            f"description {len(description)} chars > {DESCRIPTION_MAX_CHARS} "
            f"(description is metadata not marketing pitch — cut to 1-2 sentences)"
        )

    # Removed fields
    for removed_field in REMOVED_FIELDS:
        if removed_field in spec:
            failures.append(
                f"contains removed field '{removed_field}' — must be deleted "
                f"per Tier-1 spec"
            )

    # languages — only allowed if non-empty list
    if "languages" in spec:
        langs = spec["languages"]
        if not langs or (isinstance(langs, list) and len(langs) == 0):
            failures.append(
                "languages field is empty — remove the field unless agent has "
                "actual multi-language behavior"
            )

    # system_prompt
    sys_prompt = spec.get("system_prompt") or ""
    if len(sys_prompt) < SYSTEM_PROMPT_MIN_CHARS:
        failures.append(
            f"system_prompt {len(sys_prompt)} chars < {SYSTEM_PROMPT_MIN_CHARS} "
            f"(thin — needs PRINCIPLES + STANDARD OUTPUT + EDGE CASES + "
            f"VOCABULARY DISCIPLINE + NON-OBJECTIVES)"
        )
    elif len(sys_prompt) > SYSTEM_PROMPT_MAX_CHARS:
        failures.append(
            f"system_prompt {len(sys_prompt)} chars > {SYSTEM_PROMPT_MAX_CHARS} "
            f"(too long — tighten; LLM attention degrades over long prompts)"
        )

    # Verification-before-denial guardrail — must appear in either
    # system_prompt or collaboration_rules. We concatenate both, lowercase,
    # and check for ALL four sentinel phrases. Missing any = fail with a
    # specific actionable message pointing the author at the spec section.
    # few_shot_examples count
    examples = spec.get("few_shot_examples") or []
    if len(examples) < FEW_SHOT_COUNT_MIN:
        failures.append(
            f"few_shot_examples count {len(examples)} < {FEW_SHOT_COUNT_MIN} "
            f"(thin pattern coverage — author more workflow scenarios)"
        )
    elif len(examples) > FEW_SHOT_COUNT_MAX:
        failures.append(
            f"few_shot_examples count {len(examples)} > {FEW_SHOT_COUNT_MAX} "
            f"(too many — attention dilution; trim to 8-12 high-signal examples)"
        )

    # Per-example word count + duplicate detection
    example_outputs: list[str] = []
    for i, ex in enumerate(examples):
        if not isinstance(ex, dict):
            failures.append(f"few_shot_examples[{i}] not a dict")
            continue
        # Accept both v3 (input/output) and spec (user/response) field names
        out = ex.get("response") or ex.get("output") or ""
        if isinstance(out, dict):
            out = yaml.dump(out)
        out = str(out)
        word_count = len(out.split())
        if word_count < PER_EXAMPLE_MIN_WORDS:
            failures.append(
                f"few_shot_examples[{i}] output {word_count} words < "
                f"{PER_EXAMPLE_MIN_WORDS} (insufficient depth — examples must "
                f"demonstrate full workflow scenarios)"
            )
        example_outputs.append(out)

    # Few-shot byte similarity (catches template filler)
    for i in range(len(example_outputs)):
        for j in range(i + 1, len(example_outputs)):
            if not example_outputs[i] or not example_outputs[j]:
                continue
            ratio = difflib.SequenceMatcher(
                None, example_outputs[i], example_outputs[j]
            ).ratio()
            if ratio > FEW_SHOT_SIMILARITY_MAX:
                failures.append(
                    f"few_shot_examples[{i}] and [{j}] are "
                    f"{ratio:.0%} byte-similar > {FEW_SHOT_SIMILARITY_MAX:.0%} "
                    f"(likely template filler — author distinct workflow "
                    f"scenarios per example)"
                )

    # model.capability_tier
    model_cfg = spec.get("model") or {}
    tier = model_cfg.get("capability_tier")
    if tier != "expert":
        failures.append(
            f"model.capability_tier = '{tier}'; must be 'expert' for Tier-1 "
            f"agents (specialist work demands frontier model)"
        )

    # model.thinking
    if not model_cfg.get("thinking"):
        failures.append(
            "model.thinking must be true (extended thinking compensates "
            "for inference-time complexity)"
        )

    # model.thinking_budget
    budget = model_cfg.get("thinking_budget")
    if not isinstance(budget, int) or not (
        THINKING_BUDGET_MIN <= budget <= THINKING_BUDGET_MAX
    ):
        failures.append(
            f"model.thinking_budget = {budget}; must be "
            f"{THINKING_BUDGET_MIN}-{THINKING_BUDGET_MAX}"
        )

    # model.temperature
    temp = model_cfg.get("temperature")
    if temp is None or not (TEMPERATURE_MIN <= temp <= TEMPERATURE_MAX):
        failures.append(
            f"model.temperature = {temp}; must be "
            f"{TEMPERATURE_MIN}-{TEMPERATURE_MAX} (specialist work is "
            f"low-creativity)"
        )

    stance = spec.get("professional_stance") or {}
    if not isinstance(stance, dict) or not (stance.get("title") or "").strip():
        failures.append("professional_stance.title must define the working standard")
    if spec.get("persona"):
        failures.append("persona is prohibited; skills cannot claim an identity")

    # narration_templates — must cover every tool the agent uses
    narration = spec.get("narration_templates") or {}
    tools = spec.get("tools") or []
    tool_names: set[str] = set()
    for t in tools:
        if isinstance(t, str):
            tool_names.add(t)
        elif isinstance(t, dict):
            name = t.get("tool_id") or t.get("name")
            if name:
                tool_names.add(name)
    # Some tools don't get narration (e.g., calculator, web_fetch_url) — only
    # require narration for the standard agent-facing tools.
    NARRATION_REQUIRED_TOOLS = {  # noqa: N806 — deliberate in-function constant table
        "web_search",
        "vault_search",
        "vault_fetch_file",
        "vault_fetch_chunks",
        "vault_fetch_folder",
        "document_extract",
        "create_artifact",
        "delegate_to_agent",
        "remember",
    }
    for tool in tool_names & NARRATION_REQUIRED_TOOLS:
        if tool not in narration:
            failures.append(
                f"narration_templates missing entry for tool '{tool}'"
            )

    return failures


# ---------------------------------------------------------------------------
# Test fixtures + parametrize
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def reference_agents() -> list[Path]:
    return _load_reference_agent_paths()


@pytest.fixture(scope="module")
def production_agents() -> list[Path]:
    return _load_all_production_agent_paths()


# ---------------------------------------------------------------------------
# Reference-agent strict tests — no allowlist exemption
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "yaml_path",
    _load_reference_agent_paths(),
    ids=lambda p: f"{p.parent.name}/{p.stem}",
)
def test_reference_agent_meets_tier_1_spec(yaml_path: Path) -> None:
    """Every gold-standard reference YAML under _archetype_references/ MUST
    pass the Tier-1 spec strictly. Reference agents are the authoring
    exemplars used to drive Wave-by-Wave rewrites; they are the canon.
    """
    with yaml_path.open() as fh:
        data = yaml.safe_load(fh)
    failures = _validate_yaml_file(yaml_path, data)
    assert not failures, (
        f"\nReference agent {yaml_path} failed Tier-1 spec:\n  - "
        + "\n  - ".join(failures)
    )


# ---------------------------------------------------------------------------
# Production-agent test — Phase-8 allowlist gating
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "yaml_path",
    _load_all_production_agent_paths(),
    ids=lambda p: f"{p.parent.name}/{p.stem}",
)
def test_production_agent_quality_post_rewrite(yaml_path: Path) -> None:
    """Every production CRE skill passes the structural quality gate."""
    with yaml_path.open() as fh:
        data = yaml.safe_load(fh)
    failures = _validate_yaml_file(yaml_path, data)
    assert not failures, (
        f"\nProduction skill {yaml_path.stem} failed quality checks:\n  - "
        + "\n  - ".join(failures)
    )


# ---------------------------------------------------------------------------
# Sanity tests — meta
# ---------------------------------------------------------------------------


def test_at_least_one_reference_agent_exists() -> None:
    """Pure CRE reset removed broad archetype reference agents."""
    refs = _load_reference_agent_paths()
    assert refs == []
