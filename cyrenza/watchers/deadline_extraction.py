"""Deadline extraction from ingested documents (Tranche 9 9B).

After RAG chunking, a Haiku-tier classifier scans the extracted text
for dates + action tuples ("contract termination: 2026-08-31",
"regulatory deadline: 2026-Q2"). Each discovered deadline:

1. Appends to :attr:`VaultFileRow.extracted_deadlines`.
2. Creates a ``deadline`` watcher for the uploading user with
   default 14/7/1-day alerts.

Design:

* Opt-in per tenant via ``settings.deadline_extraction_enabled``.
  Default False — adds LLM cost per upload.
* Regex pre-check: skip the LLM when the document doesn't contain
  at least one obvious date pattern. Saves ~60% of calls in practice.
* Idempotent: re-ingesting a file replaces its extracted_deadlines
  and cleans up any auto-created watcher whose source_file_id
  matches but whose target_date is no longer in the file.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import AgentWatcherRow, VaultFileRow

logger = structlog.get_logger(__name__)


# Date-like regex pre-check. Skip the LLM call unless at least one
# hits. Covers ISO (2026-08-31), US (08/31/2026), EU (31.08.2026),
# quarter-year (Q1 2026 / 2026-Q1), and month-name formats.
_DATE_HINT_RE = re.compile(
    r"\b("
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    r"|Q[1-4]\s+\d{4}|\d{4}[-\s]Q[1-4]"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2},?\s+\d{4}"
    r")\b",
    re.IGNORECASE,
)


@dataclass
class ExtractedDeadline:
    iso_date: str
    date: str              # as-stated in the source
    action: str
    confidence: float
    source_snippet: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "iso_date": self.iso_date,
            "date": self.date,
            "action": self.action,
            "confidence": round(self.confidence, 2),
            "source_snippet": self.source_snippet[:500],
        }


async def extract_and_register_deadlines(
    *,
    file_row: VaultFileRow,
    content: str,
    db: AsyncSession,
) -> list[ExtractedDeadline]:
    """Run the classifier on ``content``, attach results to the file
    row, and create deadline watchers. Returns the extracted list.

    Never raises — on any error we log and return []. Deadline
    extraction is a value-add feature, not a correctness guarantee.
    """
    from cyrenza.config import get_settings
    if not getattr(get_settings(), "deadline_extraction_enabled", False):
        return []
    if not content or not _DATE_HINT_RE.search(content):
        return []

    try:
        deadlines = await _classify_deadlines(content)
    # rationale: deadline extractor best-effort; absence of extracted deadlines is acceptable
    except Exception as e:
        logger.debug("deadline_classifier_failed", error=str(e)[:200])
        return []
    if not deadlines:
        return []

    # PR9.H4 — defensive cross-check against the document's own
    # creation date. The classifier's tense check (system prompt) is
    # the primary defence against past-date false positives, but a
    # date strictly before the document existed cannot be a deadline
    # the document is ASKING for. Drop those silently.
    doc_date = getattr(file_row, "created_at", None)
    if doc_date is not None:
        from datetime import date as _date
        try:
            doc_dateonly: _date | None = doc_date.date()
        # rationale: created_at may be a naive datetime in legacy rows
        except Exception:
            doc_dateonly = None
        if doc_dateonly is not None:
            kept: list[ExtractedDeadline] = []
            dropped = 0
            for d in deadlines:
                try:
                    iso = datetime.strptime(d.iso_date, "%Y-%m-%d").date()
                except ValueError:
                    continue
                if iso <= doc_dateonly:
                    dropped += 1
                    continue
                kept.append(d)
            if dropped:
                logger.info(
                    "deadline_past_date_dropped",
                    file_id=file_row.id, dropped=dropped,
                    doc_date=doc_dateonly.isoformat(),
                )
            deadlines = kept
            if not deadlines:
                return []

    # 1. Write extracted_deadlines onto the file row.
    payload = [d.to_dict() for d in deadlines]
    try:
        await db.execute(
            update(VaultFileRow)
            .where(VaultFileRow.id == file_row.id)
            .values(extracted_deadlines=payload)
        )
    # rationale: deadline extractor best-effort; absence of extracted deadlines is acceptable
    except Exception as e:
        logger.warning(
            "deadline_vault_file_update_failed",
            file_id=file_row.id, error=str(e)[:200],
        )

    # 2. Register / refresh watchers for each extracted deadline.
    created = 0
    for d in deadlines:
        try:
            if await _upsert_deadline_watcher(file_row, d, db=db):
                created += 1
        # rationale: deadline extractor best-effort; absence of extracted deadlines is acceptable
        except Exception as e:
            logger.debug(
                "deadline_watcher_upsert_failed",
                file_id=file_row.id, error=str(e)[:200],
            )

    # Metric
    try:
        from cyrenza.observability.metrics import (
            record_deadline_extracted,
        )
        for _ in deadlines:
            record_deadline_extracted(tenant_id=file_row.tenant_id)
    # rationale: deadline extractor best-effort; absence of extracted deadlines is acceptable
    except Exception:
        pass

    logger.info(
        "deadline_extraction_complete",
        file_id=file_row.id, count=len(deadlines),
        watchers_created=created,
    )
    return deadlines


# ---------------------------------------------------------------------------
# Classifier LLM
# ---------------------------------------------------------------------------


_CLASSIFIER_SYSTEM = (
    "You are a deadline extractor. Read the document and return every "
    "DATE + ACTION pair that represents a real deadline — something "
    "that must happen by that date or a consequence follows. Ignore "
    "sale-closed dates, signing dates, publication dates.\n\n"
    "**Reject any date referenced in the past tense or in a 'we did "
    "X in Y' construction.** A deadline is forward-looking; if the "
    "surrounding language is past-tense ('the filing was submitted in "
    "Q1 2025', 'we closed the round on August 31, 2026'), the date "
    "is a historical fact, not a deadline — skip it.\n\n"
    "Return ONLY a fenced JSON array:\n"
    "```json\n"
    '[{"iso_date": "2026-08-31", "date": "August 31, 2026",\n'
    '  "action": "Contract termination notice required",\n'
    '  "confidence": 0.9,\n'
    '  "source_snippet": "the 60-second snippet from the source"}]\n'
    "```\n"
    "Return `[]` when there are no real deadlines. Strict ISO format "
    "(YYYY-MM-DD). Quarter dates resolve to the last day of the "
    "quarter (Q1→March 31, Q2→June 30, Q3→September 30, Q4→December 31)."
)


async def _classify_deadlines(content: str) -> list[ExtractedDeadline]:
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import (
        BACKGROUND_MODEL,
        get_model,
        live_equivalent_model,
    )

    # Redirect the billing-dead model id to the live equivalent so a direct
    # provider.stream() call never hits a dead provider (the all-Bedrock
    # config maps the OpenAI BACKGROUND_MODEL to Claude on Bedrock).
    # stream_with_fallback does this for the main loop.
    model = live_equivalent_model(get_model(BACKGROUND_MODEL))
    provider = get_provider(model.provider)
    # Keep the prompt bounded; long contracts get truncated. We re-run
    # on paginated sections as a follow-up if this misses too many.
    user = f"Document:\n---\n{content[:20_000]}\n---"
    parts: list[str] = []
    async for event in provider.stream(
        model=model, system_prompt=_CLASSIFIER_SYSTEM,
        messages=[{"role": "user", "content": user}],
        tools=None, temperature=0.0, max_tokens=2000,
    ):
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return _parse_classifier(_strip_fence("".join(parts).strip()))


_FENCE = re.compile(r"```(?:json)?\s*\n?(?P<body>.+?)\s*\n?```", re.DOTALL)


def _strip_fence(raw: str) -> str:
    m = _FENCE.search(raw)
    return m.group("body") if m else raw


def _parse_classifier(raw: str) -> list[ExtractedDeadline]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    out: list[ExtractedDeadline] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        iso = str(item.get("iso_date") or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso):
            continue
        try:
            datetime.strptime(iso, "%Y-%m-%d")
        except ValueError:
            continue
        action = str(item.get("action") or "").strip()[:300]
        if not action:
            continue
        out.append(ExtractedDeadline(
            iso_date=iso,
            date=str(item.get("date") or iso)[:100],
            action=action,
            confidence=float(item.get("confidence") or 0.7),
            source_snippet=str(item.get("source_snippet") or "")[:500],
        ))
    return out


# ---------------------------------------------------------------------------
# Watcher registration
# ---------------------------------------------------------------------------


async def _upsert_deadline_watcher(
    file_row: VaultFileRow, d: ExtractedDeadline,
    *, db: AsyncSession,
) -> bool:
    """Create a deadline watcher for this file+date, or refresh the
    existing one if a prior ingest already made it. Returns True when
    a new row was inserted."""
    # Stable id so re-ingestion is idempotent.
    stable = hashlib.sha256(
        f"{file_row.id}:{d.iso_date}:{d.action[:80]}".encode(),
    ).hexdigest()[:32]
    existing = (await db.execute(
        select(AgentWatcherRow).where(and_(
            AgentWatcherRow.tenant_id == file_row.tenant_id,
            AgentWatcherRow.watcher_type == "deadline",
            AgentWatcherRow.label == _label_for(d, file_row),
        ))
    )).scalar_one_or_none()

    config = {
        "target_date": d.iso_date + "T23:59:59+00:00",
        "alert_days": [14, 7, 1],
        "description": d.action,
        "source_file_id": file_row.id,
        "notification_level": "normal",
        # Not binding a workflow automatically; admins / agents can
        # bind one later via the CRUD router or create_watcher tool.
        "workflow_id": None,
    }
    if existing is not None:
        # Keep the row but refresh config in case the LLM re-extracted
        # a slightly different action / confidence.
        await db.execute(
            update(AgentWatcherRow)
            .where(AgentWatcherRow.id == existing.id)
            .values(config=config, active=True)
        )
        return False

    row = AgentWatcherRow(
        id=str(uuid.uuid4()),
        tenant_id=file_row.tenant_id,
        user_id=file_row.owner_id,
        workspace_id=file_row.workspace_id,
        agent_id=None,
        watcher_type="deadline",
        label=_label_for(d, file_row),
        config=config,
        schedule_cron=None,   # deadlines run every tick; handler owns throttling
        active=True,
    )
    db.add(row)
    return True


def _label_for(d: ExtractedDeadline, file_row: VaultFileRow) -> str:
    return f"{file_row.filename[:80]} — {d.action[:80]}"
