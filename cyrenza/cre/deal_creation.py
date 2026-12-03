"""One authoritative CRE Deal-context establishment service.

Assistant-led and minimal fallback entry establish their inputs differently,
but both persist the same Property, Deal-context and optional internal
authority state. This module owns that shared mutation boundary; callers retain
responsibility for user authorization, evidence preservation and document
linking. It does not create the real-world transaction.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text

from cyrenza.cre.professional_work import (
    create_professional_work,
    link_property_to_deal,
)
from cyrenza.cre.taxonomy import (
    ASSET_CLASSES,
    DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES,
    PROFESSIONAL_ASSIGNMENT_SURFACES,
    assert_known_deal_stage,
    assert_known_deal_type,
    assert_known_headline_amount_type,
    initial_deal_stage,
)
from cyrenza.models import (
    DealCriticalDateRow,
    DealOriginRow,
    DealParticipantRow,
    DealRow,
    PropertyRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)


class DealCreationError(ValueError):
    """A proposed authoritative Deal violates a domain creation invariant."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


@dataclass(slots=True)
class AuthoritativeDealCreation:
    deal: DealRow
    property_row: PropertyRow | None
    additional_properties: list[PropertyRow]
    professional_work_id: str | None


async def find_context_establishment_replay(
    session, *, tenant_id: str, workspace_id: str, user_id: str,
    key: str, payload: dict[str,Any],
) -> tuple[DealRow | None,dict[str,str]]:
    """Serialize one supplied operation identity, without guessing from a name."""
    import hashlib
    import json

    from cyrenza.security.purge_lock import require_account_write_access

    await require_account_write_access(session,user_id,tenant_id=tenant_id)
    identity=hashlib.sha256(json.dumps([tenant_id,workspace_id,user_id,key]).encode()).hexdigest()
    fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()
    if session.get_bind().dialect.name=="postgresql":
        lock=int.from_bytes(bytes.fromhex(identity)[:8],"big",signed=True)
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"),{"key":lock})
    row=await session.scalar(select(DealRow).where(
        DealRow.tenant_id==tenant_id,DealRow.workspace_id==workspace_id,
        DealRow.created_by_user_id==user_id,
        DealRow.metadata_["_context_establishment"]["identity"].as_string()==identity,
    ).limit(1))
    receipt={"identity":identity,"payload_sha256":fingerprint}
    if row is not None and (row.metadata_ or {}).get("_context_establishment")!=receipt:
        raise DealCreationError(409,"This instruction retry has different Deal context")
    return row,receipt


async def create_authoritative_deal(
    session: Any,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    payload: Mapping[str, Any],
) -> AuthoritativeDealCreation:
    """Create one authoritative Deal without committing the transaction."""

    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace is None or workspace.tenant_id != tenant_id:
        raise DealCreationError(404, "Workspace not found")

    deal_type = _required_text(payload.get("deal_type"), "Deal type is required")
    try:
        deal_type = assert_known_deal_type(deal_type)
        stage = str(payload.get("stage") or initial_deal_stage(deal_type))
        assert_known_deal_stage(deal_type, stage)
    except ValueError as exc:
        raise DealCreationError(422, str(exc)) from exc

    property_id = _clean_text(payload.get("property_id"))
    property_data = dict(payload.get("property") or {})
    subject_label = _clean_text(payload.get("subject_label"))
    if property_id and property_data:
        raise DealCreationError(422, "Provide either property_id or property, not both")
    if property_data and not _valid_property_payload(property_data):
        raise DealCreationError(
            422, "A new Property requires a name and supported asset class",
        )
    if not (property_id or _valid_property_payload(property_data) or subject_label):
        raise DealCreationError(422, "A Deal requires a Property or a provisional subject")

    additional_property_ids = [
        str(value) for value in list(payload.get("additional_property_ids") or []) if value
    ]
    if len(set(additional_property_ids)) != len(additional_property_ids):
        raise DealCreationError(422, "additional_property_ids must be unique")
    if property_id and property_id in additional_property_ids:
        raise DealCreationError(
            422, "The primary Property cannot also be an additional Property",
        )
    if additional_property_ids and not (property_id or property_data):
        raise DealCreationError(
            422, "A multi-property Deal requires a primary Property",
        )

    property_row = await _property(
        session,
        property_id=property_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
    )
    additional_properties = [
        await _required_property(
            session,
            property_id=value,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
        )
        for value in additional_property_ids
    ]

    property_code = _clean_code(property_data.get("property_code"))
    if property_code and await _property_code_exists(
        session, tenant_id=tenant_id, workspace_id=workspace_id, code=property_code,
    ):
        raise DealCreationError(409, "Property code already exists in this workspace")

    deal_code = _clean_code(payload.get("deal_code"))
    if deal_code and await _deal_code_exists(
        session, tenant_id=tenant_id, workspace_id=workspace_id, code=deal_code,
    ):
        raise DealCreationError(409, "Deal code already exists in this workspace")

    assigned_user_id = _clean_text(payload.get("assigned_user_id")) or user_id
    await _active_workspace_user(
        session,
        user_id=assigned_user_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        message="Deal owner must be an active member of this workspace",
    )

    work_payload = dict(payload.get("professional_work") or {})
    if work_payload:
        assignment_type = _clean_text(work_payload.get("assignment_type"))
        if assignment_type not in PROFESSIONAL_ASSIGNMENT_SURFACES:
            raise DealCreationError(422, "Unsupported initial professional assignment type")
        if not _clean_text(work_payload.get("title")) or not _clean_text(work_payload.get("purpose")):
            raise DealCreationError(422, "Professional Work requires a title and purpose")
        for work_user_id in (
            _clean_text(work_payload.get("owner_user_id")),
            _clean_text(work_payload.get("reviewer_user_id")),
        ):
            if work_user_id:
                await _active_workspace_user(
                    session,
                    user_id=work_user_id,
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    message="Professional Work users must be active members of this workspace",
                )

    workspace_currency = str(
        ((workspace.settings or {}) if workspace else {}).get("default_currency") or "XXX",
    ).upper()
    proposed_currency = str(payload.get("currency") or "XXX").upper()
    property_currency = str(
        (property_row.currency if property_row else property_data.get("currency")) or "XXX",
    ).upper()
    currency = next(
        (value for value in (proposed_currency, property_currency, workspace_currency) if value != "XXX"),
        "XXX",
    )

    headline_amount = payload.get("headline_amount")
    if headline_amount is None and deal_type == "acquisition":
        headline_amount = payload.get("target_price")
    headline_amount_type = _clean_text(payload.get("headline_amount_type"))
    if headline_amount is not None and not headline_amount_type:
        headline_amount_type = DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES[deal_type]
    try:
        headline_amount_type = assert_known_headline_amount_type(
            deal_type, headline_amount_type,
        )
    except ValueError as exc:
        raise DealCreationError(422, str(exc)) from exc
    if headline_amount is not None and currency == "XXX":
        raise DealCreationError(422, "A headline amount requires an established currency")

    if property_data:
        property_row = PropertyRow(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            property_code=property_code,
            name=_required_text(property_data.get("name"), "Property name is required"),
            asset_class=str(property_data["asset_class"]),
            status=str(property_data.get("status") or "active"),
            address_line_1=_clean_text(property_data.get("address_line_1")),
            address_line_2=_clean_text(property_data.get("address_line_2")),
            city=_clean_text(property_data.get("city")),
            region=_clean_text(property_data.get("region")),
            postal_code=_clean_text(property_data.get("postal_code")),
            country_code=(str(property_data.get("country_code") or "").upper() or None),
            gross_leasable_area=_decimal(property_data.get("gross_leasable_area")),
            area_unit=_clean_text(property_data.get("area_unit")),
            currency=currency,
            metadata_=dict(property_data.get("metadata") or {}),
            created_by_user_id=user_id,
        )
        session.add(property_row)
        await session.flush()

    metadata = dict(payload.get("metadata") or {})

    deal = DealRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        property_id=property_row.id if property_row else None,
        deal_code=deal_code,
        name=_required_text(payload.get("name"), "Deal name is required"),
        deal_type=deal_type,
        subject_label=subject_label,
        stage=stage,
        status=str(payload.get("status") or "active"),
        currency=currency,
        headline_amount_type=headline_amount_type,
        headline_amount=_decimal(headline_amount),
        target_price=(
            _decimal(headline_amount)
            if deal_type == "acquisition" and headline_amount is not None else None
        ),
        as_of_date=_date(payload.get("as_of_date")),
        target_close_date=_date(payload.get("target_close_date")),
        assigned_user_id=assigned_user_id,
        metadata_=metadata,
        created_by_user_id=user_id,
    )
    session.add(deal)
    await session.flush()

    origin = dict(payload.get("origin") or {})
    if origin:
        session.add(DealOriginRow(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            deal_id=deal.id,
            channel=_required_text(origin.get("channel"), "Origin channel is required"),
            relationship=_clean_text(origin.get("relationship")),
            reference=_clean_text(origin.get("reference")),
            created_by_user_id=user_id,
        ))
    for position, participant in enumerate(list(payload.get("participants") or [])):
        session.add(DealParticipantRow(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            deal_id=deal.id,
            role=_required_text(participant.get("role"), "Participant role is required"),
            name=_required_text(participant.get("name"), "Participant name is required"),
            position=position,
            created_by_user_id=user_id,
        ))
    for position, critical_date in enumerate(list(payload.get("critical_dates") or [])):
        session.add(DealCriticalDateRow(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            deal_id=deal.id,
            date_type=_required_text(
                critical_date.get("date_type"), "Critical date type is required",
            ),
            date_value=_date(critical_date.get("date")),
            label=_clean_text(critical_date.get("label")),
            position=position,
            created_by_user_id=user_id,
        ))

    if property_row is not None:
        await link_property_to_deal(
            session,
            deal=deal,
            property_row=property_row,
            user_id=user_id,
            role="primary",
            is_primary=True,
        )
    for position, additional in enumerate(additional_properties, start=1):
        await link_property_to_deal(
            session,
            deal=deal,
            property_row=additional,
            user_id=user_id,
            role="included_asset",
            position=position,
        )

    professional_work_id: str | None = None
    if work_payload:
        work = await create_professional_work(
            session,
            deal=deal,
            user_id=user_id,
            assignment_type=str(work_payload["assignment_type"]),
            subject_type=str(work_payload.get("subject_type") or "deal"),
            title=str(work_payload["title"]),
            purpose=str(work_payload["purpose"]),
            instructions=_clean_text(work_payload.get("instructions")),
            scope=dict(work_payload.get("scope") or {}),
            exclusions=list(work_payload.get("exclusions") or []),
            expected_outputs=list(work_payload.get("expected_outputs") or []),
            due_at=_datetime(work_payload.get("due_at")),
            owner_user_id=_clean_text(work_payload.get("owner_user_id")) or assigned_user_id,
            reviewer_user_id=_clean_text(work_payload.get("reviewer_user_id")),
        )
        # Public creation contracts use the canonical workspace-owned Work ID.
        # ``work.id`` is only the Deal compatibility projection and cannot be
        # opened through the canonical /professional-work API.
        professional_work_id = work.id

    return AuthoritativeDealCreation(
        deal=deal,
        property_row=property_row,
        additional_properties=additional_properties,
        professional_work_id=professional_work_id,
    )


def _valid_property_payload(value: Mapping[str, Any]) -> bool:
    return bool(
        _clean_text(value.get("name"))
        and _clean_text(value.get("asset_class")) in ASSET_CLASSES
    )


async def _property(
    session: Any,
    *,
    property_id: str | None,
    tenant_id: str,
    workspace_id: str,
) -> PropertyRow | None:
    if not property_id:
        return None
    return await _required_property(
        session,
        property_id=property_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
    )


async def _required_property(
    session: Any,
    *,
    property_id: str,
    tenant_id: str,
    workspace_id: str,
) -> PropertyRow:
    row = await session.get(PropertyRow, property_id)
    if row is None or row.tenant_id != tenant_id:
        raise DealCreationError(404, "Property not found")
    if row.workspace_id != workspace_id:
        raise DealCreationError(400, "Every Deal Property must be in the same workspace")
    return row


async def _active_workspace_user(
    session: Any,
    *,
    user_id: str,
    tenant_id: str,
    workspace_id: str,
    message: str,
) -> UserRow:
    row = await session.get(UserRow, user_id)
    workspace = await session.get(WorkspaceRow, workspace_id)
    membership = await session.scalar(select(WorkspaceMemberRow).where(
        WorkspaceMemberRow.tenant_id == tenant_id,
        WorkspaceMemberRow.workspace_id == workspace_id,
        WorkspaceMemberRow.user_id == user_id,
    ))
    if (
        row is None
        or row.tenant_id != tenant_id
        or row.status != "active"
        or (membership is None and getattr(workspace, "owner_id", None) != user_id)
    ):
        raise DealCreationError(422, message)
    return row


async def _property_code_exists(
    session: Any, *, tenant_id: str, workspace_id: str, code: str,
) -> bool:
    return bool(await session.scalar(select(PropertyRow.id).where(
        PropertyRow.tenant_id == tenant_id,
        PropertyRow.workspace_id == workspace_id,
        PropertyRow.property_code == code,
    )))


async def _deal_code_exists(
    session: Any, *, tenant_id: str, workspace_id: str, code: str,
) -> bool:
    return bool(await session.scalar(select(DealRow.id).where(
        DealRow.tenant_id == tenant_id,
        DealRow.workspace_id == workspace_id,
        DealRow.deal_code == code,
    )))


def _clean_text(value: Any) -> str | None:
    cleaned = str(value).strip() if value is not None else ""
    return cleaned or None


def _required_text(value: Any, message: str) -> str:
    cleaned = _clean_text(value)
    if not cleaned:
        raise DealCreationError(422, message)
    return cleaned


def _clean_code(value: Any) -> str | None:
    cleaned = _clean_text(value)
    return cleaned.upper() if cleaned else None


def _decimal(value: Any) -> Decimal | None:
    return Decimal(str(value)) if value is not None and str(value).strip() else None


def _date(value: Any) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _datetime(value: Any) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


__all__ = [
    "AuthoritativeDealCreation",
    "DealCreationError",
    "create_authoritative_deal",
]
