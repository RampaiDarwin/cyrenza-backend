"""Proactive agents — watchers, triggers, deadlines (Tranche 9 9B).

A ``Watcher`` is a subscription: "fire when condition X holds". Four
subtypes:

* :class:`TopicChangeConfig` — poll a vault_search / web_search and
  fire when results diff materially vs. the previous snapshot.
* :class:`DocumentEventConfig` — fire on connector sync events
  (QBO period close, Clio matter status change).
* :class:`DeadlineConfig` — fire at N days before a target date.
* :class:`MarketDataConfig` — poll a market-data source.

Every watcher firing writes a :class:`WatcherFiringRow` and
optionally triggers a saved Workflow (when ``config.workflow_id``
is set). Separation of concerns: Watchers own WHEN + CONDITION,
Workflows own WHAT-TO-DO.

Public surface:

* :mod:`cyrenza.watchers.config` — pydantic discriminated union.
* :mod:`cyrenza.watchers.engine` — ``run_tick`` — per-minute driver.
* :mod:`cyrenza.watchers.topic_change`,
  :mod:`cyrenza.watchers.document_event`,
  :mod:`cyrenza.watchers.deadline`,
  :mod:`cyrenza.watchers.market_data` — per-type handlers.
* :mod:`cyrenza.watchers.notification` — firing → SSE + email + slack.
"""

from __future__ import annotations

from cyrenza.watchers.config import (  # noqa: F401
    DeadlineConfig,
    DocumentEventConfig,
    MarketDataConfig,
    TopicChangeConfig,
    WATCHER_TYPES,
    WatcherConfig,
    parse_config,
)
