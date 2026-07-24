"""Routing pre/post-phase helpers (merged from three pre-Day-3 files).

Single module covering the routing pipeline's non-matcher concerns:

* **Input sanitisation** — NFKC + bidi-strip + truncation run on every
  user message before the router sees it.
* **Embedding health** — readiness gauge + background retry orchestration
  so silent degradation of the embedding matrix is impossible.

Before Day 3 this lived in ``routing_sanitizer.py`` + ``routing_hints.py``
+ ``routing_health.py``. Split was wrong — three files that only the
router itself imported, all coordinating the same "is routing healthy
and what context does it have" concern. Merged back into one.
"""
from __future__ import annotations

import asyncio
import hashlib
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import structlog

from cyrenza.observability import metrics as _metrics

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# 1. Input sanitisation
# ---------------------------------------------------------------------------
# Defends against:
#   - Null bytes / control characters that could break downstream tokenizers
#   - Unicode bidirectional override attacks (U+2066-2069, U+202A-202E)
#   - Homoglyph attacks via NFC vs NFKC normalization ambiguity
#   - Pathologically long inputs that would waste embedding + LLM budget
# ---------------------------------------------------------------------------


# Unicode control code points we always strip (bidi overrides + format chars
# that routing doesn't need). These can be used to hide adversarial content
# inside a message or to confuse keyword matchers.
_BIDI_CONTROLS = frozenset(
    [
        "\u202a",  # LEFT-TO-RIGHT EMBEDDING
        "\u202b",  # RIGHT-TO-LEFT EMBEDDING
        "\u202c",  # POP DIRECTIONAL FORMATTING
        "\u202d",  # LEFT-TO-RIGHT OVERRIDE
        "\u202e",  # RIGHT-TO-LEFT OVERRIDE
        "\u2066",  # LEFT-TO-RIGHT ISOLATE
        "\u2067",  # RIGHT-TO-LEFT ISOLATE
        "\u2068",  # FIRST STRONG ISOLATE
        "\u2069",  # POP DIRECTIONAL ISOLATE
        "\u200b",  # ZERO WIDTH SPACE
        "\u200c",  # ZERO WIDTH NON-JOINER
        "\u200d",  # ZERO WIDTH JOINER
        "\ufeff",  # BYTE ORDER MARK / ZWNBSP
    ]
)


@dataclass(frozen=True)
class SanitizedInput:
    """Result of sanitizing a user message for routing."""

    cleaned: str
    fingerprint: str  # full SHA256 hex (64 chars)
    original_length: int  # length BEFORE any truncation
    truncated: bool  # True if the input was capped


def sanitize_routing_input(message: str, max_chars: int = 4000) -> SanitizedInput:
    """
    Produce a routing-safe version of a user message.

    Steps (in order):
      1. NFKC normalize — collapses Unicode compatibility variants so that
         "ﬁnаnce" (ligature + Cyrillic 'а') becomes routable. This is the
         single most important line for defeating homoglyph attacks.
      2. Drop bidi control characters that have no role in routing and
         can reverse display order to hide instructions.
      3. Drop C0/C1 control characters (except \\t, \\n) which break
         tokenizers.
      4. Collapse all whitespace runs to a single ASCII space.
      5. Truncate at `max_chars` characters (we measure before cleaning so
         the `original_length` field is honest about the input size).
      6. Compute a full SHA256 fingerprint of the cleaned string.

    Args:
      message: raw user input from the chat request.
      max_chars: hard cap on input length. Defaults to 4000, tunable via
        settings.routing_max_input_chars.

    Returns:
      SanitizedInput with `cleaned`, `fingerprint`, `original_length`,
      `truncated`. If the input is empty or becomes empty after cleaning,
      `cleaned` is the empty string; the caller is responsible for
      attachment-aware fallback logic.
    """
    if not isinstance(message, str):
        message = "" if message is None else str(message)

    original_length = len(message)

    # Step 1: NFKC normalize (single most valuable line)
    normalized = unicodedata.normalize("NFKC", message)

    # Step 2 + 3: drop bidi controls and other C0/C1 control chars except
    # tab/newline which may legitimately appear in user input.
    def _is_allowed(ch: str) -> bool:
        if ch in _BIDI_CONTROLS:
            return False
        if ch == "\x00":
            return False
        cat = unicodedata.category(ch)
        if cat == "Cc" and ch not in ("\t", "\n"):
            return False
        return True

    filtered = "".join(ch for ch in normalized if _is_allowed(ch))

    # Step 4: collapse whitespace — split on any whitespace, rejoin with
    # single space. This handles \t, \n, \r, NBSP, etc. uniformly.
    cleaned = " ".join(filtered.split())

    # Step 5: truncate
    truncated = False
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars]
        truncated = True

    # Step 6: fingerprint (full SHA256, not truncated)
    fingerprint = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()

    return SanitizedInput(
        cleaned=cleaned,
        fingerprint=fingerprint,
        original_length=original_length,
        truncated=truncated,
    )


# ---------------------------------------------------------------------------
# 3. Embedding-matrix health + background retry
# ---------------------------------------------------------------------------
# Makes silent degradation of agent routing IMPOSSIBLE:
#
#   1. Startup attempts to compute embeddings ONCE. The result (ready or
#      degraded) is recorded in module state and exported via Prometheus
#      gauge `cyrenza_routing_embeddings_ready`.
#
#   2. If startup failed, a background retry task is scheduled on the
#      event loop. It retries every `routing_embeddings_retry_interval_seconds`
#      (default 60s), with exponential backoff up to
#      `routing_embeddings_retry_max_interval_seconds` (default 300s).
#      On success, the interval resets and the gauge flips to 1.
#
#   3. The `/health` endpoint reads routing mode from this module and
#      reports `routing: {mode, ready, last_error}` so ops can alert.
#
#   4. Three modes:
#        - "embeddings" — matrix loaded, routing is fully operational
#        - "degraded"   — matrix not loaded, routing uses keyword fallback
#        - "unknown"    — module not yet initialized (treated as
#                         "degraded" for reporting purposes)
#
# This section does NOT touch the embedding matrix directly — it delegates
# to router.compute_agent_embeddings. It just orchestrates the retry loop
# and publishes the mode.
# ---------------------------------------------------------------------------


@dataclass
class RoutingHealth:
    """Module-level routing health state. Updated in-place."""

    mode: str = "unknown"  # "embeddings" | "degraded" | "unknown"
    ready: bool = False
    last_error: str | None = None
    last_success_at: datetime | None = None
    last_attempt_at: datetime | None = None
    retry_task: asyncio.Task | None = field(default=None, repr=False)
    consecutive_failures: int = 0


# Module-level singleton. The health report is read by /health and the
# retry loop updates it in place.
_health = RoutingHealth()


def get_routing_health() -> dict[str, Any]:
    """Return a dict suitable for the /health endpoint."""
    return {
        "mode": _health.mode,
        "ready": _health.ready,
        "last_error": _health.last_error,
        "last_success_at": (
            _health.last_success_at.isoformat()
            if _health.last_success_at
            else None
        ),
        "last_attempt_at": (
            _health.last_attempt_at.isoformat()
            if _health.last_attempt_at
            else None
        ),
        "consecutive_failures": _health.consecutive_failures,
    }


def mark_embeddings_ready() -> None:
    """Called by the router once embeddings are successfully computed."""
    _health.mode = "embeddings"
    _health.ready = True
    _health.last_error = None
    _health.last_success_at = datetime.now(UTC)
    _health.last_attempt_at = _health.last_success_at
    _health.consecutive_failures = 0
    _metrics.set_routing_embeddings_ready(True)
    logger.info("routing_embeddings_ready", mode="embeddings")


def mark_embeddings_degraded(error: str) -> None:
    """Called when embedding computation fails (startup or retry)."""
    _health.mode = "degraded"
    _health.ready = False
    _health.last_error = error[:500]
    _health.last_attempt_at = datetime.now(UTC)
    _health.consecutive_failures += 1
    _metrics.set_routing_embeddings_ready(False)
    logger.warning(
        "routing_embeddings_degraded",
        error=error[:200],
        consecutive_failures=_health.consecutive_failures,
    )


def is_embeddings_ready() -> bool:
    """Quick check used by router.route_to_agent to decide which path."""
    return _health.ready


async def _retry_loop(
    initial_interval: float,
    max_interval: float,
    compute_fn: Callable[[], None],
) -> None:
    """
    Background retry loop for agent embedding computation.

    Starts at `initial_interval` seconds. On each failure, doubles the
    interval up to `max_interval`. On success, exits the loop (we're
    done).
    """
    interval = initial_interval
    while not _health.ready:
        try:
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            logger.info("routing_embeddings_retry_cancelled")
            return

        if _health.ready:
            # Another path succeeded in the meantime (hot reload, etc.)
            return

        logger.info(
            "routing_embeddings_retry_attempt",
            interval=interval,
            attempt=_health.consecutive_failures + 1,
        )
        try:
            # compute_fn is synchronous in the current codebase
            # (cyrenza/agents/router.py::compute_agent_embeddings).
            # If it succeeds, it calls mark_embeddings_ready() itself.
            compute_fn()
        # rationale: routing pre-processing best-effort; degraded sanitisation must not block the turn
        except Exception as e:
            mark_embeddings_degraded(f"retry failed: {e}")
            interval = min(interval * 2, max_interval)
        else:
            if _health.ready:
                logger.info(
                    "routing_embeddings_retry_succeeded",
                    attempts=_health.consecutive_failures,
                )
                return
            else:
                # compute_fn returned without error but didn't mark ready.
                # Probably embed_fn was None. Don't retry forever.
                logger.warning("routing_embeddings_retry_no_op_compute_fn")
                return


def schedule_retry(
    compute_fn: Callable[[], None],
    initial_interval: float = 60.0,
    max_interval: float = 300.0,
) -> None:
    """
    Schedule the background embedding retry loop.

    Safe to call multiple times — if a retry is already running, a new
    one is NOT started (we check `_health.retry_task`). If a previous
    retry task completed (either succeeded or bailed out), this will
    start a fresh one.
    """
    # Already ready? Nothing to retry.
    if _health.ready:
        return

    # Already running? Don't double up.
    if _health.retry_task is not None and not _health.retry_task.done():
        return

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning(
            "routing_embeddings_retry_no_event_loop",
            hint="schedule_retry must be called from within an event loop",
        )
        return

    # noqa: supervised — held in _health.retry_task; lifecycle managed by routing health module
    _health.retry_task = loop.create_task(
        _retry_loop(initial_interval, max_interval, compute_fn),
        name="routing_embeddings_retry",
    )
    logger.info(
        "routing_embeddings_retry_scheduled",
        initial_interval=initial_interval,
        max_interval=max_interval,
    )


def cancel_retry() -> None:
    """Cancel the retry loop (used in shutdown)."""
    if _health.retry_task is not None and not _health.retry_task.done():
        _health.retry_task.cancel()
        _health.retry_task = None
