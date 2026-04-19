"""Phase 4 — unified token-count helper.

Audit gates in the streaming pipeline (thinking-vs-visible contract,
per-round budgeting, pack-to-budget packing in ``context.py``) all
used ``len(text) // 4`` as a cheap char→token proxy. That heuristic
drifts badly on dense JSON tool-call payloads, logs, non-ASCII text,
and highly repetitive prose — exactly the shapes the pipeline hits
hardest. When the thinking-vs-visible gate overestimates thinking by
30%+, it retriggers the retry path unnecessarily.

This module exposes a single ``token_count`` helper that:

  * Uses ``tiktoken.get_encoding("cl100k_base")`` for any Anthropic
    or OpenAI model (within ~5% of the true Claude count per
    published benchmarks).
  * Falls back to ``max(1, len(text) // 4)`` if tiktoken is missing
    (import error, pyenv split), if the text is None/non-string, or
    if encoding raises. The fallback preserves the legacy contract
    so no caller ever crashes on a tokeniser problem.
  * Caches the encoder to avoid per-call import/encoder-construction
    overhead in the streaming hot path.

Not used: provider-native encoders (Anthropic count-tokens API, the
Gemini token counter). Those would give pennies more accuracy at the
cost of a blocking network call per gate check — not worth it.
"""
from __future__ import annotations

import functools


# Stable, widely-available BPE vocab used by gpt-4 family and
# informally close (within 5%) to Anthropic's tokeniser. If/when
# tiktoken ships a dedicated Claude encoding we will swap here; the
# public helper signature does not change.
_DEFAULT_ENCODING = "cl100k_base"


@functools.lru_cache(maxsize=4)
def _get_encoder(encoding_name: str):
    """Return a cached tiktoken encoder, or ``None`` if tiktoken is
    unavailable. ``None`` signals the caller to use the char-heuristic
    fallback.
    """
    try:
        import tiktoken  # local import — package is optional
    except ImportError:
        return None
    try:
        return tiktoken.get_encoding(encoding_name)
    # rationale: tokenizer best-effort; falls back to heuristic on any error
    except Exception:
        # A corrupted tiktoken install or a missing vocab blob should
        # not take down the streaming pipeline — degrade to heuristic.
        return None


def _fallback_count(text: str) -> int:
    """Legacy char→token proxy. Exported privately for callers that
    want to force the heuristic for apples-to-apples comparison
    (e.g. the startup drift metric).
    """
    if not text:
        return 1
    return max(1, len(text) // 4)


def token_count(text: str, model_id: str | None = None) -> int:
    """Return the estimated token count for ``text``.

    ``model_id`` is accepted so callers can pass what they already
    know (e.g. ``claude-sonnet-4-6``), but the helper currently maps
    every model to ``cl100k_base``. The argument is reserved for a
    future per-provider encoding swap; no caller should branch on the
    fallback behaviour.
    """
    if not isinstance(text, str) or not text:
        return 1

    encoder = _get_encoder(_DEFAULT_ENCODING)
    if encoder is None:
        return _fallback_count(text)

    try:
        return max(1, len(encoder.encode(text)))
    # rationale: tokenizer best-effort; falls back to heuristic on any error
    except Exception:
        # Some inputs (e.g. invalid surrogate pairs) can raise inside
        # tiktoken. Always keep the caller whole.
        return _fallback_count(text)


def heuristic_vs_tokenizer_ratio(sample_text: str) -> float:
    """Startup-only drift metric. Returns ``heuristic / tokenizer``.

    A ratio near 1.0 means the legacy char-heuristic tracks the real
    tokeniser; a ratio > 1.3 means the heuristic is overcounting and
    the thinking-vs-visible audit gate was likely false-positiving
    against itself. The observability layer emits this once at
    startup against a canned benchmark prompt.
    """
    tok = token_count(sample_text)
    heur = _fallback_count(sample_text)
    if tok <= 0:
        return 1.0
    return heur / tok
