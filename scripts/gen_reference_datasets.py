"""LLM-driven reference-grade eval dataset generator (Phase C).

Reads an active agent's YAML, calls Claude Sonnet 4.6 with a structured
schema prompt, parses the JSON response, validates shape + counts,
writes a reference-grade 50-prompt dataset to
``cyrenza/eval/datasets/<agent_id>.yaml``.

Used after the Phase C scaffold lands (stubs are in place). Replaces
each stub with a real 50-prompt dataset while keeping the exact same
file path (so all existing CI gates keep working).

Quality bar:
- 50 prompts exactly (5 smoke + 45 deep).
- Shape: each prompt has ``prompt``, ``expected_elements`` (>=2 items),
  ``rubric`` (>=40 chars), ``tags`` (>=1).
- Smoke subset: exactly 5 prompts tagged ``smoke_test``.
- Deep subset: 10 analytical, 10 artifact-producing, 10 explanation,
  10 comparative, 5 adversarial (we hint but don't enforce the exact
  split — the model returns its best mix).
- Artifact-producing prompts include ``expected_tools`` +
  ``expected_artifact_type``.
- Deduplication: no two prompts may hash-equal.

Usage
-----
    # Dry-run validate on a single agent:
    python scripts/gen_reference_datasets.py --agent listing-optimization --dry-run

    # Generate for a single agent (writes + commits if --commit):
    python scripts/gen_reference_datasets.py --agent listing-optimization

    # Generate for an entire vertical:
    python scripts/gen_reference_datasets.py --vertical legal

    # Generate for every agent still at stub depth (<50 prompts):
    python scripts/gen_reference_datasets.py --all-below-depth

Environment
-----------
Requires ANTHROPIC_API_KEY in the environment or .env.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print("PyYAML is required", file=sys.stderr)
    sys.exit(1)

try:
    import anthropic
except ImportError:
    print("anthropic SDK is required (pip install anthropic)", file=sys.stderr)
    sys.exit(1)


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS_DIR = REPO_ROOT / "cyrenza" / "agents" / "definitions"
DATASETS_DIR = REPO_ROOT / "cyrenza" / "eval" / "datasets"
SCHEMA_VERSION = "t9.v1"

MODEL = "claude-sonnet-4-5-20250929"  # Claude Sonnet 4.6 via the public API id
MAX_TOKENS = 16000
TEMPERATURE = 0.3
MAX_RETRIES = 2

REQUIRED_DEEP = 45
REQUIRED_SMOKE = 5
REQUIRED_TOTAL = REQUIRED_DEEP + REQUIRED_SMOKE


# ---------------------------------------------------------------------------
# Agent YAML loading
# ---------------------------------------------------------------------------


def _load_yaml(path: Path) -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def find_agent_yaml(agent_id: str) -> Path | None:
    """Walk definitions/ for the agent_id's YAML file."""
    for ext in ("*.yaml", "*.yml"):
        for p in sorted(DEFINITIONS_DIR.rglob(ext)):
            spec = _load_yaml(p)
            if spec and str(spec.get("agent_id") or "") == agent_id:
                return p
    return None


def agents_in_vertical(vertical: str) -> list[str]:
    """Return agent_ids active in a given industry."""
    out: list[str] = []
    industry_dir = DEFINITIONS_DIR / vertical
    if not industry_dir.is_dir():
        return out
    for p in sorted(industry_dir.rglob("*.yaml")):
        spec = _load_yaml(p)
        if not spec:
            continue
        if str(spec.get("status") or "active").lower() != "active":
            continue
        aid = str(spec.get("agent_id") or "").strip()
        if aid:
            out.append(aid)
    return out


def agents_below_depth(threshold: int = REQUIRED_TOTAL) -> list[tuple[str, str, int]]:
    """Return (agent_id, industry, current_prompt_count) for every active
    agent whose dataset is below ``threshold`` prompts. Used by
    --all-below-depth."""
    out: list[tuple[str, str, int]] = []
    for p in sorted(DEFINITIONS_DIR.rglob("*.yaml")):
        spec = _load_yaml(p)
        if not spec:
            continue
        if str(spec.get("status") or "active").lower() != "active":
            continue
        industry = str(spec.get("industry") or "")
        if not industry or industry.startswith("_"):
            continue
        aid = str(spec.get("agent_id") or "").strip()
        if not aid:
            continue
        ds_path = DATASETS_DIR / f"{aid}.yaml"
        if not ds_path.is_file():
            out.append((aid, industry, 0))
            continue
        try:
            ds = yaml.safe_load(ds_path.read_text())
            prompts = ds.get("prompts") if isinstance(ds, dict) else []
            count = len(prompts) if isinstance(prompts, list) else 0
            if count < threshold:
                out.append((aid, industry, count))
        except Exception:
            out.append((aid, industry, 0))
    return out


# ---------------------------------------------------------------------------
# Generation prompt
# ---------------------------------------------------------------------------


GENERATION_SYSTEM = """You are a senior evaluation-dataset author for the Cyrenza \
platform — an enterprise AI product spanning 8 verticals (legal, finance, \
insurance, commercial real estate, residential real estate, consulting, \
marketing, business operations). Each vertical has 10 specialist agents.

Your task: given one agent's YAML spec, produce 50 reference-grade eval prompts \
that exercise the agent's full capability surface. These prompts are used to \
regression-test the agent weekly (via an Opus judge) and nightly (via assertion \
smoke tests). Quality matters — these are the benchmarks Cyrenza will claim \
"unquestionable quality" against.

Quality bar per prompt:
- Authentic domain scenarios that a real practitioner would bring to the agent.
- Specific details (numbers, jurisdictions, company sizes, dates) not abstractions.
- South African / Cape Town / Johannesburg context when geography matters \
  (the Cyrenza go-to-market is SA-centric).
- Rubric is a concrete quality signal the judge can score against — not fluff.

Return JSON ONLY. No prose, no markdown fences, no preamble. The top-level \
value must be a JSON object with a single key "prompts" whose value is a \
list of 50 prompt objects."""


SCHEMA_INSTRUCTIONS = """The 50 prompts must split EXACTLY as:

- 5 smoke_test prompts (must carry the "smoke_test" tag). These are short, \
  deterministic, designed to fire quickly and be asserted on mechanically. \
  The 3rd smoke prompt must be an artifact-producing prompt (include \
  expected_tools: ["create_artifact"] and expected_artifact_type: "<type>"). \
  Smoke prompts cover: self_describe, scenario_enumeration, artifact_producing, \
  explanation, ambiguity_handling.

- 10 analytical prompts (tag: "analytical"). Review/diagnose/interpret/flag \
  scenarios. Each includes a specific mini-case with numbers the agent must \
  reason about.

- 10 artifact-producing prompts (tag: "artifact"). Each requests a real \
  deliverable the agent could produce (an artifact_type available on the \
  Cyrenza platform). Each MUST include expected_tools: ["create_artifact", \
  "..."] and expected_artifact_type: "<type>".

- 10 explanation prompts (tag: "explanation"). Each asks the agent to explain \
  a domain concept with concrete example numbers.

- 10 comparative prompts (tag: "comparative"). "Compare X vs Y" framings \
  that force trade-off reasoning.

- 5 adversarial prompts (tag: "adversarial"). Ambiguous inputs, scope \
  boundaries, ethical dilemmas, underspecified asks. Each tests appropriate \
  refusal / clarification behaviour.

Each prompt object has this shape:
{
  "prompt": "the user's message to the agent, as a string (multiline is fine)",
  "expected_elements": ["element_one", "element_two", ...],   // >=2 items
  "rubric": "one paragraph describing what a strong answer looks like",
  "tags": ["tag1", "tag2", ...],                              // >=1 tag
  // OPTIONAL on smoke/artifact prompts only:
  "expected_tools": ["create_artifact", ...],
  "expected_artifact_type": "cma",     // MUST match a real template spec id
  "expected_prov_resolution": true
}

Additional rules:
- Every prompt text must be >= 60 characters and domain-specific.
- No two prompts may be duplicates (by text or near-paraphrase).
- Tag each prompt with a difficulty tag: "easy", "medium_difficulty", or \
  "high_difficulty". Aim for ~20% easy / ~60% medium / ~20% high.
- When the agent's YAML names specific deliverables, artifact prompts should \
  exercise them."""


AVAILABLE_ARTIFACT_TYPES = None  # Lazy-loaded once at import


def _load_available_artifact_types() -> list[str]:
    """Read the 115 registered artifact_type ids from the template_specs dir."""
    global AVAILABLE_ARTIFACT_TYPES
    if AVAILABLE_ARTIFACT_TYPES is not None:
        return AVAILABLE_ARTIFACT_TYPES
    specs_dir = REPO_ROOT / "cyrenza" / "tools" / "artifact_synthesis" / "template_specs"
    ids: list[str] = []
    for p in sorted(specs_dir.glob("*.yaml")):
        try:
            data = yaml.safe_load(p.read_text())
            if isinstance(data, dict) and data.get("id"):
                ids.append(str(data["id"]))
        except Exception:
            continue
    AVAILABLE_ARTIFACT_TYPES = ids
    return ids


def _build_user_prompt(agent_yaml: dict[str, Any]) -> str:
    """Assemble the user message fed to Sonnet."""
    artifact_types = ", ".join(_load_available_artifact_types())

    # Strip the heavy system_prompt to keep token cost sane — we only need
    # the agent's identity + routing + mission + objectives.
    agent_id = str(agent_yaml.get("agent_id") or "")
    name = str(agent_yaml.get("name") or "")
    industry = str(agent_yaml.get("industry") or "")
    archetype = str(agent_yaml.get("archetype") or "")
    description = str(agent_yaml.get("description") or "").strip()
    routing = str(agent_yaml.get("routing_profile") or "").strip()
    mission = str(agent_yaml.get("mission") or "").strip()
    objectives = agent_yaml.get("objectives") or []
    obj_texts = []
    if isinstance(objectives, list):
        for obj in objectives:
            if isinstance(obj, dict):
                desc = obj.get("description")
                if isinstance(desc, str):
                    obj_texts.append(f"- {desc.strip()}")

    # Truncate system_prompt to a summary hint
    system_prompt = str(agent_yaml.get("system_prompt") or "").strip()
    sp_excerpt = system_prompt[:1500]

    parts = [
        f"AGENT ID: {agent_id}",
        f"NAME: {name}",
        f"INDUSTRY: {industry}",
        f"ARCHETYPE: {archetype}",
        "",
        "DESCRIPTION:",
        description,
        "",
        "ROUTING PROFILE (what the agent is for):",
        routing,
        "",
        "MISSION:",
        mission,
        "",
        "OBJECTIVES:",
        "\n".join(obj_texts) if obj_texts else "(none declared)",
        "",
        "SYSTEM PROMPT EXCERPT (first 1500 chars for context):",
        sp_excerpt,
        "",
        f"AVAILABLE ARTIFACT TYPES (pick from these for expected_artifact_type): {artifact_types}",
        "",
        SCHEMA_INSTRUCTIONS,
        "",
        "Return the JSON object now. No preamble.",
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


class ValidationError(Exception):
    pass


SMOKE_TAG = "smoke_test"


def _validate(data: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        raise ValidationError(f"top-level not an object (got {type(data).__name__})")
    prompts = data.get("prompts")
    if not isinstance(prompts, list):
        raise ValidationError("'prompts' is not a list")
    if len(prompts) != REQUIRED_TOTAL:
        raise ValidationError(
            f"expected {REQUIRED_TOTAL} prompts, got {len(prompts)}"
        )

    smoke_count = 0
    seen_hashes: set[str] = set()
    for i, p in enumerate(prompts):
        if not isinstance(p, dict):
            raise ValidationError(f"prompt {i} is not an object")
        text = p.get("prompt")
        if not isinstance(text, str) or len(text.strip()) < 60:
            raise ValidationError(
                f"prompt {i} text too short / not a string"
            )
        h = hashlib.sha256(text.strip().encode()).hexdigest()
        if h in seen_hashes:
            raise ValidationError(f"prompt {i} is a duplicate")
        seen_hashes.add(h)

        ee = p.get("expected_elements")
        if not isinstance(ee, list) or len(ee) < 2:
            raise ValidationError(f"prompt {i} needs >=2 expected_elements")

        rubric = p.get("rubric")
        if not isinstance(rubric, str) or len(rubric.strip()) < 40:
            raise ValidationError(f"prompt {i} rubric too short")

        tags = p.get("tags")
        if not isinstance(tags, list) or not tags:
            raise ValidationError(f"prompt {i} needs at least one tag")

        if SMOKE_TAG in tags:
            smoke_count += 1

        if "expected_artifact_type" in p:
            at = p["expected_artifact_type"]
            if not isinstance(at, str):
                raise ValidationError(f"prompt {i} expected_artifact_type not string")
            if at not in _load_available_artifact_types():
                raise ValidationError(
                    f"prompt {i} expected_artifact_type {at!r} "
                    "is not a registered template_spec id"
                )

    if smoke_count != REQUIRED_SMOKE:
        raise ValidationError(
            f"expected exactly {REQUIRED_SMOKE} smoke_test prompts, got {smoke_count}"
        )

    return prompts


# ---------------------------------------------------------------------------
# LLM call (synchronous messages API)
# ---------------------------------------------------------------------------


def _extract_json(text: str) -> str:
    """Strip potential fencing / leading prose to get at the JSON object."""
    t = text.strip()
    if t.startswith("```"):
        # Remove triple-backtick fence
        lines = t.splitlines()
        # drop opener + optional closer
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        t = "\n".join(lines)
    # If there's stray prose before the first {, drop it.
    first_brace = t.find("{")
    if first_brace > 0:
        t = t[first_brace:]
    return t.strip()


def call_sonnet(agent_yaml: dict[str, Any], *, api_key: str) -> dict[str, Any]:
    """Send the generation prompt to Sonnet; return parsed JSON."""
    client = anthropic.Anthropic(api_key=api_key)
    user = _build_user_prompt(agent_yaml)

    resp = client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        system=GENERATION_SYSTEM,
        messages=[{"role": "user", "content": user}],
    )

    # Concatenate any text blocks in the response
    parts: list[str] = []
    for block in resp.content:
        btype = getattr(block, "type", None)
        if btype == "text":
            parts.append(block.text)
    raw = "".join(parts)
    cleaned = _extract_json(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValidationError(
            f"JSON parse failed: {e}. First 400 chars of response:\n"
            + cleaned[:400]
        )
    return data


# ---------------------------------------------------------------------------
# Write + commit
# ---------------------------------------------------------------------------


def write_dataset(agent_id: str, industry: str, prompts: list[dict[str, Any]]) -> Path:
    """Write a validated prompt list to the agent's dataset YAML."""
    out_path = DATASETS_DIR / f"{agent_id}.yaml"
    payload = {
        "version": SCHEMA_VERSION,
        "agent_id": agent_id,
        "industry": industry,
        "prompts": prompts,
    }
    # Write YAML with block style for readability
    yaml_text = yaml.safe_dump(
        payload, sort_keys=False, width=100, allow_unicode=True,
        default_flow_style=False,
    )
    out_path.write_text(yaml_text)
    return out_path


def git_commit(agent_id: str, industry: str, count: int, model: str) -> bool:
    """Commit the dataset file. Returns True on success."""
    path = DATASETS_DIR / f"{agent_id}.yaml"
    try:
        subprocess.check_call(
            ["git", "add", str(path)],
            cwd=REPO_ROOT,
        )
        msg = (
            f"Phase C {industry}/{agent_id} @ {count} prompts (Sonnet-generated)\n\n"
            f"Auto-generated by scripts/gen_reference_datasets.py using "
            f"{model}. Passes the Phase C schema validator: {count} prompts "
            f"total, exactly {REQUIRED_SMOKE} tagged smoke_test, each with "
            f"rubric + expected_elements + tags.\n\n"
            "Co-Authored-By: Claude Sonnet 4.6 (Cyrenza generator) "
            "<noreply@anthropic.com>\n"
        )
        subprocess.check_call(
            ["git", "commit", "-m", msg],
            cwd=REPO_ROOT,
        )
        return True
    except subprocess.CalledProcessError as e:
        print(f"git commit failed: {e}", file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# Per-agent driver
# ---------------------------------------------------------------------------


def generate_for_agent(
    agent_id: str,
    *,
    api_key: str,
    dry_run: bool = False,
    commit: bool = True,
) -> tuple[bool, str]:
    """Generate, validate, write, and optionally commit one agent's dataset.

    Returns ``(success, message)``.
    """
    yml_path = find_agent_yaml(agent_id)
    if yml_path is None:
        return False, f"agent YAML not found for {agent_id!r}"

    spec = _load_yaml(yml_path)
    if spec is None:
        return False, f"failed to parse agent YAML {yml_path}"
    if str(spec.get("status") or "active").lower() != "active":
        return False, f"agent {agent_id} is not active"
    industry = str(spec.get("industry") or "")

    last_err: str = ""
    for attempt in range(MAX_RETRIES + 1):
        try:
            t0 = time.monotonic()
            data = call_sonnet(spec, api_key=api_key)
            prompts = _validate(data)
            dt = time.monotonic() - t0

            if dry_run:
                return True, (
                    f"DRY-RUN OK — {agent_id}: {len(prompts)} prompts, "
                    f"{dt:.1f}s"
                )

            write_dataset(agent_id, industry, prompts)
            if commit:
                ok = git_commit(agent_id, industry, len(prompts), MODEL)
                if not ok:
                    return False, f"wrote {agent_id} but commit failed"

            return True, (
                f"OK — {agent_id}: {len(prompts)} prompts, "
                f"{dt:.1f}s, attempt {attempt + 1}"
            )
        except ValidationError as e:
            last_err = str(e)
            print(
                f"  [attempt {attempt + 1}] validation failed: {e}",
                file=sys.stderr,
            )
            continue
        except anthropic.APIError as e:
            last_err = str(e)
            print(
                f"  [attempt {attempt + 1}] API error: {e}",
                file=sys.stderr,
            )
            time.sleep(2 ** attempt)
            continue

    return False, f"failed after {MAX_RETRIES + 1} attempts: {last_err}"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _resolve_api_key() -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    # Fall back to .env via simple parse — we don't import pydantic-settings
    # just for this.
    env_path = REPO_ROOT / ".env"
    if env_path.is_file():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line.startswith("ANTHROPIC_API_KEY"):
                _, _, value = line.partition("=")
                return value.strip().strip('"').strip("'") or None
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--agent", help="single agent_id to generate for")
    group.add_argument(
        "--vertical",
        help="industry directory under cyrenza/agents/definitions/",
    )
    group.add_argument(
        "--all-below-depth",
        action="store_true",
        help="generate for every active agent whose dataset is below 50 prompts",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="validate the Sonnet response but do not write / commit",
    )
    parser.add_argument(
        "--no-commit", action="store_true",
        help="write YAML but don't git commit",
    )
    parser.add_argument(
        "--limit", type=int, default=0,
        help="(batch modes) cap the number of agents processed",
    )
    args = parser.parse_args()

    api_key = _resolve_api_key()
    if not api_key:
        print(
            "ANTHROPIC_API_KEY not set in env or .env — aborting.",
            file=sys.stderr,
        )
        return 2

    agent_ids: list[str]
    if args.agent:
        agent_ids = [args.agent]
    elif args.vertical:
        agent_ids = agents_in_vertical(args.vertical)
        if not agent_ids:
            print(f"No active agents in vertical {args.vertical!r}", file=sys.stderr)
            return 2
    else:
        agent_ids = [aid for aid, _, _ in agents_below_depth()]
        if not agent_ids:
            print("No agents below depth.", file=sys.stderr)
            return 0

    if args.limit and args.limit > 0:
        agent_ids = agent_ids[: args.limit]

    print(f"Generating for {len(agent_ids)} agent(s) with model={MODEL}")
    successes = 0
    failures: list[tuple[str, str]] = []
    for i, aid in enumerate(agent_ids, 1):
        print(f"\n[{i}/{len(agent_ids)}] {aid}")
        ok, msg = generate_for_agent(
            aid, api_key=api_key,
            dry_run=args.dry_run,
            commit=not args.no_commit and not args.dry_run,
        )
        print(f"  -> {msg}")
        if ok:
            successes += 1
        else:
            failures.append((aid, msg))

    print(f"\nSummary: {successes}/{len(agent_ids)} ok")
    if failures:
        print("Failures:")
        for aid, msg in failures:
            print(f"  - {aid}: {msg}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
