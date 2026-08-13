"""Tier F1 — Anthropic prompt-prefix caching helpers.

Two pure helpers the rest of the codebase uses to opt into Anthropic's
ephemeral prompt cache without hand-building block lists:

* :func:`build_cacheable_system_prompt` — wraps a long static prefix
  (agent prompt + reference content + context) in a
  ``cache_control: {type: "ephemeral"}`` block. Anthropic bills the
  cache-hit portion at ~10% rate; typical 100-doc extraction batch
  drops 30–50% on LLM spend.

* :func:`coerce_system_prompt_to_text` — inverse: used by the
  OpenAI + Google providers to flatten a list-of-blocks back to a
  scalar string (they don't support Anthropic's cache_control, so
  the metadata is silently dropped).

Cache eligibility is gated on a minimum prefix length (~1024 tokens).
Below that, Anthropic rejects the cache_control block; we fall back
to a plain-string system prompt so the call still works and we don't
log spurious cache errors.
"""

from __future__ import annotations

from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# Anthropic's ephemeral cache minimum: the prefix must be at least
# ~1024 tokens to qualify. We approximate with a char floor (4 chars
# ≈ 1 token for English prose) so we don't need a tokeniser just to
# decide whether to attempt caching.
_MIN_CACHEABLE_PREFIX_CHARS = 4_096

# The marker the pipeline inserts between the STABLE agent system prompt
# and the per-turn ``## CONTEXT`` block. Shared here so the Anthropic
# provider can split the cacheable prefix from the volatile suffix at
# exactly the boundary the pipeline wrote (see
# cyrenza.pipeline.stream + cyrenza.llm.cache_control.cacheable_system_blocks).
CONTEXT_CACHE_DELIMITER = "\n\n## CONTEXT\n"


def build_cacheable_system_prompt(
    *,
    cached_prefix: str,
    dynamic_suffix: str = "",
) -> str | list[dict[str, Any]]:
    """Return an Anthropic system_prompt shape that opts into the
    ephemeral cache when the prefix is long enough.

    * Prefix ≥ ~1024 tokens (``_MIN_CACHEABLE_PREFIX_CHARS`` chars)
      → returns a list of content blocks with ``cache_control`` on
      the prefix block, suffix as an uncached block (or absent if
      empty).
    * Prefix below the floor → returns the concatenated plain string;
      no caching attempted. Keeps the call-site's code path valid
      without special-casing.

    Non-Anthropic providers see the list form and flatten via
    :func:`coerce_system_prompt_to_text` — they get the same text, no
    cache savings.
    """
    prefix = (cached_prefix or "").rstrip()
    suffix = (dynamic_suffix or "").lstrip()

    if not prefix:
        return suffix
    if len(prefix) < _MIN_CACHEABLE_PREFIX_CHARS:
        # Not cache-eligible. Return the concatenated string.
        if suffix:
            return f"{prefix}\n\n{suffix}"
        return prefix

    blocks: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": prefix,
            "cache_control": {"type": "ephemeral"},
        },
    ]
    if suffix:
        blocks.append({"type": "text", "text": suffix})
    return blocks


def cacheable_system_blocks(
    system_prompt: str | list[dict[str, Any]] | None,
) -> str | list[dict[str, Any]]:
    """Turn a pipeline-assembled system prompt into an Anthropic system
    value with ephemeral-cache breakpoints, so repeated calls reuse the
    expensive stable portion instead of re-billing it every round.

    The pipeline assembles ``<agent base prompt>`` + ``CONTEXT_CACHE_DELIMITER``
    + ``## CONTEXT\\n<per-turn context>``. We place up to two cache
    breakpoints:

      1. The agent base prompt — identical across EVERY turn / user /
         round for that agent → a long-lived cross-turn cache.
      2. The ``## CONTEXT`` block — identical across the rounds of one
         turn's agentic loop (the 12-round, 553k-token loops we measured)
         → a within-turn cache.

    Each block only gets ``cache_control`` if it clears the length floor
    (Anthropic rejects caching a too-short block). If nothing qualifies
    the plain string is returned unchanged — no list overhead, no risk
    for short prompts (tests, trivial turns). A non-str input (caller
    already built blocks) is returned untouched.

    Caching is Anthropic-only; OpenAI / Google never reach this — their
    providers flatten via :func:`coerce_system_prompt_to_text`.
    """
    if system_prompt is None:
        return ""
    if not isinstance(system_prompt, str) or not system_prompt.strip():
        return system_prompt

    def _block(text: str, cache: bool) -> dict[str, Any]:
        b: dict[str, Any] = {"type": "text", "text": text}
        if cache:
            b["cache_control"] = {"type": "ephemeral"}
        return b

    if CONTEXT_CACHE_DELIMITER not in system_prompt:
        # No per-turn context appended — cache the whole prompt if long
        # enough (delegates to the single-breakpoint helper).
        return build_cacheable_system_prompt(cached_prefix=system_prompt)

    prefix, _, ctx = system_prompt.partition(CONTEXT_CACHE_DELIMITER)
    prefix = prefix.rstrip()
    ctx_block = ("## CONTEXT\n" + ctx).rstrip() if ctx.strip() else ""

    blocks: list[dict[str, Any]] = [
        _block(prefix, len(prefix) >= _MIN_CACHEABLE_PREFIX_CHARS),
    ]
    if ctx_block:
        blocks.append(
            _block(ctx_block, len(ctx_block) >= _MIN_CACHEABLE_PREFIX_CHARS)
        )

    # If neither block qualified for caching, the block-list buys
    # nothing — return the original string to keep the request simple.
    if not any("cache_control" in b for b in blocks):
        return system_prompt
    return blocks


def coerce_system_prompt_to_text(
    prompt: str | list[dict[str, Any]] | None,
) -> str:
    """Flatten a block-list system_prompt back to a plain string.

    Used by the OpenAI + Google providers — they don't support
    Anthropic's ``cache_control``, so the metadata is silently
    dropped, and the text blocks get concatenated in order with a
    double-newline separator.

    Accepts:
    * ``None`` → ``""``.
    * ``str`` → returned unchanged.
    * ``list[dict]`` where every entry is a ``text``-type block.

    Raises :class:`ValueError` on unknown block types — the caller
    opted into the new shape and sent something we don't know how to
    render.
    """
    if prompt is None:
        return ""
    if isinstance(prompt, str):
        return prompt
    if not isinstance(prompt, list):
        raise ValueError(
            f"system_prompt must be str or list[dict], got {type(prompt).__name__}",
        )
    parts: list[str] = []
    for i, block in enumerate(prompt):
        if not isinstance(block, dict):
            raise ValueError(
                f"system_prompt[{i}] must be a dict, got {type(block).__name__}",
            )
        btype = block.get("type")
        if btype != "text":
            raise ValueError(
                f"system_prompt[{i}] type={btype!r} not supported; "
                "only 'text' blocks are accepted.",
            )
        text = block.get("text") or ""
        if text:
            parts.append(str(text))
    return "\n\n".join(parts)


__all__ = [
    "CONTEXT_CACHE_DELIMITER",
    "build_cacheable_system_prompt",
    "cacheable_system_blocks",
    "coerce_system_prompt_to_text",
]
