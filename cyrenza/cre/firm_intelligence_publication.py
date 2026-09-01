"""Deliberate publication of governed firm knowledge.

Final Deal decisions and approved Property performance remain authoritative in
their source workspaces.  They do *not* become Firm Intelligence merely because
they exist.  This module owns the separate act that creates a bounded,
redacted, firm-readable snapshot.

``FirmIntelligenceRecordRow`` is used as the publication envelope because it is
already the tenant-owned store for structured institutional knowledge.  Raw
source identifiers are retained only in ``source_links`` and must never be
returned without re-authorizing the caller against the source workspace/Deal.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import FirmIntelligenceRecordRow

PublicationFamily = Literal["precedent", "performance"]

PUBLICATION_RECORD_TYPES: dict[PublicationFamily, str] = {
    "precedent": "published_precedent",
    "performance": "published_performance",
}
PUBLICATION_FAMILY_BY_TYPE = {
    value: key for key, value in PUBLICATION_RECORD_TYPES.items()
}


class FirmIntelligencePublicationConflictError(ValueError):
    """The same source has already crossed the firm-publication boundary."""


def _json_value(value: Any) -> Any:
    """Freeze a database-derived snapshot into JSON-safe institutional data."""

    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


async def create_firm_publication(
    session: AsyncSession,
    *,
    tenant_id: str,
    publication_workspace_id: str,
    publisher_user_id: str,
    family: PublicationFamily,
    title: str,
    summary: str,
    snapshot: dict[str, Any],
    source_links: dict[str, Any],
    source_key: str,
    deal_type: str | None,
    asset_class: str | None,
    location: dict[str, str | None] | None,
    effective_at: datetime | None,
) -> FirmIntelligenceRecordRow:
    """Create one immutable publication snapshot for an authoritative source.

    Callers must lock and authorize the source before entering this function.
    We still detect an existing source key here so retries cannot silently
    create several public versions.  A future revision must be a deliberate
    supersession operation, not an accidental repeat of this one.
    """

    record_type = PUBLICATION_RECORD_TYPES[family]
    candidates = list((await session.scalars(
        select(FirmIntelligenceRecordRow).where(
            FirmIntelligenceRecordRow.tenant_id == tenant_id,
            FirmIntelligenceRecordRow.record_type == record_type,
        ),
    )).all())
    existing = next(
        (
            row
            for row in candidates
            if str((row.content or {}).get("source_key") or "") == source_key
            and str((row.content or {}).get("publication_status") or "published")
            == "published"
        ),
        None,
    )
    if existing is not None:
        raise FirmIntelligencePublicationConflictError(
            "This source is already published to Firm Intelligence",
        )

    now = datetime.now(UTC)
    place = dict(location or {})
    row = FirmIntelligenceRecordRow(
        tenant_id=tenant_id,
        workspace_id=publication_workspace_id,
        # A publication does not grant access to its source Deal.  Keeping the
        # relational Deal column empty prevents generic serializers and wall
        # scopes from treating publication as source authorization.
        deal_id=None,
        record_type=record_type,
        title=title.strip(),
        summary=summary.strip(),
        content={
            "publication_status": "published",
            "family": family,
            "source_key": source_key,
            "snapshot": _json_value(snapshot),
            "published_at": now.isoformat(),
            "published_by_user_id": publisher_user_id,
        },
        source_links=dict(source_links),
        tags=["firm_publication", family],
        asset_class=asset_class,
        deal_type=deal_type,
        city=place.get("city"),
        region=place.get("region"),
        country_code=place.get("country_code"),
        effective_at=effective_at,
        created_by_user_id=publisher_user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def list_firm_publications(
    session: AsyncSession,
    *,
    tenant_id: str,
    family: PublicationFamily,
) -> list[FirmIntelligenceRecordRow]:
    """Return current publications, never source workspace records."""

    rows = list((await session.scalars(
        select(FirmIntelligenceRecordRow).where(
            FirmIntelligenceRecordRow.tenant_id == tenant_id,
            FirmIntelligenceRecordRow.record_type
            == PUBLICATION_RECORD_TYPES[family],
        ).order_by(
            FirmIntelligenceRecordRow.effective_at.desc(),
            FirmIntelligenceRecordRow.created_at.desc(),
        ),
    )).all())
    return [
        row
        for row in rows
        if str((row.content or {}).get("publication_status") or "published")
        == "published"
    ]


async def get_firm_publication(
    session: AsyncSession,
    *,
    tenant_id: str,
    publication_id: str,
    family: PublicationFamily,
) -> FirmIntelligenceRecordRow | None:
    row = await session.get(FirmIntelligenceRecordRow, publication_id)
    if (
        row is None
        or row.tenant_id != tenant_id
        or row.record_type != PUBLICATION_RECORD_TYPES[family]
        or str((row.content or {}).get("publication_status") or "published")
        != "published"
    ):
        return None
    return row


def publication_snapshot(row: FirmIntelligenceRecordRow) -> dict[str, Any]:
    value = (row.content or {}).get("snapshot")
    return dict(value) if isinstance(value, dict) else {}


def publication_metadata(row: FirmIntelligenceRecordRow) -> dict[str, Any]:
    content = dict(row.content or {})
    return {
        "publication_id": row.id,
        "family": PUBLICATION_FAMILY_BY_TYPE.get(row.record_type),
        "title": row.title,
        "summary": row.summary,
        "deal_type": row.deal_type,
        "asset_class": row.asset_class,
        "location": {
            "city": row.city,
            "region": row.region,
            "country_code": row.country_code,
        },
        "effective_at": row.effective_at,
        "published_at": content.get("published_at") or row.created_at,
        "published_by_user_id": content.get("published_by_user_id"),
    }


__all__ = [
    "FirmIntelligencePublicationConflictError",
    "PUBLICATION_FAMILY_BY_TYPE",
    "PUBLICATION_RECORD_TYPES",
    "PublicationFamily",
    "create_firm_publication",
    "get_firm_publication",
    "list_firm_publications",
    "publication_metadata",
    "publication_snapshot",
]
