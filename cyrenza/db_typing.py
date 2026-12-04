"""Small SQLAlchemy typing helpers shared by mutation-heavy services."""

from __future__ import annotations

from typing import Any, Protocol, cast


class RowCountResult(Protocol):
    """The row-count surface returned by SQLAlchemy DML executions."""

    rowcount: int | None


def affected_rows(result: Any) -> int:
    """Return a stable non-negative row count from a DML result."""

    return max(0, int(cast(RowCountResult, result).rowcount or 0))
