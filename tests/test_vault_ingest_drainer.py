"""Periodic vault-ingestion re-drainer staleness gate (Phase 4).

The boot-time retry ran once; the scheduler now ticks a re-drainer every 60s.
The gate must re-fire genuinely-stuck rows WITHOUT re-spawning in-flight ingests
(which would double-ingest a file mid-index). These tests lock that gate.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from cyrenza.vault.ingestion_task import _ingestion_row_is_stuck

_NOW = datetime(2026, 6, 9, 12, 0, 0, tzinfo=UTC)
_STUCK_BEFORE = _NOW - timedelta(minutes=15)
_FRESH = _NOW - timedelta(minutes=1)   # newer than the stuck cutoff
_OLD = _NOW - timedelta(minutes=30)    # older than the stuck cutoff


def _row(**kw):
    base = dict(status="pending", next_retry_at=None, started_at=None, created_at=_NOW)
    base.update(kw)
    return SimpleNamespace(**base)


def _stuck(row) -> bool:
    return _ingestion_row_is_stuck(row, now=_NOW, stuck_before=_STUCK_BEFORE)


# --- processing: only stale (crashed) in-flight ingests re-fire ---
def test_fresh_processing_is_not_refired():
    assert _stuck(_row(status="processing", started_at=_FRESH)) is False


def test_stale_processing_is_refired():
    assert _stuck(_row(status="processing", started_at=_OLD)) is True


def test_processing_without_started_at_is_left_alone():
    # just claimed, started_at not yet stamped — let it run
    assert _stuck(_row(status="processing", started_at=None)) is False


# --- pending: only old (never-picked-up) rows re-fire ---
def test_fresh_pending_is_not_refired():
    # a just-uploaded file whose immediate spawn is still in flight
    assert _stuck(_row(status="pending", created_at=_FRESH)) is False


def test_old_pending_is_refired():
    assert _stuck(_row(status="pending", created_at=_OLD)) is True


# --- retrying: respect the next_retry_at backoff ---
def test_retrying_with_elapsed_backoff_refires():
    assert _stuck(_row(status="retrying", next_retry_at=_NOW - timedelta(seconds=1))) is True


def test_retrying_with_future_backoff_waits():
    assert _stuck(_row(status="retrying", next_retry_at=_NOW + timedelta(minutes=5))) is False


def test_retrying_without_backoff_refires():
    assert _stuck(_row(status="retrying", next_retry_at=None)) is True


def test_naive_timestamps_are_handled():
    # SQLite drops tzinfo; the gate must normalise, not crash
    assert _stuck(_row(status="processing", started_at=_OLD.replace(tzinfo=None))) is True
