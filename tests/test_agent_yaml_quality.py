"""Phase 8 — Tier-1 agent YAML structural quality gate.

Enforces docs/architecture/agent_authoring_spec.md per-field standards
on every agent YAML in cyrenza/agents/definitions/. Distinguishes:

- Reference agents (`_archetype_references/`) — must pass strictly.
- Production agents (industry directories) — currently exempted from
  Tier-1 enforcement during the Phase 8 rewrite sprint via an explicit
  allowlist. As each agent is rewritten to Tier-1, it is removed from
  the allowlist and must thereafter pass strictly. The allowlist
  shrinks every Wave; when empty, all 177 agents are at uniform Tier-1
  depth.

The gate enforces:

1. File size — 20-65 KB (rejects bloated original 80 + thin new 97).
2. system_prompt length — 4,000-8,000 chars.
3. few_shot_examples count — 8-12.
4. Per-example output word count — minimum 350 words.
5. Few-shot byte-similarity — no two examples within an agent share
   >70% byte similarity (catches template filler).
6. description length — ≤300 chars.
7. Removed-field blocklist — `mission`, `objectives`, `expertise_areas`,
   `outputs`, `orchestration_phases`, `success_criteria`,
   `metric_targets` rejected. `languages` rejected if empty list.
8. capability_tier — must be `expert`.
9. model.thinking — must be true.
10. model.thinking_budget — 10,000-15,000.
11. model.temperature — 0.0-0.2.
12. persona.years_experience — 18-22.
13. persona.credentials — 3-6 entries, no empty list.
14. narration_templates — one entry per tool used.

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
# Tier-1 spec thresholds (must match docs/architecture/agent_authoring_spec.md)
# ---------------------------------------------------------------------------

FILE_SIZE_MIN_BYTES = 20_000
# Bumped from 65,000 to 66,000 in 2026-04 alongside the system_prompt
# bump, to accommodate the mandatory Verification-Before-Denial block
# (~810 bytes including the indented YAML block scalar + collaboration
# rule bullet). Same rationale: the guardrail is structural fixed-cost
# content uniform across all agents, not authored bloat.
#
# Bumped from 66,000 to 75,000 in 2026-05 (Phase 12 prep — Wave 2 + Wave 3)
# to accommodate four uniform per-agent additions:
#   * G2 — DELEGATION-ROUTING block in tool_usage_guidance (~1.0KB)
#   * G3 — BATCH-PROCESSING block in tool_usage_guidance (~1.2KB)
#   * G1 — VERIFICATION-BEFORE-DENIAL block (already on the prior bump
#     for the 10 reference agents; rolled out to all 160 in Wave 1)
#   * G4 — grounded CREATE_ARTIFACT line per few-shot example (~80 bytes
#     × 8-10 examples = ~700 bytes)
# Aggregate per-agent fixed-cost growth ~3-4 KB. Pre-Wave-2 median was
# ~58 KB; post Wave-3 median is ~64 KB; max is ~71 KB. 75,000 gives
# 4 KB headroom for future structural additions while still flagging
# genuine authored bloat (>75 KB indicates synthetic filler, not
# uniform tool-wiring + grounding).
FILE_SIZE_MAX_BYTES = 75_000

SYSTEM_PROMPT_MIN_CHARS = 4_000
# Bumped from 8,000 to 8,800 in 2026-04 to accommodate the mandatory
# Verification-Before-Denial guardrail block (~750 chars) added to every
# Tier-1 agent's system_prompt. The guardrail is high-signal structural
# content uniform across all 177 agents; the 4-8K spirit (avoid attention
# dilution from authored prose) is preserved by treating the block as a
# fixed-cost addition rather than authored content.
SYSTEM_PROMPT_MAX_CHARS = 8_800

FEW_SHOT_COUNT_MIN = 8
FEW_SHOT_COUNT_MAX = 12

PER_EXAMPLE_MIN_WORDS = 350

FEW_SHOT_SIMILARITY_MAX = 0.70  # Jaccard / SequenceMatcher byte similarity

DESCRIPTION_MAX_CHARS = 300

THINKING_BUDGET_MIN = 10_000
THINKING_BUDGET_MAX = 15_000

TEMPERATURE_MIN = 0.0
TEMPERATURE_MAX = 0.2

YEARS_EXPERIENCE_MIN = 18
YEARS_EXPERIENCE_MAX = 22

CREDENTIALS_MIN = 3
CREDENTIALS_MAX = 6

REMOVED_FIELDS = {
    "mission",
    "objectives",
    "expertise_areas",
    "outputs",
    "orchestration_phases",
    "success_criteria",
    "metric_targets",
}

# ---------------------------------------------------------------------------
# Verification-Before-Denial guardrail (mandatory in every Tier-1 system_prompt)
#
# The highest-cost mistake in professional work is confidently denying that
# something exists when it does. Real practitioners check the matter file
# before saying "no." Cyrenza agents must too.
#
# Every Tier-1 system_prompt must contain the VERIFICATION-BEFORE-DENIAL block.
# We detect it via a small set of sentinel phrases that must ALL appear (case-
# insensitive). We use multiple sentinels rather than a single string match so
# minor copy-edits don't silently disable the gate; the WHOLE intent must be
# present.
# ---------------------------------------------------------------------------

VERIFICATION_BEFORE_DENIAL_SENTINELS = (
    "verification before denial",
    "vault_search",
    "let me check",
)
"""All sentinels must appear (case-insensitive) in either ``system_prompt``
or ``collaboration_rules`` of every Tier-1 agent. The combination is a strong
fingerprint of the mandatory block from
``docs/architecture/agent_authoring_spec.md``."""

# ---------------------------------------------------------------------------
# Phase 8 rewrite allowlist
#
# Production agents listed here are EXEMPTED from Tier-1 enforcement during
# the Phase 8 rewrite sprint. They are still loaded by the registry and
# usable in production at their current quality, but they have not yet been
# rewritten to Tier-1 standard.
#
# As each Phase 8 wave promotes its rewrites:
#   - Wave 1 promotion: remove Legal + Finance entries from this list
#   - Wave 2: remove Insurance + CRE
#   - Wave 3: remove Residential + Consulting
#   - Wave 4: remove Marketing + Business
#
# When the allowlist is empty, all 177 production agents have been rewritten
# to Tier-1. Reference agents under _archetype_references/ are NEVER on this
# list — they must always pass strictly.
# ---------------------------------------------------------------------------

_PHASE_8_REWRITE_ALLOWLIST_CACHE: set[str] | None = None


def _get_phase_8_allowlist() -> set[str]:
    """Lazy-loaded Phase-8 rewrite allowlist. First call walks all 177 agent
    YAMLs (~24s); subsequent calls return cached set instantly. Avoiding
    module-import-time bootstrap lets tools/validate_agent.py import the
    validator helpers without paying the bootstrap cost."""
    global _PHASE_8_REWRITE_ALLOWLIST_CACHE
    if _PHASE_8_REWRITE_ALLOWLIST_CACHE is not None:
        return _PHASE_8_REWRITE_ALLOWLIST_CACHE
    promoted = _load_promoted_agents()
    allowlist: set[str] = set()
    for path in _load_all_production_agent_paths():
        try:
            with path.open() as fh:
                data = yaml.safe_load(fh)
            agent_id = (data or {}).get("agent_id")
            if agent_id and agent_id not in promoted:
                allowlist.add(agent_id)
        # rationale: bootstrap-time tolerance; per-agent tests will catch parse failures
        except Exception:  # noqa: S110, BLE001
            continue
    _PHASE_8_REWRITE_ALLOWLIST_CACHE = allowlist
    return allowlist


# Backwards-compatible alias used by tests that previously read the module
# global directly. Resolved on first read.
class _AllowlistProxy:
    def __contains__(self, item: str) -> bool:
        return item in _get_phase_8_allowlist()

    def __len__(self) -> int:
        return len(_get_phase_8_allowlist())

    def __iter__(self):
        return iter(_get_phase_8_allowlist())

    def add(self, item: str) -> None:
        _get_phase_8_allowlist().add(item)


PHASE_8_REWRITE_ALLOWLIST = _AllowlistProxy()
"""Populated below at module load time with all current production agent_ids.
Removed per agent as Wave 1-4 rewrites promote."""


def _load_all_production_agent_paths() -> list[Path]:
    """Every YAML under cyrenza/agents/definitions/{vertical}/ — excludes
    _archetype_references and _system."""
    paths: list[Path] = []
    for vertical_dir in DEFINITIONS_ROOT.iterdir():
        if not vertical_dir.is_dir():
            continue
        if vertical_dir.name.startswith("_"):
            # _archetype_references + _system + _defaults + _archived all excluded
            # _system reviewers will be addressed in Phase 8 Wave 5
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


PROMOTED_AGENTS_FILE = (
    REPO_ROOT / "docs" / "architecture" / "phase_8_promoted_agents.json"
)


def _load_promoted_agents() -> set[str]:
    """Returns the set of agent_ids that have been promoted from the Phase-8
    rewrite. These are REMOVED from the rewrite allowlist + must pass all
    Tier-1 CI gates strictly."""
    if not PROMOTED_AGENTS_FILE.exists():
        return set()
    try:
        import json as _json
        with PROMOTED_AGENTS_FILE.open() as fh:
            data = _json.load(fh)
        return {
            entry.get("agent_id")
            for entry in (data.get("promoted_agents") or [])
            if entry.get("agent_id")
        }
    # rationale: tolerate file-format issues; promotion list is metadata
    except Exception:  # noqa: BLE001
        return set()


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
    collab_rules = spec.get("collaboration_rules") or []
    collab_blob = "\n".join(
        str(r) for r in collab_rules if isinstance(r, (str, int, float))
    ) if isinstance(collab_rules, list) else str(collab_rules)
    guardrail_corpus = (sys_prompt + "\n" + collab_blob).lower()
    missing_sentinels = [
        s for s in VERIFICATION_BEFORE_DENIAL_SENTINELS
        if s not in guardrail_corpus
    ]
    if missing_sentinels:
        failures.append(
            "verification-before-denial guardrail missing in system_prompt + "
            "collaboration_rules — required by docs/architecture/"
            "agent_authoring_spec.md (every agent MUST contain the "
            "VERIFICATION-BEFORE-DENIAL block + voice-calibration rule). "
            f"Missing sentinel phrase(s): {missing_sentinels}. The block "
            "must reference 'verification before denial', 'vault_search', "
            "and 'let me check' at minimum."
        )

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

    # persona
    persona = spec.get("persona") or {}
    yrs = persona.get("years_experience")
    if not isinstance(yrs, int) or not (
        YEARS_EXPERIENCE_MIN <= yrs <= YEARS_EXPERIENCE_MAX
    ):
        failures.append(
            f"persona.years_experience = {yrs}; must be "
            f"{YEARS_EXPERIENCE_MIN}-{YEARS_EXPERIENCE_MAX}"
        )
    creds = persona.get("credentials") or []
    if not isinstance(creds, list) or not (
        CREDENTIALS_MIN <= len(creds) <= CREDENTIALS_MAX
    ):
        failures.append(
            f"persona.credentials count {len(creds)} outside "
            f"{CREDENTIALS_MIN}-{CREDENTIALS_MAX}"
        )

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
    """Production-agent quality gate. Agents on the Phase-8 rewrite allowlist
    are exempted (current quality preserved during rewrite sprint). Agents
    removed from the allowlist (post-Wave-1 / 2 / 3 / 4 promotion) MUST pass
    strictly.
    """
    with yaml_path.open() as fh:
        data = yaml.safe_load(fh)
    agent_id = (data or {}).get("agent_id", yaml_path.stem)

    if agent_id in PHASE_8_REWRITE_ALLOWLIST:
        pytest.skip(
            f"agent_id={agent_id} is on Phase-8 rewrite allowlist "
            f"(awaiting Tier-1 rewrite). Will be removed from allowlist "
            f"upon Wave promotion."
        )

    failures = _validate_yaml_file(yaml_path, data)
    assert not failures, (
        f"\nProduction agent {agent_id} (rewritten, no longer on "
        f"allowlist) failed Tier-1 spec:\n  - " + "\n  - ".join(failures)
    )


# ---------------------------------------------------------------------------
# Sanity tests — meta
# ---------------------------------------------------------------------------


def test_at_least_one_reference_agent_exists() -> None:
    """Phase 8 cannot proceed without reference agents."""
    refs = _load_reference_agent_paths()
    assert len(refs) >= 4, (
        f"expected >= 4 reference agents (one per Legal archetype); "
        f"found {len(refs)}"
    )


def test_phase_8_allowlist_bootstrap_populated() -> None:
    """During Phase 8 rewrite sprint, allowlist should be non-empty (every
    production agent is on it until rewritten). When allowlist is empty,
    Phase 8 is complete."""
    all_production = _load_all_production_agent_paths()
    if all_production:
        # Bootstrap should have populated the allowlist
        assert len(PHASE_8_REWRITE_ALLOWLIST) > 0 or len(all_production) == 0
