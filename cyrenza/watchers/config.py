"""Watcher configuration — pydantic discriminated union (Tranche 9 9B).

One pydantic model per watcher_type. All of them carry the shared
composition fields (``workflow_id``, ``recipients``, ``notification_level``)
so the engine can treat them uniformly after parsing.

The union lives behind :func:`parse_config` so bad configs fail LOUD
at write time, not mysteriously at fire time.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Union

from pydantic import BaseModel, Field, model_validator


WATCHER_TYPES = (
    "topic_change",
    "document_event",
    "deadline",
    "market_data",
)


# ---------------------------------------------------------------------------
# Common fields — every subtype carries these.
# ---------------------------------------------------------------------------


class _WatcherBase(BaseModel):
    """Shared base. Not instantiated directly."""
    workflow_id: str | None = Field(
        default=None,
        description=(
            "When set, the engine invokes this saved workflow on fire. "
            "Otherwise the firing just records a WatcherFiringRow."
        ),
    )
    workflow_params: dict[str, Any] = Field(
        default_factory=dict,
        description="Params passed to the workflow run.",
    )
    notification_level: Literal["low", "normal", "high"] = "normal"
    recipients: list[str] = Field(
        default_factory=list,
        description=(
            "Additional user IDs to notify beyond the watcher owner. "
            "Rarely used; the owner always gets the firing."
        ),
    )


# ---------------------------------------------------------------------------
# Subtypes
# ---------------------------------------------------------------------------


class TopicChangeConfig(_WatcherBase):
    """Fire when a vault_search / web_search result diffs materially."""
    watcher_type: Literal["topic_change"] = "topic_change"
    # The query that the engine re-runs on every tick.
    query: str = Field(..., min_length=3, max_length=500)
    # Which sources to poll.
    sources: list[Literal["vault_search", "web_search"]] = Field(
        default_factory=lambda: ["vault_search"],
    )
    # Diff threshold (0..1). Changes below this are ignored.
    min_change_ratio: float = Field(default=0.20, ge=0.0, le=1.0)
    # Max length of snippet the engine compares.
    snippet_max_chars: int = Field(default=2000, ge=200, le=10_000)


class DocumentEventConfig(_WatcherBase):
    """Fire on connector sync events."""
    watcher_type: Literal["document_event"] = "document_event"
    # Connector type (quickbooks, clio, hubspot, etc.)
    connector: str = Field(..., min_length=2, max_length=32)
    # Event type (quickbooks.close_posted, clio.matter_closed, ...)
    event: str = Field(..., min_length=2, max_length=64)
    # Optional filter expression — evaluated against the event payload.
    # Simple key=value pairs, joined with AND. Empty => match all.
    filter_match: dict[str, Any] = Field(default_factory=dict)


class DeadlineConfig(_WatcherBase):
    """Fire at N days before a target date."""
    watcher_type: Literal["deadline"] = "deadline"
    target_date: datetime
    # Days-before triggers. Each day fires ONCE.
    alert_days: list[int] = Field(
        default_factory=lambda: [14, 7, 1],
        description="Days-before-target triggers; sorted descending.",
    )
    description: str = Field(
        default="",
        description="Short description surfaced in the firing message.",
    )
    # Optional pointer back to the originating vault file when the
    # deadline was extracted from a document.
    source_file_id: str | None = None

    @model_validator(mode="after")
    def _validate(self):
        days = sorted({int(d) for d in self.alert_days if int(d) > 0}, reverse=True)
        if not days:
            raise ValueError("alert_days must contain at least one positive integer")
        self.alert_days = days
        return self


class MarketDataConfig(_WatcherBase):
    """Fire when a market-data indicator crosses a threshold.

    Polls an external feed configured by the tenant's admin. This
    class pins the SHAPE; the actual feed client is pluggable and
    defined in cyrenza/watchers/market_data.py.
    """
    watcher_type: Literal["market_data"] = "market_data"
    feed: str = Field(..., min_length=2, max_length=32)
    symbol: str = Field(..., min_length=1, max_length=32)
    metric: Literal["price", "change_pct", "volume", "yield"] = "price"
    operator: Literal[">=", "<=", "==", "crosses_above", "crosses_below"] = ">="
    threshold: float


# Discriminated union for parse.
WatcherConfig = Union[
    TopicChangeConfig,
    DocumentEventConfig,
    DeadlineConfig,
    MarketDataConfig,
]


# ---------------------------------------------------------------------------
# Parse helper
# ---------------------------------------------------------------------------


def parse_config(watcher_type: str, raw: dict[str, Any]) -> WatcherConfig:
    """Validate + parse a raw config dict against the correct subtype.

    Raises :class:`pydantic.ValidationError` when the config doesn't
    match the expected shape. Callers (CRUD router, agent tool) should
    let the error propagate to the HTTP layer.
    """
    if watcher_type not in WATCHER_TYPES:
        raise ValueError(
            f"watcher_type must be one of {WATCHER_TYPES}, got {watcher_type!r}"
        )
    payload = {**raw, "watcher_type": watcher_type}
    if watcher_type == "topic_change":
        return TopicChangeConfig.model_validate(payload)
    if watcher_type == "document_event":
        return DocumentEventConfig.model_validate(payload)
    if watcher_type == "deadline":
        return DeadlineConfig.model_validate(payload)
    if watcher_type == "market_data":
        return MarketDataConfig.model_validate(payload)
    # Unreachable thanks to the check above; kept for mypy.
    raise ValueError(f"unknown watcher_type: {watcher_type}")
