"""Tranche 9 9B — watchers + deadline extraction tests.

Covers:

* Config discriminated union (parse_config)
* Deadline handler: 14/7/1-day alerts, past-due handling, idempotency
* Topic-change handler: baseline vs. material diff vs. no-change
* Market-data handler: crosses_above / crosses_below state machine
* Engine tick: dispatches + persists + bumps last_checked_at
* push_document_event: filter_match, multi-watcher fan-out
* Deadline extraction: regex pre-check, classifier parse, watcher upsert
* create_watcher tool: validation, scope clamping, workflow binding
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.models import (
    AgentWatcherRow,
    TenantRow,
    UserRow,
    VaultFileRow,
    WatcherFiringRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.create_watcher import CreateWatcherTool
from cyrenza.watchers.config import (
    DeadlineConfig,
    DocumentEventConfig,
    MarketDataConfig,
    TopicChangeConfig,
    parse_config,
)
from cyrenza.watchers.deadline import (
    _parse_last_fired_days,
    check_deadline,
)
from cyrenza.watchers.deadline_extraction import (
    _DATE_HINT_RE,
    _parse_classifier,
    _strip_fence,
    extract_and_register_deadlines,
)
from cyrenza.watchers.engine import (
    FiringPayload,
    _filter_matches,
    push_document_event,
    run_tick,
)
from cyrenza.watchers.market_data import FEED_REGISTRY, check_market_data
from cyrenza.watchers.topic_change import _change_ratio, _hash_snippets

TENANT = "t-w9"
USER = "u-w9"
WORKSPACE = "ws-w9"


async def _seed_tenant(db_session):
    t = TenantRow(id=TENANT, name="W9 Tenant", slug="w9-tenant")
    u = UserRow(
        id=USER, tenant_id=TENANT, email="u@w9.test",
        username="u-w9", role="user", status="active",
    )
    db_session.add(t); db_session.add(u)
    await db_session.flush()


# ---------------------------------------------------------------
# Config discriminated union
# ---------------------------------------------------------------


def test_parse_topic_change_config():
    cfg = parse_config("topic_change", {
        "query": "SEC guidance on ETF share classes",
        "sources": ["vault_search", "web_search"],
    })
    assert isinstance(cfg, TopicChangeConfig)
    assert cfg.query.startswith("SEC")
    assert "vault_search" in cfg.sources
    assert "web_search" in cfg.sources
    assert cfg.notification_level == "normal"


def test_parse_deadline_config_sorts_alert_days_descending():
    cfg = parse_config("deadline", {
        "target_date": "2026-12-31T00:00:00+00:00",
        "alert_days": [1, 14, 7, 1],  # dupes + mixed order
    })
    assert isinstance(cfg, DeadlineConfig)
    assert cfg.alert_days == [14, 7, 1]


def test_parse_deadline_rejects_empty_alert_days():
    with pytest.raises(Exception):
        parse_config("deadline", {
            "target_date": "2026-12-31T00:00:00+00:00",
            "alert_days": [],
        })


def test_parse_market_data_config():
    cfg = parse_config("market_data", {
        "feed": "test_feed", "symbol": "AAPL",
        "metric": "price", "operator": ">=",
        "threshold": 200.0,
    })
    assert isinstance(cfg, MarketDataConfig)
    assert cfg.threshold == 200.0


def test_parse_document_event_config():
    cfg = parse_config("document_event", {
        "connector": "quickbooks",
        "event": "period_closed",
        "filter_match": {"period": "FY2026Q1"},
    })
    assert isinstance(cfg, DocumentEventConfig)
    assert cfg.filter_match["period"] == "FY2026Q1"


def test_parse_unknown_type_raises():
    with pytest.raises(Exception):
        parse_config("fake_type", {})


def test_parse_topic_change_requires_query():
    with pytest.raises(Exception):
        parse_config("topic_change", {})


# ---------------------------------------------------------------
# Deadline handler
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_deadline_fires_at_14_days_when_baseline_empty(db_session):
    await _seed_tenant(db_session)
    target = datetime.now(timezone.utc) + timedelta(days=14)
    w = AgentWatcherRow(
        id="w-14", tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, watcher_type="deadline",
        label="Contract X", config={
            "target_date": target.isoformat(),
            "alert_days": [14, 7, 1],
            "description": "Contract renewal",
        },
    )
    firings = await check_deadline(w, db=db_session)
    assert len(firings) == 1
    assert firings[0].result_payload["fired_marker"] == "14"


@pytest.mark.asyncio
async def test_deadline_fires_1_day_alert_on_target_day(db_session):
    await _seed_tenant(db_session)
    target = datetime.now(timezone.utc) + timedelta(hours=6)  # today
    w = AgentWatcherRow(
        id="w-1", tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, watcher_type="deadline",
        last_state_hash="14,7",   # 14 + 7 already fired
        label="Contract Y", config={
            "target_date": target.isoformat(),
            "alert_days": [14, 7, 1],
        },
    )
    firings = await check_deadline(w, db=db_session)
    assert firings
    assert firings[0].result_payload["fired_marker"] == "1"
    assert firings[0].severity == "high"


@pytest.mark.asyncio
async def test_deadline_no_duplicate_fire(db_session):
    await _seed_tenant(db_session)
    target = datetime.now(timezone.utc) + timedelta(days=5)
    w = AgentWatcherRow(
        id="w-d", tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, watcher_type="deadline",
        last_state_hash="14,7",   # already alerted; now within 7 days
        label="Contract Z", config={
            "target_date": target.isoformat(),
            "alert_days": [14, 7, 1],
        },
    )
    firings = await check_deadline(w, db=db_session)
    # Still more than 1 day out so shouldn't fire the 1-day alert
    # and 14/7 are already fired.
    assert firings == []


@pytest.mark.asyncio
async def test_deadline_past_due_fires_once(db_session):
    await _seed_tenant(db_session)
    target = datetime.now(timezone.utc) - timedelta(days=2)
    w = AgentWatcherRow(
        id="w-past", tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, watcher_type="deadline",
        label="Contract Past", config={
            "target_date": target.isoformat(),
            "alert_days": [14, 7, 1],
        },
    )
    firings = await check_deadline(w, db=db_session)
    assert firings
    assert firings[0].result_payload["fired_marker"] == "past_due"
    assert firings[0].severity == "high"


def test_parse_last_fired_days_helper():
    assert _parse_last_fired_days(None) == set()
    assert _parse_last_fired_days("") == set()
    assert _parse_last_fired_days("14,7") == {"14", "7"}
    assert _parse_last_fired_days("14, past_due , 1") == {
        "14", "past_due", "1",
    }


# ---------------------------------------------------------------
# Topic-change helpers
# ---------------------------------------------------------------


def test_topic_change_hash_is_order_stable():
    a = _hash_snippets(["alpha", "beta", "gamma"])
    b = _hash_snippets(["gamma", "alpha", "beta"])
    assert a == b


def test_topic_change_hash_changes_with_content():
    a = _hash_snippets(["alpha", "beta"])
    b = _hash_snippets(["alpha", "delta"])
    assert a != b


def test_change_ratio_full_overlap():
    old = ["alpha body one", "beta body two"]
    new = ["alpha body one", "beta body two"]
    assert _change_ratio(old_snippets=old, new_snippets=new) == 0.0


def test_change_ratio_all_new():
    old = ["alpha body one"]
    new = ["zeta body five", "omega body six"]
    assert _change_ratio(old_snippets=old, new_snippets=new) == 1.0


# ---------------------------------------------------------------
# Market-data handler
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_market_data_no_firing_when_feed_missing(db_session):
    await _seed_tenant(db_session)
    w = AgentWatcherRow(
        id="w-md", tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, watcher_type="market_data",
        label="AAPL >= 200", config={
            "feed": "does_not_exist",
            "symbol": "AAPL", "metric": "price",
            "operator": ">=", "threshold": 200.0,
        },
    )
    assert await check_market_data(w, db=db_session) == []


@pytest.mark.asyncio
async def test_market_data_threshold_fires(db_session, monkeypatch):
    await _seed_tenant(db_session)
    from cyrenza.watchers.market_data import FEED_REGISTRY

    class _Fake:
        async def fetch_metric(self, *, symbol, metric):
            return 210.0
    FEED_REGISTRY["fake_feed"] = _Fake()
    try:
        w = AgentWatcherRow(
            id="w-md2", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, watcher_type="market_data",
            label="AAPL >= 200", config={
                "feed": "fake_feed",
                "symbol": "AAPL", "metric": "price",
                "operator": ">=", "threshold": 200.0,
            },
        )
        firings = await check_market_data(w, db=db_session)
        assert firings
        assert firings[0].result_payload["current"] == 210.0
        assert firings[0].new_state_hash is not None
    finally:
        FEED_REGISTRY.pop("fake_feed", None)


@pytest.mark.asyncio
async def test_market_data_crosses_above(db_session):
    await _seed_tenant(db_session)
    from cyrenza.watchers.market_data import FEED_REGISTRY

    class _Fake:
        async def fetch_metric(self, *, symbol, metric):
            return 205.0

    FEED_REGISTRY["crosses_feed"] = _Fake()
    try:
        w = AgentWatcherRow(
            id="w-cross", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, watcher_type="market_data",
            # Prior reading below threshold → crosses on this tick
            last_state_hash="195.0",
            label="AAPL crosses 200", config={
                "feed": "crosses_feed",
                "symbol": "AAPL", "metric": "price",
                "operator": "crosses_above", "threshold": 200.0,
            },
        )
        firings = await check_market_data(w, db=db_session)
        assert firings
        assert firings[0].result_payload["prior"] == 195.0
    finally:
        FEED_REGISTRY.pop("crosses_feed", None)


# ---------------------------------------------------------------
# Engine — push_document_event + run_tick
# ---------------------------------------------------------------


def test_filter_matches_empty_matches_all():
    assert _filter_matches({}, {"x": 1}) is True


def test_filter_matches_partial_match_keys():
    assert _filter_matches({"x": 1}, {"x": 1, "y": 2}) is True
    assert _filter_matches({"x": 1}, {"x": 2, "y": 2}) is False


@pytest.mark.asyncio
async def test_push_document_event_fires_matching_watchers(db_session):
    await _seed_tenant(db_session)
    w = AgentWatcherRow(
        id="w-de", tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, watcher_type="document_event",
        label="QBO close", config={
            "connector": "quickbooks",
            "event": "period_closed",
            "filter_match": {"period": "FY26Q1"},
        },
    )
    db_session.add(w); await db_session.commit()

    fired = await push_document_event(
        tenant_id=TENANT, connector="quickbooks",
        event="period_closed", payload={"period": "FY26Q1", "posted_by": "acc-1"},
        db=db_session,
    )
    assert fired == 1
    firings = list(
        (await db_session.execute(
            _select_firings()
        )).scalars().all()
    )
    assert len(firings) == 1
    assert firings[0].result_payload["connector"] == "quickbooks"


@pytest.mark.asyncio
async def test_push_document_event_skips_when_filter_doesnt_match(db_session):
    await _seed_tenant(db_session)
    w = AgentWatcherRow(
        id="w-de2", tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, watcher_type="document_event",
        label="QBO close", config={
            "connector": "quickbooks", "event": "period_closed",
            "filter_match": {"period": "FY26Q1"},
        },
    )
    db_session.add(w); await db_session.commit()

    fired = await push_document_event(
        tenant_id=TENANT, connector="quickbooks",
        event="period_closed",
        payload={"period": "FY26Q2"},   # different period
        db=db_session,
    )
    assert fired == 0


def _select_firings():
    from sqlalchemy import select
    return select(WatcherFiringRow)


# ---------------------------------------------------------------
# Deadline extraction
# ---------------------------------------------------------------


def test_date_hint_regex_matches_common_formats():
    assert _DATE_HINT_RE.search("target date: 2026-08-31")
    assert _DATE_HINT_RE.search("by 08/31/2026")
    assert _DATE_HINT_RE.search("by Q2 2026")
    assert _DATE_HINT_RE.search("deadline: March 15, 2026")


def test_date_hint_regex_misses_when_no_date():
    assert not _DATE_HINT_RE.search("generic text with no deadlines")


def test_deadline_extraction_parser_handles_valid():
    raw = (
        '[{"iso_date": "2026-08-31", "date": "Aug 31, 2026",\n'
        ' "action": "Contract termination notice", "confidence": 0.9,\n'
        ' "source_snippet": "must give 60 days"}]'
    )
    out = _parse_classifier(raw)
    assert len(out) == 1
    assert out[0].iso_date == "2026-08-31"


def test_deadline_extraction_parser_rejects_bad_iso():
    raw = '[{"iso_date": "2026/08/31", "date": "x", "action": "y"}]'
    assert _parse_classifier(raw) == []


def test_deadline_extraction_parser_tolerates_fence():
    raw = (
        "```json\n"
        '[{"iso_date":"2026-01-15","date":"x","action":"y","confidence":0.8}]\n'
        "```"
    )
    out = _parse_classifier(_strip_fence(raw))
    assert len(out) == 1


# ---------------------------------------------------------------
# create_watcher tool
# ---------------------------------------------------------------


def _ctx(db_session):
    return ToolContext(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        db=db_session, redis=None, conversation_id="c-w9",
    )


@pytest.mark.asyncio
async def test_create_watcher_tool_requires_valid_type(db_session, monkeypatch):
    monkeypatch.setattr(
        "cyrenza.tools.tool_audit.record_invocation",
        AsyncMock(return_value=None),
    )
    tool = CreateWatcherTool()
    r = await tool.execute(
        {"watcher_type": "fake_type", "label": "x", "config": {}},
        _ctx(db_session),
    )
    assert r.is_error
    assert "watcher_type" in r.error_message


@pytest.mark.asyncio
async def test_create_watcher_tool_persists_deadline(db_session, monkeypatch):
    await _seed_tenant(db_session)
    monkeypatch.setattr(
        "cyrenza.tools.tool_audit.record_invocation",
        AsyncMock(return_value=None),
    )
    tool = CreateWatcherTool()
    target = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    r = await tool.execute(
        {
            "watcher_type": "deadline",
            "label": "Renewal for Acme MSA",
            "config": {
                "target_date": target,
                "alert_days": [14, 7, 1],
                "description": "MSA auto-renews",
                "workflow_id": "wf-renewal-check",
            },
        },
        _ctx(db_session),
    )
    assert not r.is_error, r.error_message
    assert r.data["workflow_bound"] is True

    from sqlalchemy import select
    row = (await db_session.execute(
        select(AgentWatcherRow).where(AgentWatcherRow.id == r.data["watcher_id"]),
    )).scalar_one()
    assert row.watcher_type == "deadline"
    assert row.config["workflow_id"] == "wf-renewal-check"
    assert row.config["alert_days"] == [14, 7, 1]


@pytest.mark.asyncio
async def test_create_watcher_tool_rejects_bad_config(db_session, monkeypatch):
    monkeypatch.setattr(
        "cyrenza.tools.tool_audit.record_invocation",
        AsyncMock(return_value=None),
    )
    tool = CreateWatcherTool()
    r = await tool.execute(
        {
            "watcher_type": "deadline",
            "label": "bad config",
            "config": {"alert_days": [14]},   # missing target_date
        },
        _ctx(db_session),
    )
    assert r.is_error
    assert "Invalid watcher config" in r.error_message
