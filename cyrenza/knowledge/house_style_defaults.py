"""Install the default CRE house style for a new firm."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog
import yaml
from sqlalchemy import select

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)

HOUSE_STYLE_PATH = (
    Path(__file__).parent.parent
    / "agents"
    / "definitions"
    / "_defaults"
    / "house_styles"
    / "commercial_real_estate.yaml"
)


@dataclass
class HouseStyleInstallResult:
    tenant_id: str
    installed: bool = False
    skipped_existing: bool = False
    errors: list[str] = field(default_factory=list)


def _load_house_style() -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(HOUSE_STYLE_PATH.read_text()) or {}
        return data if isinstance(data, dict) else None
    # rationale: a missing house-style default must not prevent firm signup
    except Exception as exc:
        logger.warning(
            "cre_house_style_load_failed",
            path=str(HOUSE_STYLE_PATH),
            error=str(exc),
        )
        return None


async def install_house_style_for_tenant(
    tenant_id: str,
    session: AsyncSession,
) -> HouseStyleInstallResult:
    """Idempotently install Cyrenza's CRE house style."""
    from cyrenza.models import FirmHouseStyleRow

    result = HouseStyleInstallResult(tenant_id=tenant_id)
    existing = await session.execute(
        select(FirmHouseStyleRow).where(FirmHouseStyleRow.tenant_id == tenant_id)
    )
    if existing.scalar_one_or_none() is not None:
        result.skipped_existing = True
        return result

    seed = _load_house_style()
    if seed is None:
        result.errors.append("CRE house-style seed is missing or invalid")
        return result

    try:
        session.add(FirmHouseStyleRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            drafting_conventions=seed.get("drafting_conventions") or {},
            boilerplate_disclaimers=seed.get("boilerplate_disclaimers") or {},
            section_label_aliases=seed.get("section_label_aliases") or {},
            preferred_heading_depth=int(seed.get("preferred_heading_depth", 3)),
            preferred_voice=seed.get("preferred_voice") or "third_person_formal",
            preferred_positions=seed.get("preferred_positions") or [],
        ))
        await session.flush()
        result.installed = True
    # rationale: house-style initialization is best-effort during firm signup
    except Exception as exc:
        result.errors.append(f"CRE house-style insert failed: {exc}")
        logger.warning(
            "cre_house_style_insert_failed",
            tenant_id=tenant_id,
            error=str(exc),
        )
    return result
