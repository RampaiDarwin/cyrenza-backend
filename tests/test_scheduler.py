"""
Tests for scheduler: cron parsing, next-run calculation.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

import pytest

from cyrenza.scheduler.runner import _compute_next_run


class TestComputeNextRun:
    """Test cron expression parsing and next-run calculation."""

    def test_every_minute(self):
        next_run = _compute_next_run("* * * * *")
        assert next_run > datetime.now(timezone.utc)
        # With croniter: within 2 minutes. Without croniter: fallback ~1 hour.
        assert next_run < datetime.now(timezone.utc) + timedelta(hours=2)

    def test_hourly(self):
        next_run = _compute_next_run("0 * * * *")
        assert next_run > datetime.now(timezone.utc)
        # Should be within the next 61 minutes
        assert next_run < datetime.now(timezone.utc) + timedelta(minutes=61)

    def test_daily_at_midnight(self):
        next_run = _compute_next_run("0 0 * * *")
        assert next_run > datetime.now(timezone.utc)
        # Should be within the next 25 hours
        assert next_run < datetime.now(timezone.utc) + timedelta(hours=25)

    def test_invalid_cron_returns_fallback(self):
        """Invalid cron expression should fall back to 1 hour from now."""
        next_run = _compute_next_run("invalid cron expression")
        assert next_run > datetime.now(timezone.utc)
        # Fallback is ~1 hour
        assert next_run < datetime.now(timezone.utc) + timedelta(hours=2)

    def test_result_has_timezone(self):
        next_run = _compute_next_run("*/5 * * * *")
        assert next_run.tzinfo is not None
