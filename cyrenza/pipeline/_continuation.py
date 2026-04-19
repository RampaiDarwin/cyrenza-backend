"""PR-S2 — pure helpers for max-tokens continuation + T7 thinking-visible retry.

The agentic loop in ``run_pipeline`` did three repetitive things
inline:

  1. After each round's text was accumulated, decide whether to
     concatenate plainly or run :func:`_join_continuation` to dedupe
     overlapping prefixes from a continuation. Both branches log the
     trim and tick the metric. Identical 17-line block, twice.
  2. Build the assistant + user message pair that asks the model to
     "continue exactly where you left off" after a max_tokens
     continuation. Identical 14-line block.
  3. Build the assistant + user message pair that injects the
     T7 thinking-visible remediation. Identical 14-line block.

These three helpers extract those blocks as pure functions. They do
no IO and don't mutate the caller's state — they take inputs and
return new values (or in the trim case, log + tick a metric as a
side effect). Keeps stream.py readable without changing semantics.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.pipeline.stream import _join_continuation

logger = structlog.get_logger(__name__)


def apply_continuation_join(
    prior_text: str,
    new_text: str,
    *,
    agent_id: str,
    on_interrupt: bool = False,
) -> str:
    """Append ``new_text`` to ``prior_text`` via :func:`_join_continuation`,
    log a structured event when a trim happens, and tick the
    ``cyrenza_continuation_overlap_trim_total`` metric so dashboards
    see how often max-tokens continuations are double-emitting the
    seam.

    ``on_interrupt`` switches the log event name between
    ``continuation_join_trim`` (normal post-round path) and
    ``continuation_join_trim_interrupt`` (provider drop mid-round).
    Caller passes ``True`` only on the interrupted-stream branch.
    """
    joined, trim = _join_continuation(prior_text, new_text)
    if trim:
        log_event = (
            "continuation_join_trim_interrupt" if on_interrupt
            else "continuation_join_trim"
        )
        logger.info(log_event, **trim)
        try:
            from cyrenza.observability.metrics import (
                record_continuation_join_trim,
            )
            record_continuation_join_trim(
                agent_id=agent_id or "unknown",
                preamble_chars=int(trim.get("preamble_chars", 0)),
                overlap_chars=int(trim.get("overlap_chars", 0)),
            )
        # rationale: metric tick best-effort; never block stream finalisation
        except Exception:
            pass
    return joined


def build_continuation_messages(
    *,
    round_thinking: str,
    round_thinking_signature: str | None,
    round_text: str,
) -> list[dict[str, Any]]:
    """Build the ``[assistant, user]`` pair appended to ``messages``
    after a max_tokens continuation decision. The assistant turn
    carries the partial text the model produced this round (so the
    next round has context); the user turn asks the model to
    continue exactly where it left off without repeating itself.

    Returns the two messages as a list — caller does
    ``messages.extend(build_continuation_messages(...))``.
    """
    cont_content: list[dict[str, Any]] = []
    if round_thinking:
        thinking_block: dict[str, Any] = {
            "type": "thinking", "thinking": round_thinking,
        }
        if round_thinking_signature:
            thinking_block["signature"] = round_thinking_signature
        cont_content.append(thinking_block)
    cont_content.append({"type": "text", "text": round_text})
    return [
        {"role": "assistant", "content": cont_content},
        {
            "role": "user",
            "content": (
                "Continue your response exactly where you left off. "
                "Do not repeat what you already said."
            ),
        },
    ]


def build_thinking_visible_retry_messages(
    *,
    round_thinking: str,
    round_thinking_signature: str | None,
    round_text: str,
    remediation_text: str,
) -> list[dict[str, Any]]:
    """Build the ``[assistant, user]`` pair appended to ``messages``
    when the T7 thinking-visible contract was violated and we're
    retrying with a remediation prompt. Identical assistant-message
    shape to :func:`build_continuation_messages`; only the user-turn
    text differs.
    """
    retry_assistant: list[dict[str, Any]] = []
    if round_thinking:
        thinking_block: dict[str, Any] = {
            "type": "thinking", "thinking": round_thinking,
        }
        if round_thinking_signature:
            thinking_block["signature"] = round_thinking_signature
        retry_assistant.append(thinking_block)
    if round_text:
        retry_assistant.append({"type": "text", "text": round_text})
    return [
        {"role": "assistant", "content": retry_assistant},
        {"role": "user", "content": remediation_text},
    ]


__all__ = [
    "apply_continuation_join",
    "build_continuation_messages",
    "build_thinking_visible_retry_messages",
]
