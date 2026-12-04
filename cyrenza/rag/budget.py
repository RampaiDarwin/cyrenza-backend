"""Per-firm daily budget for Vault embedding operations.

Pre-remediation, an admin endpoint that reindexes all files in a
workspace was unbounded: a 10 000-file vault would happily spend
whatever it cost to embed every chunk. This module tracks daily token
consumption and rejects requests that exceed the configured cap.

API:

* :func:`check_and_reserve` — pre-flight check called from
  ``async_embed_batch``. Atomically increments ``tokens_used_today`` and
  raises :class:`EmbeddingBudgetExceeded` on overrun.
* :func:`refund` — called when the API call fails so the tokens we
  reserved are returned to the budget.
* :func:`reset_daily_budgets` — scheduler-called at UTC midnight.
* :func:`get_status` — read-only accessor for the admin endpoint.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.models import TenantEmbeddingBudgetRow

logger = structlog.get_logger(__name__)


class EmbeddingBudgetExceeded(RuntimeError):  # noqa: N818 - established public API
    """Raised when an embedding request would exceed a firm's daily cap."""


@dataclass(frozen=True)
class BudgetStatus:
    """Read-only snapshot of a tenant's embedding budget."""

    tenant_id: str
    tokens_used_today: int
    daily_cap_tokens: int
    reset_at_utc: datetime
    enforced: bool = True

    @property
    def remaining_tokens(self) -> int:
        return max(0, self.daily_cap_tokens - self.tokens_used_today)

    @property
    def pct_used(self) -> float:
        if self.daily_cap_tokens <= 0:
            return 0.0
        return round(
            100.0 * self.tokens_used_today / self.daily_cap_tokens, 2,
        )


def _next_utc_midnight(now: datetime) -> datetime:
    """Return the next UTC 00:00:00 strictly after *now*."""
    tomorrow_date = (now + timedelta(days=1)).date()
    return datetime.combine(tomorrow_date, time.min, tzinfo=UTC)


async def _get_or_create(
    db: AsyncSession, tenant_id: str,
) -> TenantEmbeddingBudgetRow:
    row = await db.get(TenantEmbeddingBudgetRow, tenant_id)
    if row is not None:
        return row
    settings = get_settings()
    row = TenantEmbeddingBudgetRow(
        tenant_id=tenant_id,
        tokens_used_today=0,
        daily_cap_tokens=int(
            getattr(settings, "embedding_budget_daily_cap_tokens", 5_000_000)
        ),
        reset_at_utc=_next_utc_midnight(datetime.now(UTC)),
    )
    # Race-safe insert (2026-06-10, found live in the 6b walk): two
    # ingestion tasks for simultaneously-uploaded files both reached this
    # INSERT for a brand-new tenant. The loser's UniqueViolation poisoned
    # its WHOLE session ("transaction has been rolled back...") and killed
    # the ingestion task downstream — the file sat in "processing" forever.
    # A SAVEPOINT confines the failed INSERT; the loser then reads the row
    # the winner created and carries on.
    from sqlalchemy.exc import IntegrityError
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
        return row
    except IntegrityError:
        winner = await db.get(TenantEmbeddingBudgetRow, tenant_id)
        if winner is not None:
            return winner
        raise


async def check_and_reserve(
    tenant_id: str,
    tokens_estimated: int,
    db: AsyncSession,
) -> None:
    """Pre-flight check + reservation.

    Raises :class:`EmbeddingBudgetExceeded` when the reservation would
    exceed the daily cap. Tokens are not reserved in that case.
    """
    if tokens_estimated <= 0:
        return

    row = await _get_or_create(db, tenant_id)
    # Scheduled daily reset happens at UTC midnight; this is a
    # read-side guard that self-heals when the scheduler is late or
    # missing (dev envs without a running scheduler).
    now = datetime.now(UTC)
    if _as_utc_aware(row.reset_at_utc) <= now:
        row.tokens_used_today = 0
        row.reset_at_utc = _next_utc_midnight(now)

    # Capture numeric values now — they're needed in the exception
    # message even after we rollback (which would expire the ORM row
    # and make attribute access re-query the DB).
    used_before = int(row.tokens_used_today or 0)
    cap = int(row.daily_cap_tokens or 0)
    projected = used_before + int(tokens_estimated)

    if projected > cap:
        await db.rollback()
        raise EmbeddingBudgetExceeded(
            f"tenant {tenant_id}: daily embedding cap {cap} would "
            f"be exceeded (used {used_before}, "
            f"wanted {tokens_estimated})"
        )

    row.tokens_used_today = projected
    await db.commit()


async def refund(
    tenant_id: str,
    tokens: int,
    db: AsyncSession,
) -> None:
    """Return previously-reserved tokens. Used when the embedding API
    call fails after the reservation so we don't bill the tenant for
    tokens they never consumed."""
    if tokens <= 0:
        return
    stmt = update(TenantEmbeddingBudgetRow).where(
        TenantEmbeddingBudgetRow.tenant_id == tenant_id,
    ).values(
        tokens_used_today=TenantEmbeddingBudgetRow.tokens_used_today - tokens,
    )
    await db.execute(stmt)
    await db.commit()


async def reset_daily_budgets(db: AsyncSession) -> int:
    """Zero ``tokens_used_today`` on every row whose ``reset_at_utc``
    has passed. Scheduler-called at UTC midnight. Idempotent.

    Returns the number of rows reset.
    """
    now = datetime.now(UTC)
    stmt = select(TenantEmbeddingBudgetRow).where(
        TenantEmbeddingBudgetRow.reset_at_utc <= now,
    )
    rows = (await db.execute(stmt)).scalars().all()
    for row in rows:
        row.tokens_used_today = 0
        row.reset_at_utc = _next_utc_midnight(now)
    if rows:
        await db.commit()
    return len(rows)


async def get_status(
    tenant_id: str, db: AsyncSession,
) -> BudgetStatus:
    """Read-only snapshot used by the admin endpoint."""
    row = await _get_or_create(db, tenant_id)
    return BudgetStatus(
        tenant_id=tenant_id,
        tokens_used_today=int(row.tokens_used_today or 0),
        daily_cap_tokens=int(row.daily_cap_tokens or 0),
        reset_at_utc=_as_utc_aware(row.reset_at_utc),
        enforced=True,
    )


def _as_utc_aware(dt: datetime) -> datetime:
    """SQLite drops tzinfo on write; re-attach UTC for Python comparisons."""
    if dt is None:
        return dt
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
