"""Gate 3 — Discipline.

Scans every agent's YAML — ``system_prompt``, ``few_shot_examples``,
``narration_templates`` — for forbidden patterns that, if present in
the prompt, will leak into model output:

* emojis (CLAUDE.md rule, baked into voice block)
* decoration markers (``[CONFIDENCE:...]``, ``[ESTIMATE]``,
  ``[UNVERIFIED]``, ``[VERIFY]``, ``[SPECIALIST REVIEW]``) — server
  strips these anyway, but they shouldn't be in the prompt
* tool-narration verbs in few_shot responses (``Let me search``,
  ``I'll check``, ``Retrieving the file``) — Phase H.8 contract is
  no prose narration; if the few-shot models it, the agent learns it
* continuity openers (``Picking up where we left off``, ``Continuing
  from last time``) in few_shot responses — VOICE rule forbids them
* duplicate "Flags:" lines in few_shot responses — the prompt should
  model the rule (emit Flags once), not the violation
* tool-failure narration patterns in few_shot responses — same
  reasoning

This is a CHEAP gate (regex scan over YAML). The EXPENSIVE version
(actually run prompts, scan model output) lives in the golden-prompt
gate (week 2). Together they cover:

  prompt-level discipline → caught here, week 1
  runtime-level discipline → caught in golden-prompt, week 2 + the
                             ``LiveTextGuard`` + surgery at runtime
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml


_DEFINITIONS_PATH = (
    Path(__file__).parent.parent.parent / "cyrenza" / "agents" / "definitions"
)
_SKIP_DIRS = {"_archetype_references", "_archive_history", "_archived", "_defaults"}


# Emojis — pictographs, symbols, emoticons. Regex covers BMP +
# supplementary planes. Allows common punctuation + currency.
_EMOJI_RE = re.compile(
    r"["
    r"\U0001F300-\U0001F5FF"  # symbols & pictographs
    r"\U0001F600-\U0001F64F"  # emoticons
    r"\U0001F680-\U0001F6FF"  # transport & map
    r"\U0001F700-\U0001F77F"  # alchemical
    r"\U0001F780-\U0001F7FF"  # geometric shapes ext
    r"\U0001F800-\U0001F8FF"  # supplemental arrows
    r"\U0001F900-\U0001F9FF"  # supplemental symbols
    r"\U0001FA00-\U0001FA6F"  # chess symbols
    r"\U0001FA70-\U0001FAFF"  # symbols & pictographs ext-A
    r"\U00002702-\U000027B0"  # dingbats
    r"\U000024C2-\U0001F251"  # enclosed chars
    r"]"
)


_DECORATION_MARKER_RE = re.compile(
    r"\[(?:CONFIDENCE|ESTIMATE|UNVERIFIED|VERIFY|SPECIALIST\s*REVIEW)"
    r"(?:\s*:\s*[^\]\n]+)?\]",
    re.IGNORECASE,
)


_TOOL_NARRATION_RE = re.compile(
    r"(?:^|\n)\s*"
    r"(?:Let me\s+|I[' ]?ll\s+|I[' ]?m going to\s+|I[' ]?m about to\s+|"
    r"Going to\s+|We[' ]?ll\s+|We will\s+|Let[' ]s\s+)?"
    r"(?:search(?:ing)?|check(?:ing)?|look(?:ing)?(?:\s+at|\s+up|\s+into)?|"
    r"review(?:ing)?|retriev(?:e|ing)|pull(?:ing)?|fetch(?:ing)?|"
    r"read(?:ing)?|locat(?:e|ing)|query(?:ing)?|consult(?:ing)?)\s+"
    r"(?:the\s+)?(?:vault|folder|files?|firm|matter|library|knowledge\s+base)",
    re.IGNORECASE,
)


_CONTINUITY_OPENER_RE = re.compile(
    r"(?:^|\n)\s*(?:"
    r"Picking up\b[^.\n]{0,120}|"
    r"Continuing\s+from\b[^.\n]{0,120}|"
    r"As\s+(?:we|I)\s+(?:discussed|noted|mentioned)\s+(?:earlier|previously|last\s+time)\b|"
    r"Where\s+we\s+left\s+(?:off|this)\b"
    r")",
    re.IGNORECASE,
)


_FLAGS_LINE_RE = re.compile(
    r"(?:^|\n)\s*Flags\s*:[^\n]*",
    re.IGNORECASE,
)


_TOOL_FAILURE_NARRATION_RE = re.compile(
    r"(?:^|\n)\s*"
    r"(?:"
    r"The\s+(?:DOCX|PDF|XLSX|PPTX|artifact|export|tool|generation)\s+"
    r"(?:failed|rejected|errored|crashed)"
    r"|"
    r"I\s+attempted\s+the\s+(?:generation|export|render(?:ing)?|tool\s+call|artifact)"
    r")",
    re.IGNORECASE,
)


def _iter_agent_specs():
    """Yield ``(yaml_path, agent_id, spec)`` for every production
    YAML. Skips authoring + archive directories the runtime registry
    skips."""
    for path in sorted(_DEFINITIONS_PATH.rglob("*.yaml")):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        try:
            spec = yaml.safe_load(path.read_text())
        except Exception:
            continue
        if not isinstance(spec, dict):
            continue
        agent_id = spec.get("agent_id") or path.stem
        yield path, agent_id, spec


def _collect_prompt_corpus(spec: dict) -> dict[str, str]:
    """Return a dict of ``{section_name: text}`` for every field in
    the spec that gets concatenated into the final system prompt or
    that the model copies into its output. These are the surfaces
    where forbidden patterns matter.
    """
    out: dict[str, str] = {}
    if isinstance(spec.get("system_prompt"), str):
        out["system_prompt"] = spec["system_prompt"]
    if isinstance(spec.get("tool_usage_guidance"), str):
        out["tool_usage_guidance"] = spec["tool_usage_guidance"]
    # Few-shot examples — concatenate response text, which is what
    # the model imitates. The user-text part of an example is just
    # the input scaffold; the response is the modeled output.
    examples = spec.get("few_shot_examples") or []
    if isinstance(examples, list):
        for i, ex in enumerate(examples):
            if not isinstance(ex, dict):
                continue
            response = ex.get("response") or ex.get("assistant") or ""
            if isinstance(response, str) and response.strip():
                out[f"few_shot[{i}].response"] = response
    return out


def test_no_emojis_in_agent_yaml():
    """CLAUDE.md hard rule: never emojis in agent output. Modeling
    them in the system_prompt or few_shot responses primes the
    model to emit them.
    """
    failures: list[str] = []
    for path, agent_id, spec in _iter_agent_specs():
        for section, text in _collect_prompt_corpus(spec).items():
            m = _EMOJI_RE.search(text)
            if m:
                ctx = text[max(0, m.start() - 20): m.end() + 20].replace("\n", " ")
                failures.append(
                    f"{agent_id} :: {section} — emoji {m.group()!r} found "
                    f"(context: ...{ctx}...)"
                )
    assert not failures, (
        "Agents with emojis in YAML prompts (violates CLAUDE.md):\n  - "
        + "\n  - ".join(failures[:40])
    )


def test_no_decoration_markers_in_agent_yaml():
    """``[CONFIDENCE:high:...]``, ``[ESTIMATE]``, ``[VERIFY]``, etc.
    are stripped at runtime by ``decoration_marker_strip``, but
    they shouldn't appear in the system prompt or few-shot
    responses — that just trains the model to emit them.

    Exception: ``system-reviewer-*`` agents legitimately quote these
    markers in their instructions (their JOB is to recognize them
    in the agents they review). Reviewers are allowlisted from this
    check; the production agents they review still get the gate.
    """
    failures: list[str] = []
    for path, agent_id, spec in _iter_agent_specs():
        # Reviewers QUOTE the markers as recognition targets — that's
        # not modeling the violation, it's the recognition rule.
        if agent_id.startswith("system-reviewer"):
            continue
        for section, text in _collect_prompt_corpus(spec).items():
            m = _DECORATION_MARKER_RE.search(text)
            if m:
                failures.append(
                    f"{agent_id} :: {section} — decoration marker "
                    f"{m.group()!r} found"
                )
    assert not failures, (
        "Agents with decoration markers in YAML (server strips at runtime, "
        "but YAML should model the rule not the violation):\n  - "
        + "\n  - ".join(failures[:40])
    )


def test_no_tool_narration_in_few_shot_responses():
    """``Let me search the vault…``, ``I'll check the folder…`` —
    Phase H.8 contract is "chips narrate the action, prose carries
    the result." If the few-shot RESPONSE field demonstrates the
    narration pattern, the model learns to emit it.

    Important: this checks few_shot RESPONSES, not the system
    prompt itself (which legitimately tells the model NOT to
    narrate — that's the right place for the rule).
    """
    failures: list[str] = []
    for path, agent_id, spec in _iter_agent_specs():
        for section, text in _collect_prompt_corpus(spec).items():
            if not section.startswith("few_shot["):
                continue
            m = _TOOL_NARRATION_RE.search(text)
            if m:
                snippet = m.group().strip()[:80]
                failures.append(
                    f"{agent_id} :: {section} — tool-narration phrase "
                    f"{snippet!r}"
                )
    assert not failures, (
        "Few-shot responses with tool-narration prose (trains model "
        "to violate Phase H.8 chip contract):\n  - "
        + "\n  - ".join(failures[:40])
    )


def test_no_continuity_opener_in_few_shot_responses():
    """``Picking up where we left off…``, ``Continuing from last
    time…`` — VOICE rule forbids these openers. If a few-shot
    models them, the model imitates them.
    """
    failures: list[str] = []
    for path, agent_id, spec in _iter_agent_specs():
        for section, text in _collect_prompt_corpus(spec).items():
            if not section.startswith("few_shot["):
                continue
            m = _CONTINUITY_OPENER_RE.search(text)
            if m:
                failures.append(
                    f"{agent_id} :: {section} — continuity opener "
                    f"{m.group().strip()[:60]!r}"
                )
    assert not failures, (
        "Few-shot responses with continuity openers (violates VOICE "
        "rule):\n  - " + "\n  - ".join(failures[:40])
    )


def test_no_duplicate_flags_in_few_shot_responses():
    """VOICE rule: emit ``Flags:`` exactly once. If a few-shot
    response models two ``Flags:`` lines, the agent learns the bug
    that LiveTextGuard + surgery has to clean up at runtime.
    """
    failures: list[str] = []
    for path, agent_id, spec in _iter_agent_specs():
        for section, text in _collect_prompt_corpus(spec).items():
            if not section.startswith("few_shot["):
                continue
            count = len(_FLAGS_LINE_RE.findall(text))
            if count > 1:
                failures.append(
                    f"{agent_id} :: {section} — {count} 'Flags:' lines "
                    f"(must be ≤1)"
                )
    assert not failures, (
        "Few-shot responses with duplicate Flags: lines (VOICE rule "
        "violation; models the bug):\n  - " + "\n  - ".join(failures[:40])
    )


def test_no_tool_failure_narration_in_few_shot_responses():
    """``The DOCX failed because…``, ``I attempted the generation
    step, but…`` — tool failures belong on the chip channel, not
    in prose. If a few-shot models the narration, the agent
    learns it.
    """
    failures: list[str] = []
    for path, agent_id, spec in _iter_agent_specs():
        for section, text in _collect_prompt_corpus(spec).items():
            if not section.startswith("few_shot["):
                continue
            m = _TOOL_FAILURE_NARRATION_RE.search(text)
            if m:
                failures.append(
                    f"{agent_id} :: {section} — tool-failure narration "
                    f"{m.group().strip()[:80]!r}"
                )
    assert not failures, (
        "Few-shot responses with tool-failure narration (half-talking "
        "violation):\n  - " + "\n  - ".join(failures[:40])
    )
