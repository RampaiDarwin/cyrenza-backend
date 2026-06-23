"""LLM invocation for artifact synthesis.

Wraps the existing provider stream() interface to produce a single
non-streaming completion (we collect text_delta events, concatenate, then
parse the fenced JSON).

Design:
  * Uses the EXPERT tier by default — artifacts are high stakes and we
    accept higher cost for better structure and depth. Configurable via
    settings.artifact_synthesis_model if an operator wants to override.
  * Falls back through the standard provider chain on failure. Synthesis
    is expensive — a transient Opus outage should not blow up the pipeline.
  * Parses the fenced JSON tolerantly: strips surrounding prose, handles
    escaped newlines in `body` fields, and surfaces parse errors as
    SynthesizerError so the engine can retry.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import structlog

from cyrenza.config import get_settings
from cyrenza.llm.providers import (
    BlockDelta,
    MessageEnd,
    get_provider,
)
from cyrenza.llm.registry import (
    get_fallback_models,
    get_model,
    live_equivalent_model,
    resolve_model,
)
from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    SynthesisResult,
    SynthesizedSection,
)

logger = structlog.get_logger(__name__)


class SynthesizerError(RuntimeError):
    """Raised when synthesis cannot produce a usable structured result."""


@dataclass
class _LLMResponse:
    raw_text: str
    model_used: str
    input_tokens: int
    output_tokens: int
    latency_ms: float


async def synthesize(
    spec: ArtifactSpec,
    system_prompt: str,
    messages: list[dict[str, Any]],
    *,
    max_output_tokens: int | None = None,
    model_override: str | None = None,
) -> SynthesisResult:
    """Run the synthesis LLM call and parse the JSON output.

    Raises SynthesizerError if the LLM completely fails or returns unparseable
    output (after exhausting fallbacks).

    ``model_override`` lets the engine force a specific model (e.g. an
    escalated tier on retry). ``None`` falls back to the configured
    ``settings.artifact_synthesis_model``.
    """
    settings = get_settings()
    # Phase D4 — model-tier discipline: synthesis runs at the "expert"
    # tier by default. Resolve through the registry so concrete model
    # IDs do not get hard-coded in this file.
    primary_id = (
        model_override
        or settings.artifact_synthesis_model
        or resolve_model("expert").model_id
    )
    primary = get_model(primary_id)
    fallbacks = get_fallback_models(primary.provider)
    # Apply the call-time redirect the same way the chat pipeline does inside
    # stream_with_fallback: dead-provider ids -> live equivalent, or (when a
    # local_model is configured) ALL ids -> the local Ollama / OpenAI-compatible
    # model. Without this, synthesis asks the endpoint for a dead/unknown id
    # (e.g. gpt-5.4) and 404s. Dedupe by model_id so a collapsed local override
    # doesn't retry the same model three times.
    _seen: set[str] = set()
    models_to_try = []
    for _m in [primary] + fallbacks:
        _live = live_equivalent_model(_m)
        if _live.model_id not in _seen:
            _seen.add(_live.model_id)
            models_to_try.append(_live)

    out_cap = max_output_tokens or settings.artifact_synthesis_max_tokens
    # Ensure we never ask for more than the model supports.
    errors: list[str] = []
    last_raw: str = ""
    last_model: str = ""
    last_usage_in = 0
    last_usage_out = 0
    last_latency = 0.0

    for model in models_to_try:
      for parse_attempt in range(2):
        try:
            response = await _complete_once(
                model=model,
                system_prompt=system_prompt,
                messages=messages,
                max_tokens=min(out_cap, model.max_output_tokens),
            )
            last_raw = response.raw_text
            last_model = response.model_used
            last_usage_in = response.input_tokens
            last_usage_out = response.output_tokens
            last_latency = response.latency_ms

            parsed = _parse_synthesis_json(response.raw_text)
            sections = _to_sections(parsed)
            title = parsed.get("title") or spec.title

            # Self-healing section completion (2026-06-10): capacity-limited
            # models (free-tier Gemini Flash, local Ollama) truncate long
            # multi-section documents mid-output — the salvage parser keeps
            # the completed sections, but required sections are simply absent.
            # When that happens, ask the SAME model for ONLY the missing
            # required sections in follow-up passes and merge. Default-on, no
            # flag: it only activates when sections are actually missing, so
            # capable one-shot models are unaffected. Best-effort — any
            # failure ships the first-pass draft (never-fail-artifact).
            extra_in = extra_out = 0
            extra_lat = 0.0
            try:
                sections, extra_in, extra_out, extra_lat = (
                    await _complete_missing_sections(
                        spec=spec,
                        model=model,
                        system_prompt=system_prompt,
                        messages=messages,
                        title=title,
                        sections=sections,
                        out_cap=out_cap,
                    )
                )
            # rationale: section self-completion is best-effort; any failure ships the first-pass draft
            except Exception:
                pass

            return SynthesisResult(
                title=title,
                sections=sections,
                model_used=response.model_used,
                input_tokens=response.input_tokens + extra_in,
                output_tokens=response.output_tokens + extra_out,
                latency_ms=response.latency_ms + extra_lat,
                quality_score=0.0,  # populated by quality gate downstream
            )
        except SynthesizerError as e:
            # Parse error — usually a transient mid-stream truncation on
            # capacity-limited models (free-tier / local): the stream cuts
            # before even one section completes, so salvage has nothing.
            # Truncation is stochastic → ONE same-model retry; a repeat
            # failure is treated as the structural parse error it then is.
            if parse_attempt == 0:
                logger.warning(
                    "artifact_synthesis_parse_retry_same_model",
                    model=model.model_id,
                    error=str(e),
                    raw_len=len(last_raw),
                )
                continue
            errors.append(f"{model.model_id}: parse error: {e}")
            logger.warning(
                "artifact_synthesis_parse_error",
                model=model.model_id,
                error=str(e),
                raw_preview=last_raw[:400],
            )
            raise SynthesizerError(
                f"Failed to parse synthesis output from {model.model_id}: {e}"
            ) from e
        # rationale: synthesis model dispatch guard; tier-escalation retry drives recovery
        except Exception as e:
            errors.append(f"{model.model_id}: {type(e).__name__}: {e}")
            logger.warning(
                "artifact_synthesis_provider_failed",
                model=model.model_id,
                provider=model.provider,
                error=str(e),
            )
            break  # provider-level failure — move to the next model
      else:
        continue

    raise SynthesizerError(
        f"All synthesis providers failed. Last error chain: {'; '.join(errors)}"
    )


async def _complete_once(
    *,
    model,
    system_prompt: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
) -> _LLMResponse:
    """Single non-streaming completion. Consumes the provider's streaming
    interface and concatenates text deltas."""
    provider = get_provider(model.provider)
    text_parts: list[str] = []
    input_tokens = 0
    output_tokens = 0
    started = time.monotonic()

    # No tools — synthesis is pure text-in text-out. Moderate temp for
    # structured writing; higher temps produce more creative but less
    # faithful documents.
    #
    # Tier F1 — cache the synthesis system prompt. The synthesis
    # framework + section template is stable across retries and
    # across corpus-scale runs that render N cluster artifacts with
    # the same type; cache hits amortise.
    cacheable_system: Any = system_prompt
    if getattr(model, "supports_prompt_cache", False):
        from cyrenza.llm.cache_control import build_cacheable_system_prompt
        cacheable_system = build_cacheable_system_prompt(
            cached_prefix=system_prompt,
        )
    event_iter = provider.stream(
        model=model,
        system_prompt=cacheable_system,
        messages=messages,
        tools=None,
        temperature=0.4,
        max_tokens=max_tokens,
    )

    async for event in event_iter:
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            text_parts.append(event.text)
        elif isinstance(event, MessageEnd):
            input_tokens = event.input_tokens
            output_tokens = event.output_tokens

    latency_ms = (time.monotonic() - started) * 1000
    raw = "".join(text_parts).strip()
    if not raw:
        raise SynthesizerError(f"Empty response from {model.model_id}")

    return _LLMResponse(
        raw_text=raw,
        model_used=model.model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency_ms,
    )


# ---------------------------------------------------------------------------
# Self-healing section completion — regenerate ONLY missing required sections
# when a capacity-limited model truncated the one-shot document.
# ---------------------------------------------------------------------------

_MAX_COMPLETION_PASSES = 3


_HEADING_STOPWORDS = {"and", "the", "of"}


def _norm_heading(h: str) -> str:
    words = re.sub(r"[^a-z0-9]+", " ", (h or "").lower()).split()
    return " ".join(w for w in words if w not in _HEADING_STOPWORDS)


def _heading_matches(a: str, b: str) -> bool:
    """Tolerant heading match: exact (normalized), containment either way,
    or word-set Jaccard >= 0.7 — covers 'Financial Returns (Levered/Unlevered)'
    vs 'Financial Returns'."""
    na, nb = _norm_heading(a), _norm_heading(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    wa, wb = set(na.split()), set(nb.split())
    if not wa or not wb:
        return False
    return len(wa & wb) / len(wa | wb) >= 0.7


def _required_headings_for(spec: ArtifactSpec) -> list[str]:
    """Required section headings from the spec's resolved template, falling
    back to the registry template for the artifact_type. Empty list when no
    template applies (generic content) — completion then never triggers."""
    template = spec.resolved_template
    if not template:
        try:
            from cyrenza.tools.artifact_synthesis.templates import resolve_template
            template = resolve_template(spec.artifact_type)
        # rationale: no template -> no required headings; completion simply stays inert
        except Exception:
            return []
    try:
        return [s.heading for s in template if getattr(s, "required", True)]
    # rationale: malformed template object -> treat as no template; stay inert
    except Exception:
        return []


def _missing_headings(
    required: list[str], sections: list[SynthesizedSection]
) -> list[str]:
    have = [s.heading for s in sections]
    return [r for r in required if not any(_heading_matches(r, h) for h in have)]


def _order_by_template(
    sections: list[SynthesizedSection], template_headings: list[str]
) -> list[SynthesizedSection]:
    """Reorder merged sections to template order; non-template extras keep
    their relative position at the end. Orders are reassigned 1..n."""
    def sort_key(pair: tuple[int, SynthesizedSection]):
        idx, s = pair
        for ti, th in enumerate(template_headings):
            if _heading_matches(th, s.heading):
                return (0, ti, idx)
        return (1, idx, 0)

    ordered = [s for _, s in sorted(enumerate(sections), key=sort_key)]
    return [
        SynthesizedSection(
            heading=s.heading, body=s.body, order=i + 1, notes=s.notes
        )
        for i, s in enumerate(ordered)
    ]


async def _complete_missing_sections(
    *,
    spec: ArtifactSpec,
    model,
    system_prompt: str,
    messages: list[dict[str, Any]],
    title: str,
    sections: list[SynthesizedSection],
    out_cap: int,
) -> tuple[list[SynthesizedSection], int, int, float]:
    """Generate any missing REQUIRED sections with the same model and merge.

    Returns (sections, extra_input_tokens, extra_output_tokens, extra_latency_ms).
    Loops up to _MAX_COMPLETION_PASSES; stops early when a pass adds nothing
    (model can't progress) or a follow-up fails to parse. Always returns a
    usable section list — never raises past the first-pass draft.
    """
    required = _required_headings_for(spec)
    missing = _missing_headings(required, sections)
    if not missing:
        return sections, 0, 0, 0.0

    extra_in = extra_out = 0
    extra_lat = 0.0
    passes = 0
    while missing and passes < _MAX_COMPLETION_PASSES:
        passes += 1
        done = [s.heading for s in sections]
        follow_messages = list(messages) + [
            {
                "role": "assistant",
                "content": json.dumps({
                    "title": title,
                    "sections": [
                        {"heading": h, "body": "[already written]"} for h in done
                    ],
                }),
            },
            {
                "role": "user",
                "content": (
                    "The document above is INCOMPLETE — these required sections "
                    "are still missing: " + "; ".join(missing) + ". Generate "
                    "ONLY the missing sections now, using those exact heading "
                    "names, in that order. Return ONE JSON object in the same "
                    'format: {"sections": [{"heading": "...", "body": "..."}]}. '
                    "Do NOT repeat sections already written. Apply the same "
                    "rules as the original request — including the citation-"
                    "marker requirement on every numeric claim and each "
                    "section's minimum word count."
                ),
            },
        ]
        try:
            resp = await _complete_once(
                model=model,
                system_prompt=system_prompt,
                messages=follow_messages,
                max_tokens=min(out_cap, model.max_output_tokens),
            )
            extra_in += resp.input_tokens
            extra_out += resp.output_tokens
            extra_lat += resp.latency_ms
            new_sections = _to_sections(_parse_synthesis_json(resp.raw_text))
        # rationale: a failed follow-up pass ends completion; ship what we have
        except Exception:
            break

        added = 0
        for ns in new_sections:
            if any(_heading_matches(ns.heading, s.heading) for s in sections):
                continue
            sections.append(ns)
            added += 1
        if added == 0:
            break
        missing = _missing_headings(required, sections)

    sections = _order_by_template(sections, required)
    logger.info(
        "artifact_synthesis_section_completion",
        passes=passes,
        recovered=len(sections),
        still_missing=len(missing),
        model=model.model_id,
    )
    return sections, extra_in, extra_out, extra_lat


# ---------------------------------------------------------------------------
# JSON parsing
# ---------------------------------------------------------------------------


_FENCE_RE = re.compile(
    r"```(?:json)?\s*\n?(?P<body>\{.*?\})\s*\n?```",
    re.DOTALL,
)


def _parse_synthesis_json(raw: str) -> dict[str, Any]:
    """Extract and parse the JSON object from the model response.

    Tolerant of:
      * surrounding prose (we find the fenced block or the first balanced `{...}`)
      * ```json or bare ``` fences
      * raw JSON with no fence at all
      * trailing commas (we strip them before parsing)
    """
    # Try fenced block first — most reliable.
    m = _FENCE_RE.search(raw)
    if m:
        candidate = m.group("body")
    else:
        candidate = _extract_first_json_object(raw)
        if candidate is None:
            # Truncated (hit max_tokens) or an unclosed code fence — try to
            # salvage the section objects that completed before the cutoff,
            # rather than discarding the whole synthesis.
            salvaged = _salvage_truncated_sections(raw)
            if salvaged is not None:
                logger.warning(
                    "artifact_synthesis_salvaged_truncated_output",
                    n_sections=len(salvaged["sections"]),
                )
                return salvaged
            raise SynthesizerError("No JSON object found in synthesis output")

    # Strip trailing commas that models sometimes emit.
    cleaned = re.sub(r",(\s*[}\]])", r"\1", candidate)

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise SynthesizerError(f"Invalid JSON: {e}") from e

    if not isinstance(data, dict):
        raise SynthesizerError("Parsed JSON is not an object")
    if "sections" not in data or not isinstance(data["sections"], list):
        raise SynthesizerError("JSON missing 'sections' array")
    if not data["sections"]:
        raise SynthesizerError("'sections' array is empty")

    return data


def _extract_first_json_object(raw: str) -> str | None:
    """Find the first balanced {...} block in the raw text. Returns the
    substring or None if none found. Tolerates quotes and escapes inside
    strings."""
    start = raw.find("{")
    if start < 0:
        return None

    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(raw)):
        ch = raw[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return raw[start : i + 1]
    return None


def _salvage_truncated_sections(raw: str) -> dict[str, Any] | None:
    """Best-effort recovery when the model's JSON is truncated (it hit
    max_tokens) or wrapped in an UNCLOSED code fence. Strips a leading fence,
    recovers the title and every COMPLETE section object before the truncation
    point, and returns a minimal ``{title, sections}`` dict. Returns None if
    nothing usable is found.

    This applies the never-fail-artifact principle to truncation: ship the
    sections that completed rather than discarding the whole synthesis. Helps
    any model that truncates or forgets the closing fence — not just local
    ones.
    """
    # Strip a leading code-fence opener (```json / ```), closed or not.
    text = re.sub(r"^\s*```(?:json)?\s*\n?", "", raw)

    tm = re.search(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    try:
        title = json.loads(f'"{tm.group(1)}"') if tm else ""
    # rationale: title is best-effort during salvage; fall back to empty on any decode quirk
    except Exception:
        title = ""

    sm = re.search(r'"sections"\s*:\s*\[', text)
    if not sm:
        return None

    i = sm.end()
    n = len(text)
    sections: list[dict[str, Any]] = []
    while i < n:
        while i < n and text[i] in " \t\r\n,":
            i += 1
        if i >= n or text[i] != "{":
            break  # end of array (']') or truncation between objects
        # Balanced-scan a single object, string/escape aware.
        depth = 0
        in_string = False
        escape = False
        start = i
        closed = False
        j = i
        while j < n:
            ch = text[j]
            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
            elif ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    closed = True
                    j += 1
                    break
            j += 1
        if not closed:
            break  # truncated mid-object — stop here
        obj_text = re.sub(r",(\s*[}\]])", r"\1", text[start:j])
        try:
            obj = json.loads(obj_text)
        # rationale: a malformed mid-stream object ends salvage; keep what we have
        except Exception:
            break
        if isinstance(obj, dict) and obj.get("heading") and obj.get("body"):
            sections.append(obj)
        i = j

    if not sections:
        return None
    return {"title": title, "sections": sections}


def _to_sections(parsed: dict[str, Any]) -> list[SynthesizedSection]:
    """Convert parsed sections list to SynthesizedSection objects, preserving
    model-supplied order, filling in missing `order` fields from position.

    The Phase 3 `notes` field is optional on each entry; when present it
    carries speaker-notes text for the PPTX renderer.
    """
    raw_sections = parsed.get("sections") or []
    sections: list[SynthesizedSection] = []
    for i, entry in enumerate(raw_sections, start=1):
        if not isinstance(entry, dict):
            continue
        heading = str(entry.get("heading") or entry.get("title") or "").strip()
        body = str(entry.get("body") or entry.get("content") or "").strip()
        if not heading or not body:
            continue
        try:
            order = int(entry.get("order") or i)
        except (TypeError, ValueError):
            order = i
        notes = str(entry.get("notes") or "").strip()
        sections.append(
            SynthesizedSection(heading=heading, body=body, order=order, notes=notes)
        )

    if not sections:
        raise SynthesizerError("No valid sections in parsed output")
    return sections
