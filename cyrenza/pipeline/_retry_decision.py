

# 2026-06-11 (XLSX live proof) — Azure-hosted DeepSeek sometimes flakes its
# internal tool-call syntax into the TEXT channel (raw DSML markup) instead
# of emitting a structured tool call. Such a round must be retried, never
# delivered as a final message.
_PROVIDER_MARKUP_SENTINELS: tuple[str, ...] = (
    "<｜DSML｜",                # DeepSeek DSML markup (fullwidth bars)
    "<|DSML|",                  # ASCII-bar variant
    "<｜tool▁calls▁begin｜>",   # DeepSeek tool-call fences
    "<|tool_calls_begin|>",
    "<｜tool▁call▁begin｜>",
)


def is_malformed_provider_markup(text: str) -> bool:
    """True when a round's text carries the provider's internal tool-call
    markup — a flaked round that should be re-run, not shipped."""
    return any(s in text for s in _PROVIDER_MARKUP_SENTINELS)
