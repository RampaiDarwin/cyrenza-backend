"""Deterministic services for durable pre-Deal intake and confirmation."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import structlog
from fastapi import HTTPException
from sqlalchemy import func, or_, select

from cyrenza.cre.deal_creation import DealCreationError, create_authoritative_deal
from cyrenza.cre.deal_documents import link_vault_file_to_deal
from cyrenza.cre.taxonomy import (
    ASSET_CLASSES,
    DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES,
    DEAL_REQUIRED_EVIDENCE,
    DEAL_TYPES,
    PROFESSIONAL_ASSIGNMENT_SURFACES,
    assert_known_deal_stage,
    assert_known_headline_amount_type,
    initial_deal_stage,
)
from cyrenza.models import (
    DealIntakeEventRow,
    DealIntakeFileRow,
    DealIntakeRow,
    DealRow,
    PropertyRow,
    VaultFileRow,
    VaultFolderRow,
)

logger = structlog.get_logger(__name__)

TERMINAL_INTAKE_STATUSES = frozenset({"confirmed", "failed", "cancelled"})

_DOCUMENT_PATTERNS: tuple[tuple[str, tuple[str, ...], Decimal], ...] = (
    ("offering_memorandum", (r"\boffering memorandum\b", r"\boffer memo\b", r"\bom\b"), Decimal("0.95")),
    ("rent_roll", (r"\brent[ _-]?roll\b",), Decimal("0.98")),
    (
        "operating_statement",
        (r"\bt[ _-]?12\b", r"\boperating statement\b", r"\bprofit.{0,3}loss\b", r"\bp&l\b"),
        Decimal("0.93"),
    ),
    ("operating_metrics", (r"\boperating metrics\b", r"\bproperty performance\b", r"\bSTR report\b"), Decimal("0.88")),
    ("unit_mix", (r"\bunit mix\b",), Decimal("0.94")),
    ("lease_amendment", (r"\blease amendment\b", r"\bamendment.*lease\b"), Decimal("0.94")),
    ("lease_proposal", (r"\blease proposal\b", r"\bleasing proposal\b"), Decimal("0.94")),
    ("heads_of_terms", (r"\bheads? of terms\b", r"\blease terms?\b"), Decimal("0.92")),
    ("lease", (r"\blease\b",), Decimal("0.82")),
    ("tax_statement", (r"\bproperty tax\b", r"\btax statement\b"), Decimal("0.90")),
    ("insurance", (r"\binsurance\b",), Decimal("0.88")),
    ("appraisal", (r"\bappraisal\b", r"\bvaluation report\b"), Decimal("0.91")),
    ("environmental", (r"\benvironmental\b", r"\bphase[ _-]?i\b"), Decimal("0.90")),
    ("property_condition", (r"\bproperty condition\b", r"\bpca\b"), Decimal("0.90")),
    ("title", (r"\btitle\b",), Decimal("0.82")),
    ("survey", (r"\bsurvey\b",), Decimal("0.82")),
    ("zoning_report", (r"\bzoning report\b", r"\bzoning letter\b"), Decimal("0.90")),
    ("purchase_sale_agreement", (r"\bpurchase and sale agreement\b", r"\bpsa\b"), Decimal("0.93")),
    ("loan_agreement", (r"\bloan agreement\b", r"\bcredit agreement\b"), Decimal("0.94")),
    ("loan_statement", (r"\bloan statement\b", r"\bpayoff statement\b"), Decimal("0.91")),
    ("lender_term_sheet", (r"\blender term sheet\b", r"\bdebt term sheet\b"), Decimal("0.93")),
    ("borrower_financials", (r"\bborrower financials?\b", r"\bsponsor financials?\b"), Decimal("0.88")),
    ("default_notice", (r"\bdefault notice\b", r"\bnotice of default\b"), Decimal("0.95")),
    ("covenant_compliance", (r"\bcovenant compliance\b", r"\bcompliance certificate\b"), Decimal("0.94")),
    (
        "modification_proposal",
        (r"\bmodification proposal\b", r"\bforbearance proposal\b", r"\bworkout proposal\b"),
        Decimal("0.94"),
    ),
    ("construction_budget", (r"\bconstruction budget\b", r"\bdevelopment budget\b"), Decimal("0.91")),
    (
        "development_programme",
        (r"\bdevelopment programme\b", r"\bconstruction schedule\b", r"\bdevelopment schedule\b"),
        Decimal("0.90"),
    ),
    ("draw_report", (r"\bdraw report\b", r"\bdraw request\b", r"\bpayment application\b"), Decimal("0.90")),
    ("leasing_report", (r"\bleasing report\b", r"\babsorption report\b"), Decimal("0.90")),
    ("capital_plan", (r"\bcapital plan\b", r"\bcapex plan\b"), Decimal("0.91")),
    ("sale_bids", (r"\bsale bids?\b", r"\bbid comparison\b", r"\bbest and final\b"), Decimal("0.90")),
    ("broker_correspondence", (r"\bbroker correspondence\b", r"\bbroker email\b"), Decimal("0.84")),
)

_VERSION_SENSITIVE_KINDS = frozenset(
    {
        "offering_memorandum",
        "rent_roll",
        "operating_statement",
        "appraisal",
        "construction_budget",
        "development_programme",
        "loan_statement",
        "capital_plan",
        "sale_bids",
    }
)

_DEAL_TYPE_KIND_SCORES: dict[str, dict[str, int]] = {
    "acquisition": {
        "offering_memorandum": 6,
        "purchase_sale_agreement": 5,
        "environmental": 1,
        "property_condition": 1,
        "title": 1,
    },
    "refinance": {"loan_statement": 5, "loan_agreement": 2, "appraisal": 2},
    "debt_placement": {
        "lender_term_sheet": 6,
        "borrower_financials": 4,
        "loan_agreement": 2,
    },
    "development": {
        "construction_budget": 6,
        "development_programme": 5,
        "draw_report": 4,
        "zoning_report": 2,
    },
    "lease_transaction": {
        "lease_proposal": 6,
        "heads_of_terms": 6,
        "broker_correspondence": 1,
    },
    "disposition": {"sale_bids": 7, "broker_correspondence": 1},
    "workout": {
        "default_notice": 7,
        "modification_proposal": 7,
        "covenant_compliance": 4,
    },
    "asset_review": {"capital_plan": 5, "leasing_report": 3},
}

_ASSET_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("data_center", (r"\bdata cent(?:er|re)\b",)),
    ("self_storage", (r"\bself[ -]?storage\b",)),
    ("mixed_use", (r"\bmixed[ -]?use\b",)),
    ("multifamily", (r"\bmultifamily\b", r"\bmulti-family\b", r"\bapartments?\b")),
    ("hospitality", (r"\bhospitality\b", r"\bhotel\b", r"\bresort\b")),
    ("logistics", (r"\blogistics\b", r"\bdistribution cent(?:er|re)\b")),
    ("industrial", (r"\bindustrial\b", r"\bwarehouse\b")),
    ("retail", (r"\bretail\b", r"\bshopping cent(?:er|re)\b", r"\bmall\b")),
    ("office", (r"\boffice\b",)),
    ("land", (r"\bdevelopment land\b", r"\bvacant land\b")),
)

_DEAL_TYPE_LABELS = {
    "acquisition": "Acquisition",
    "refinance": "Refinance",
    "debt_placement": "Debt Placement",
    "development": "Development",
    "lease_transaction": "Lease Transaction",
    "disposition": "Disposition",
    "workout": "Workout",
    "asset_review": "Asset Review",
}


async def intake_file_rows(
    session: Any,
    intake_id: str,
) -> list[tuple[DealIntakeFileRow, VaultFileRow]]:
    """Load intake files with their canonical Vault records."""
    rows = (
        await session.execute(
            select(DealIntakeFileRow, VaultFileRow)
            .join(VaultFileRow, VaultFileRow.id == DealIntakeFileRow.vault_file_id)
            .where(DealIntakeFileRow.intake_id == intake_id)
            .order_by(DealIntakeFileRow.created_at)
        )
    ).all()
    return list(rows)


def classify_filename(filename: str) -> tuple[str, Decimal, bool, str | None]:
    normalized = re.sub(r"[._-]+", " ", filename.lower())
    for document_kind, patterns, confidence in _DOCUMENT_PATTERNS:
        if any(re.search(pattern, normalized) for pattern in patterns):
            return document_kind, confidence, False, None
    return (
        "other",
        Decimal("0.3500"),
        True,
        "Document type could not be determined from the available evidence",
    )


async def append_intake_event(
    session,
    *,
    intake: DealIntakeRow,
    event_type: str,
    payload: dict[str, Any] | None = None,
) -> DealIntakeEventRow:
    sequence = (
        int(
            await session.scalar(
                select(func.coalesce(func.max(DealIntakeEventRow.sequence), 0)).where(
                    DealIntakeEventRow.intake_id == intake.id,
                )
            )
            or 0
        )
        + 1
    )
    row = DealIntakeEventRow(
        tenant_id=intake.tenant_id,
        workspace_id=intake.workspace_id,
        intake_id=intake.id,
        sequence=sequence,
        event_type=event_type,
        payload=payload or {},
    )
    session.add(row)
    await session.flush()
    return row


async def refresh_intake_summary(session, intake: DealIntakeRow) -> None:
    rows = list(
        (
            await session.scalars(
                select(DealIntakeFileRow)
                .where(DealIntakeFileRow.intake_id == intake.id)
                .order_by(DealIntakeFileRow.created_at)
            )
        ).all()
    )
    by_kind: dict[str, int] = {}
    attention: list[dict[str, Any]] = []
    for row in rows:
        kind = row.document_kind or "unclassified"
        by_kind[kind] = by_kind.get(kind, 0) + 1
        # Document classification and interpretation attention belongs to the
        # resulting Deal context. It must not turn Assistant-led context establishment
        # into a client-operated document-processing form.
    intake.document_summary = {
        "file_count": len(rows),
        "by_document_kind": by_kind,
        "duplicate_count": sum(row.is_duplicate for row in rows),
        "unclassified_count": sum(row.document_kind in {None, "other"} for row in rows),
        "possible_version_groups": [
            {"document_kind": kind, "count": count}
            for kind, count in sorted(by_kind.items())
            if count > 1 and kind in _VERSION_SENSITIVE_KINDS
        ],
        "missing_expected_evidence": _missing_expected_evidence(
            str((intake.proposal or {}).get("deal_type") or ""),
            set(by_kind),
        ),
    }
    intake.attention_items = attention


async def derive_intake_proposal(
    session: Any,
    *,
    intake: DealIntakeRow,
) -> dict[str, Any]:
    """Derive reviewable CRE identity facts without making them authoritative.

    The user still confirms every proposal. This deterministic pass uses source
    metadata first, filenames second, and readable evidence text third. It does
    not call a model, create a Property, or mutate Deal state.
    """
    source_rows = await intake_file_rows(session, intake.id)
    metadata: dict[str, Any] = {}
    filenames: list[tuple[str | None, str]] = []
    evidence_text: list[str] = []
    for intake_file, vault_file in source_rows:
        metadata = _deep_merge(metadata, dict(vault_file.metadata_ or {}))
        metadata = _deep_merge(metadata, dict(intake_file.metadata_ or {}))
        filenames.append((intake_file.document_kind, vault_file.filename))
    flattened = _flatten_mapping(metadata)

    property_name = _metadata_text(
        flattened,
        "property_name",
        "property.name",
        "asset_name",
    ) or _property_name_from_filenames(filenames)
    deal_type = _metadata_deal_type(flattened) or _infer_deal_type(
        source_rows,
        " ".join(filename for _, filename in filenames),
    )
    asset_class = _metadata_asset_class(flattened)

    # A primary source may contain the identity facts missing from metadata and
    # filenames. Bound reads tightly and fail open because newly uploaded files
    # may still be in quarantine when the first proposal is requested.
    if not all((property_name, deal_type, asset_class)):
        evidence_text = await _read_intake_identity_text(source_rows)
        joined_text = "\n".join(evidence_text)
        property_name = property_name or _property_name_from_text(joined_text)
        deal_type = deal_type or _infer_deal_type(source_rows, joined_text)
        asset_class = asset_class or _asset_class_from_text(joined_text)

    currency = _metadata_currency(flattened)
    headline_amount = _metadata_decimal(
        flattened,
        "target_price",
        "asking_price",
        "purchase_price",
        "financing_request",
        "requested_loan_amount",
    )
    area = _metadata_decimal(
        flattened,
        "gross_leasable_area",
        "gross_lettable_area",
        "gla",
        "nla",
        "rentable_area",
        "total_area",
    )
    area_unit = _metadata_area_unit(flattened)
    fact_text = "\n".join(evidence_text)
    if fact_text:
        extracted_price, extracted_currency = _price_from_text(fact_text)
        headline_amount = headline_amount if headline_amount is not None else extracted_price
        currency = currency or extracted_currency
        extracted_area, extracted_unit = _area_from_text(fact_text)
        area = area if area is not None else extracted_area
        area_unit = area_unit or extracted_unit

    property_payload: dict[str, Any] = {}
    _set_if(property_payload, "name", property_name)
    _set_if(property_payload, "asset_class", asset_class)
    for target, aliases in {
        "city": ("city", "property.city", "location.city"),
        "region": ("region", "state", "province", "property.region"),
        "country_code": ("country_code", "property.country_code"),
    }.items():
        _set_if(property_payload, target, _metadata_text(flattened, *aliases))
    _set_if(property_payload, "gross_leasable_area", area)
    _set_if(property_payload, "area_unit", area_unit)
    _set_if(property_payload, "currency", currency)

    proposal: dict[str, Any] = {}
    _set_if(proposal, "deal_type", deal_type)
    if deal_type:
        proposal["stage"] = initial_deal_stage(deal_type)
        _set_if(
            proposal,
            "headline_amount_type",
            DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES[deal_type],
        )
    _set_if(proposal, "currency", currency)
    _set_if(proposal, "headline_amount", headline_amount)
    if deal_type == "acquisition":
        _set_if(proposal, "target_price", headline_amount)
    _set_if(
        proposal,
        "as_of_date",
        _metadata_text(flattened, "as_of_date", "valuation_date"),
    )
    _set_if(
        proposal,
        "target_close_date",
        _metadata_text(flattened, "target_close_date", "closing_date"),
    )
    if property_payload:
        proposal["property"] = property_payload
    if property_name and deal_type:
        proposal["name"] = f"{property_name} {_DEAL_TYPE_LABELS[deal_type]}"
    return proposal


def proposal_is_complete(proposal: dict[str, Any]) -> bool:
    property_data = proposal.get("property") or {}
    subject_ready = bool(
        proposal.get("property_id")
        or str(proposal.get("subject_label") or "").strip()
        or all(
            (
                str(property_data.get("name") or "").strip(),
                str(property_data.get("asset_class") or "").strip() in ASSET_CLASSES,
            )
        )
    )
    deal_type = str(proposal.get("deal_type") or "").strip()
    if not (subject_ready and str(proposal.get("name") or "").strip() and deal_type in DEAL_TYPES):
        return False
    try:
        assert_known_deal_stage(
            deal_type,
            str(proposal.get("stage") or initial_deal_stage(deal_type)),
        )
        headline_amount_type = assert_known_headline_amount_type(
            deal_type,
            _clean_text(proposal.get("headline_amount_type")),
        )
    except ValueError:
        return False
    if proposal.get("headline_amount") is not None:
        if headline_amount_type is None:
            return False
        if str(proposal.get("currency") or "XXX").upper() == "XXX":
            return False
    duplicate_candidates = list(proposal.get("duplicate_candidates") or [])
    if duplicate_candidates and proposal.get("duplicate_resolution") != "create_new":
        return False
    professional_work = proposal.get("professional_work")
    if professional_work:
        if not isinstance(professional_work, dict):
            return False
        if professional_work.get("assignment_type") not in PROFESSIONAL_ASSIGNMENT_SURFACES:
            return False
        if not all(str(professional_work.get(key) or "").strip() for key in ("title", "purpose")):
            return False
    return True


async def attach_vault_file(
    session,
    *,
    intake: DealIntakeRow,
    vault_file: VaultFileRow,
    source_provider: str,
    source_reference: str | None,
    source_path: str | None,
    metadata: dict[str, Any] | None,
) -> DealIntakeFileRow:
    existing = await session.scalar(
        select(DealIntakeFileRow).where(
            DealIntakeFileRow.intake_id == intake.id,
            DealIntakeFileRow.vault_file_id == vault_file.id,
        )
    )
    if existing:
        return existing

    incoming_mode = "local" if source_provider == "local" else "connected"
    if intake.evidence_mode == "none":
        intake.evidence_mode = incoming_mode
    elif intake.evidence_mode != incoming_mode:
        intake.evidence_mode = "mixed"

    document_kind, confidence, requires_confirmation, reason = classify_filename(
        vault_file.filename,
    )
    duplicate = False
    if vault_file.content_hash:
        duplicate = bool(
            await session.scalar(
                select(DealIntakeFileRow.id)
                .join(VaultFileRow, VaultFileRow.id == DealIntakeFileRow.vault_file_id)
                .where(
                    DealIntakeFileRow.intake_id == intake.id,
                    VaultFileRow.content_hash == vault_file.content_hash,
                )
                .limit(1)
            )
        )
    if duplicate:
        requires_confirmation = False
        reason = "Exact duplicate ignored while establishing Deal context"

    row = DealIntakeFileRow(
        tenant_id=intake.tenant_id,
        workspace_id=intake.workspace_id,
        intake_id=intake.id,
        vault_file_id=vault_file.id,
        source_provider=source_provider,
        source_reference=source_reference,
        source_path=source_path,
        document_kind=document_kind,
        classification_confidence=confidence,
        is_duplicate=duplicate,
        requires_confirmation=requires_confirmation,
        attention_reason=reason,
        metadata_=metadata or {},
    )
    session.add(row)
    intake.status = "receiving"
    await session.flush()
    await append_intake_event(
        session,
        intake=intake,
        event_type="file_received",
        payload={"vault_file_id": vault_file.id, "filename": vault_file.filename},
    )
    await append_intake_event(
        session,
        intake=intake,
        event_type=("attention_required" if requires_confirmation else "document_classified"),
        payload={
            "intake_file_id": row.id,
            "filename": vault_file.filename,
            "document_kind": document_kind,
            "confidence": float(confidence),
            "reason": reason,
        },
    )
    await refresh_intake_summary(session, intake)
    return row


async def prepare_intake(
    session,
    *,
    intake: DealIntakeRow,
    proposal_updates: dict[str, Any] | None = None,
    emit_started: bool = True,
) -> None:
    if emit_started:
        await begin_intake_preparation(session, intake=intake)
    current = dict(intake.proposal or {})
    if proposal_updates:
        automatic_match = dict(current.get("property_match") or {}).get("mode") == "automatic"
        if automatic_match and "property" in proposal_updates and "property_id" not in proposal_updates:
            current.pop("property_id", None)
            current.pop("property_match", None)
        current = _deep_merge(current, proposal_updates)
    inferred = await derive_intake_proposal(session, intake=intake)
    # Source-derived values fill blanks; explicit user edits always win.
    intake.proposal = _deep_merge(inferred, current)
    await refresh_intake_summary(session, intake)
    property_id, property_attention = await _match_existing_property(
        session,
        intake=intake,
        proposal=dict(intake.proposal or {}),
    )
    if property_id:
        intake.proposal = {
            **dict(intake.proposal or {}),
            "property_id": property_id,
            "property_match": {"mode": "automatic", "property_id": property_id},
        }
    elif property_attention:
        intake.attention_items = [
            *list(intake.attention_items or []),
            property_attention,
        ]
    proposal = dict(intake.proposal or {})
    deal_type = str(proposal.get("deal_type") or "")
    if deal_type in DEAL_TYPES:
        proposal.setdefault("stage", initial_deal_stage(deal_type))
        if proposal.get("headline_amount") is not None:
            proposal.setdefault(
                "headline_amount_type",
                DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES[deal_type],
            )
        proposal.setdefault("assigned_user_id", intake.created_by_user_id)
    duplicates = await _find_duplicate_deals(session, intake=intake, proposal=proposal)
    if duplicates:
        proposal["duplicate_candidates"] = duplicates
    else:
        proposal.pop("duplicate_candidates", None)
        proposal.pop("duplicate_resolution", None)
    intake.proposal = proposal
    intake.proposal_version = int(intake.proposal_version or 0) + 1
    intake.status = (
        "ready_for_confirmation"
        if proposal_is_complete(intake.proposal) and not intake.attention_items
        else "needs_user_input"
    )
    await append_intake_event(
        session,
        intake=intake,
        event_type="proposal_ready",
        payload={
            "status": intake.status,
            "document_summary": intake.document_summary,
            "attention_count": len(intake.attention_items),
            "identified_property": ((intake.proposal or {}).get("property") or {}).get("name"),
            "identified_deal_type": (intake.proposal or {}).get("deal_type"),
        },
    )


async def begin_intake_preparation(session, *, intake: DealIntakeRow) -> None:
    """Persistable start state for clients already listening to Intake SSE."""
    intake.status = "processing"
    await append_intake_event(
        session,
        intake=intake,
        event_type="extraction_started",
        payload={},
    )


async def confirm_intake(
    session,
    *,
    intake: DealIntakeRow,
    user_id: str,
) -> tuple[
    DealRow,
    PropertyRow | None,
    list[tuple[Any, VaultFileRow, Any | None]],
    str | None,
]:
    if intake.confirmed_deal_id:
        deal = await session.get(DealRow, intake.confirmed_deal_id)
        if deal is None:
            raise HTTPException(409, "Confirmed Deal no longer exists")
        confirmed_property = await session.get(PropertyRow, deal.property_id) if deal.property_id else None
        existing_work_id = _clean_text((deal.metadata_ or {}).get("intake_professional_work_id"))
        return deal, confirmed_property, [], existing_work_id
    if intake.status not in {"ready_for_confirmation", "needs_user_input"}:
        raise HTTPException(409, "Deal intake is not ready for confirmation")
    if intake.attention_items:
        raise HTTPException(409, "Resolve the Deal intake attention items before confirmation")
    proposal = dict(intake.proposal or {})
    if not proposal_is_complete(proposal):
        raise HTTPException(422, "Complete the Deal identity and resolve material uncertainty")

    duplicate_candidates = list(proposal.get("duplicate_candidates") or [])
    if duplicate_candidates and proposal.get("duplicate_resolution") != "create_new":
        raise HTTPException(409, "Choose the existing Deal or explicitly create a separate Deal")

    property_id = proposal.get("property_id")
    if not property_id:
        property_id, property_attention = await _match_existing_property(
            session,
            intake=intake,
            proposal=proposal,
        )
        if property_attention:
            raise HTTPException(
                409,
                "More than one existing Property matches this Deal; select one before confirmation",
            )
    creation_payload = dict(proposal)
    if property_id:
        creation_payload["property_id"] = str(property_id)
        creation_payload.pop("property", None)
    try:
        creation = await create_authoritative_deal(
            session,
            tenant_id=intake.tenant_id,
            workspace_id=intake.workspace_id,
            user_id=user_id,
            payload=creation_payload,
        )
    except DealCreationError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    deal = creation.deal
    property_row = creation.property_row
    professional_work_id = creation.professional_work_id
    deal_type = deal.deal_type

    source_folder = await _create_deal_folders(
        session,
        intake=intake,
        property_row=property_row,
        deal=deal,
        owner_id=user_id,
    )
    deal.metadata_ = {
        **dict(deal.metadata_ or {}),
        "vault_source_folder_id": source_folder.id,
    }

    if professional_work_id:
        deal.metadata_ = {
            **dict(deal.metadata_ or {}),
            "intake_professional_work_id": professional_work_id,
        }

    intake_files = list(
        (
            await session.scalars(
                select(DealIntakeFileRow)
                .where(DealIntakeFileRow.intake_id == intake.id)
                .order_by(DealIntakeFileRow.created_at)
            )
        ).all()
    )
    linked: list[tuple[Any, VaultFileRow, Any | None]] = []
    from cyrenza.models import UserRow
    confirming_user = await session.get(UserRow, user_id)
    if (
        confirming_user is None
        or confirming_user.tenant_id != intake.tenant_id
        or confirming_user.status != "active"
    ):
        raise HTTPException(403, "The confirming professional is no longer active")
    for intake_file in intake_files:
        vault_file = await session.get(VaultFileRow, intake_file.vault_file_id)
        if vault_file is None:
            raise HTTPException(409, "Deal intake evidence no longer exists in Vault")
        if intake_file.source_provider == "local":
            vault_file.folder_id = (
                await _source_path_folder(
                    session,
                    intake=intake,
                    source_folder=source_folder,
                    source_path=intake_file.source_path,
                    owner_id=user_id,
                )
            ).id
        if intake_file.is_duplicate or not intake_file.document_kind:
            continue
        document, vault_file = await link_vault_file_to_deal(
            session,
            deal=deal,
            vault_file_id=intake_file.vault_file_id,
            document_kind=intake_file.document_kind,
            linked_by_user_id=user_id,
            linked_by_tenant_role=confirming_user.role,
            metadata={
                "deal_intake_id": intake.id,
                "source_provider": intake_file.source_provider,
                "source_reference": intake_file.source_reference,
                "source_path": intake_file.source_path,
            },
            allow_quarantined=True,
        )
        from cyrenza.cre.document_processing import enqueue_ready_deal_document

        processing_run = await enqueue_ready_deal_document(
            session,
            document=document,
            vault_file=vault_file,
        )
        linked.append((document, vault_file, processing_run))

    kinds = {row.document_kind for row in intake_files if not row.is_duplicate}
    deal.metadata_ = {
        **dict(deal.metadata_ or {}),
        "missing_evidence": _missing_expected_evidence(deal_type, kinds),
    }
    intake.status = "confirmed"
    intake.confirmed_deal_id = deal.id
    intake.completed_at = datetime.now(UTC)
    await append_intake_event(
        session,
        intake=intake,
        event_type="confirmation_completed",
        payload={"deal_id": deal.id, "property_id": property_row.id if property_row else None},
    )
    await session.flush()
    return deal, property_row, linked, professional_work_id


async def _create_deal_folders(
    session,
    *,
    intake: DealIntakeRow,
    property_row: PropertyRow | None,
    deal: DealRow,
    owner_id: str,
) -> VaultFolderRow:
    if property_row is not None:
        root = await _ensure_folder(session, intake, "Properties", None, owner_id)
        property_folder = await _ensure_folder(
            session,
            intake,
            property_row.name,
            root,
            owner_id,
            entity_type="property",
            entity_id=property_row.id,
            disambiguator=property_row.property_code or property_row.id[:8],
        )
        deals_folder = await _ensure_folder(session, intake, "Deals", property_folder, owner_id)
    else:
        deals_folder = await _ensure_folder(session, intake, "Deals", None, owner_id)
    deal_folder = await _ensure_folder(
        session,
        intake,
        deal.name,
        deals_folder,
        owner_id,
        entity_type="deal",
        entity_id=deal.id,
        disambiguator=deal.deal_code or deal.id[:8],
    )
    source_folder = await _ensure_folder(session, intake, "Source Documents", deal_folder, owner_id)
    await _ensure_folder(session, intake, "Outputs", deal_folder, owner_id)
    return source_folder


async def _ensure_folder(
    session,
    intake: DealIntakeRow,
    name: str,
    parent: VaultFolderRow | None,
    owner_id: str,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    disambiguator: str | None = None,
) -> VaultFolderRow:
    scope = [
        VaultFolderRow.tenant_id == intake.tenant_id,
        VaultFolderRow.workspace_id == intake.workspace_id,
        VaultFolderRow.deleted_at.is_(None),
    ]
    identity = (
        [
            VaultFolderRow.entity_type == entity_type,
            VaultFolderRow.entity_id == entity_id,
        ]
        if entity_type and entity_id
        else [
            VaultFolderRow.parent_id == (parent.id if parent else None),
            func.lower(VaultFolderRow.name) == name.lower(),
        ]
    )
    existing = await session.scalar(
        select(VaultFolderRow).where(
            *scope,
            *identity,
        )
    )
    if existing:
        return existing
    display_name = name
    if entity_type and entity_id:
        same_name = await session.scalar(
            select(VaultFolderRow.id).where(
                *scope,
                VaultFolderRow.parent_id == (parent.id if parent else None),
                func.lower(VaultFolderRow.name) == name.lower(),
            )
        )
        if same_name:
            display_name = f"{name} · {disambiguator or entity_id[:8]}"
    path = f"{parent.path}/{display_name}" if parent else display_name
    row = VaultFolderRow(
        tenant_id=intake.tenant_id,
        workspace_id=intake.workspace_id,
        parent_id=parent.id if parent else None,
        name=display_name,
        path=path,
        owner_id=owner_id,
        access_level="workspace",
        allowed_users=[],
        entity_type=entity_type,
        entity_id=entity_id,
    )
    session.add(row)
    await session.flush()
    return row


async def _match_existing_property(
    session: Any,
    *,
    intake: DealIntakeRow,
    proposal: dict[str, Any],
) -> tuple[str | None, dict[str, Any] | None]:
    """Find an existing Property only when identity is safe to infer."""
    if proposal.get("property_id"):
        return str(proposal["property_id"]), None
    property_data = dict(proposal.get("property") or {})
    property_code = _clean_code(property_data.get("property_code"))
    name = _clean_text(property_data.get("name"))
    asset_class = _clean_text(property_data.get("asset_class"))
    city = _clean_text(property_data.get("city"))
    country_code = _clean_text(property_data.get("country_code"))
    filters = [
        PropertyRow.tenant_id == intake.tenant_id,
        PropertyRow.workspace_id == intake.workspace_id,
    ]
    if property_code:
        filters.append(
            func.lower(PropertyRow.property_code) == property_code.lower(),
        )
    elif name and asset_class and (city or country_code):
        filters.extend(
            [
                func.lower(PropertyRow.name) == name.lower(),
                func.lower(PropertyRow.asset_class) == asset_class.lower(),
            ]
        )
        if city:
            filters.append(func.lower(PropertyRow.city) == city.lower())
        if country_code:
            filters.append(
                func.lower(PropertyRow.country_code) == country_code.lower(),
            )
    else:
        return None, None
    candidates = list((await session.scalars(select(PropertyRow).where(*filters).limit(3))).all())
    if len(candidates) == 1:
        return candidates[0].id, None
    if len(candidates) > 1:
        return None, {
            "reason": "More than one existing Property matches the proposed Deal",
            "kind": "property_match",
            "property_candidate_ids": [row.id for row in candidates],
        }
    return None, None


async def _find_duplicate_deals(
    session: Any,
    *,
    intake: DealIntakeRow,
    proposal: dict[str, Any],
) -> list[dict[str, Any]]:
    """Find likely transaction duplicates without confusing them with Property reuse."""
    deal_type = _clean_text(proposal.get("deal_type"))
    name = _clean_text(proposal.get("name"))
    property_id = _clean_text(proposal.get("property_id"))
    if deal_type not in DEAL_TYPES or not (name or property_id):
        return []
    identity = []
    if property_id:
        identity.append(DealRow.property_id == property_id)
    if name:
        identity.append(func.lower(DealRow.name) == name.lower())
    rows = list(
        (
            await session.scalars(
                select(DealRow)
                .where(
                    DealRow.tenant_id == intake.tenant_id,
                    DealRow.workspace_id == intake.workspace_id,
                    DealRow.deal_type == deal_type,
                    DealRow.status.in_(("active", "on_hold")),
                    or_(*identity),
                )
                .order_by(DealRow.updated_at.desc())
                .limit(5)
            )
        ).all()
    )
    return [
        {
            "deal_id": row.id,
            "name": row.name,
            "deal_type": row.deal_type,
            "stage": row.stage,
            "property_id": row.property_id,
            "updated_at": row.updated_at.isoformat(),
        }
        for row in rows
    ]


async def _source_path_folder(
    session,
    *,
    intake: DealIntakeRow,
    source_folder: VaultFolderRow,
    source_path: str | None,
    owner_id: str,
) -> VaultFolderRow:
    """Preserve a selected local data-room hierarchy beneath Source Documents."""
    current = source_folder
    if not source_path:
        return current
    normalized = source_path.replace("\\", "/")
    parts = [part.strip() for part in normalized.split("/")[:-1]]
    for part in parts:
        if not part or part in {".", ".."}:
            continue
        current = await _ensure_folder(session, intake, part[:255], current, owner_id)
    return current


def _deep_merge(original: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    result = dict(original)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _missing_expected_evidence(deal_type: str, kinds: set[str]) -> list[str]:
    requirements = DEAL_REQUIRED_EVIDENCE.get(deal_type, ())
    aliases = {"lease_terms": {"lease_proposal", "heads_of_terms", "lease"}}
    return [requirement for requirement in requirements if not (aliases.get(requirement, {requirement}) & kinds)]


def _flatten_mapping(value: Any, prefix: str = "") -> dict[str, Any]:
    flattened: dict[str, Any] = {}
    if not isinstance(value, dict):
        return flattened
    for raw_key, item in value.items():
        key = str(raw_key).strip().lower().replace(" ", "_")
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(item, dict):
            flattened.update(_flatten_mapping(item, path))
        elif item not in (None, "", [], {}):
            flattened[path] = item
            flattened.setdefault(key, item)
    return flattened


def _metadata_value(flattened: dict[str, Any], *aliases: str) -> Any:
    normalized = [alias.lower().replace(" ", "_") for alias in aliases]
    for alias in normalized:
        if alias in flattened:
            return flattened[alias]
    for alias in normalized:
        suffix = f".{alias}"
        for key, value in flattened.items():
            if key.endswith(suffix):
                return value
    return None


def _metadata_text(flattened: dict[str, Any], *aliases: str) -> str | None:
    value = _metadata_value(flattened, *aliases)
    if value is None or isinstance(value, (dict, list)):
        return None
    return str(value).strip() or None


def _metadata_decimal(flattened: dict[str, Any], *aliases: str) -> Decimal | None:
    raw = _metadata_text(flattened, *aliases)
    if not raw:
        return None
    return _decimal_from_number(raw)


def _metadata_currency(flattened: dict[str, Any]) -> str | None:
    raw = _metadata_text(flattened, "currency", "deal.currency", "property.currency")
    if not raw:
        return None
    code = raw.upper().strip()
    aliases = {"R": "ZAR", "$": "USD", "US$": "USD", "£": "GBP", "€": "EUR"}
    code = aliases.get(code, code)
    return code if re.fullmatch(r"[A-Z]{3}", code) else None


def _metadata_deal_type(flattened: dict[str, Any]) -> str | None:
    raw = _metadata_text(
        flattened,
        "deal_type",
        "transaction_type",
        "deal.deal_type",
    )
    if not raw:
        return None
    normalized = re.sub(r"[^a-z]+", "_", raw.lower()).strip("_")
    aliases = {
        "purchase": "acquisition",
        "sale": "disposition",
        "debt": "debt_placement",
        "credit": "debt_placement",
        "leasing": "lease_transaction",
        "lease": "lease_transaction",
        "loan_modification": "workout",
        "forbearance": "workout",
        "asset_management": "asset_review",
    }
    normalized = aliases.get(normalized, normalized)
    return normalized if normalized in DEAL_TYPES else None


def _metadata_asset_class(flattened: dict[str, Any]) -> str | None:
    raw = _metadata_text(
        flattened,
        "asset_class",
        "property_type",
        "property.asset_class",
    )
    if not raw:
        return None
    normalized = re.sub(r"[^a-z]+", "_", raw.lower()).strip("_")
    aliases = {
        "apartments": "multifamily",
        "multi_family": "multifamily",
        "hotel": "hospitality",
        "warehouse": "industrial",
        "selfstorage": "self_storage",
        "datacenter": "data_center",
        "data_centre": "data_center",
        "mixeduse": "mixed_use",
    }
    normalized = aliases.get(normalized, normalized)
    return normalized if normalized in ASSET_CLASSES else None


def _metadata_area_unit(flattened: dict[str, Any]) -> str | None:
    raw = _metadata_text(flattened, "area_unit", "property.area_unit")
    if not raw:
        return None
    normalized = raw.lower().replace("²", "2").replace(" ", "")
    if normalized in {"sqm", "m2", "squaremetres", "squaremeters"}:
        return "sqm"
    if normalized in {"sqft", "ft2", "squarefeet"}:
        return "sqft"
    return None


def _infer_deal_type(
    source_rows: list[tuple[DealIntakeFileRow, VaultFileRow]],
    text: str,
) -> str | None:
    scores = {deal_type: 0 for deal_type in DEAL_TYPES}
    for intake_file, _vault_file in source_rows:
        kind = intake_file.document_kind or ""
        for deal_type, weights in _DEAL_TYPE_KIND_SCORES.items():
            scores[deal_type] += weights.get(kind, 0)
    normalized = text.lower()
    text_patterns = {
        "refinance": (r"\brefinanc(?:e|ing)\b",),
        "debt_placement": (r"\bdebt placement\b", r"\bfinancing request\b"),
        "development": (r"\bdevelopment (?:opportunity|project|site)\b",),
        "lease_transaction": (r"\blease proposal\b", r"\bheads? of terms\b"),
        "disposition": (r"\bdisposition\b", r"\bsale process\b"),
        "workout": (r"\bworkout\b", r"\bdefault notice\b", r"\bforbearance\b"),
        "asset_review": (r"\basset review\b", r"\bhold sell refinance\b"),
        "acquisition": (r"\bacquisition\b", r"\boffering memorandum\b"),
    }
    for deal_type, patterns in text_patterns.items():
        if any(re.search(pattern, normalized) for pattern in patterns):
            scores[deal_type] += 5
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if not ranked or ranked[0][1] < 4:
        return None
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


def _property_name_from_filenames(filenames: list[tuple[str | None, str]]) -> str | None:
    priority = {
        "offering_memorandum": 0,
        "purchase_sale_agreement": 1,
        "appraisal": 2,
        "construction_budget": 3,
        "rent_roll": 4,
        "operating_statement": 5,
    }
    noise = re.compile(
        r"\b(offering memorandum|offer memo|om|rent roll|t[ -]?12|"
        r"operating statement|appraisal|valuation report|purchase (?:and|&) sale "
        r"agreement|psa|construction budget|development budget|acquisition|"
        r"refinance|disposition|workout|asset review|final|draft|confidential)\b",
        re.IGNORECASE,
    )
    for _kind, filename in sorted(
        filenames,
        key=lambda item: priority.get(item[0] or "", 99),
    ):
        stem = Path(filename).stem
        candidate = noise.sub(" ", stem)
        candidate = re.sub(r"\b(?:19|20)\d{2}(?:[-_ ]\d{1,2}){0,2}\b", " ", candidate)
        candidate = re.sub(r"\b(?:v|version)[-_ ]?\d+\b", " ", candidate, flags=re.I)
        candidate = re.sub(r"[_-]+", " ", candidate)
        candidate = re.sub(r"\s+", " ", candidate).strip(" ._-0123456789")
        if len(candidate) >= 3 and not re.fullmatch(r"supporting schedule", candidate, re.I):
            return candidate
    return None


def _property_name_from_text(text: str) -> str | None:
    if not text:
        return None
    patterns = (
        r"(?im)^\s*(?:property|property name|asset|asset name)\s*[:\-]\s*([^\n|]{3,120})$",
        r"(?im)^\s*(?:offering memorandum for|investment opportunity[:\-]?)\s+([^\n|]{3,120})$",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return re.sub(r"\s+", " ", match.group(1)).strip(" .")
    return None


def _asset_class_from_text(text: str) -> str | None:
    normalized = text.lower()
    for asset_class, patterns in _ASSET_PATTERNS:
        if any(re.search(pattern, normalized) for pattern in patterns):
            return asset_class
    return None


async def _read_intake_identity_text(
    source_rows: list[tuple[DealIntakeFileRow, VaultFileRow]],
) -> list[str]:
    preferred = {
        "offering_memorandum",
        "purchase_sale_agreement",
        "appraisal",
        "lender_term_sheet",
        "construction_budget",
        "lease_proposal",
        "heads_of_terms",
        "default_notice",
        "modification_proposal",
    }
    texts: list[str] = []
    for intake_file, vault_file in source_rows:
        if len(texts) >= 2 or intake_file.document_kind not in preferred:
            continue
        if vault_file.status != "ready" or not vault_file.storage_path:
            continue
        try:
            from cyrenza.vault.reader import read_file_with_quality

            result = await read_file_with_quality(
                storage_path=vault_file.storage_path,
                storage_backend=vault_file.storage_backend,
                document_type=vault_file.document_type,
                pages="1-5" if vault_file.document_type == "pdf" else None,
            )
            text = str(result.get("text") or "").strip()
            if text:
                texts.append(text[:30_000])
        # rationale: Intake proposal derivation is best-effort across parser,
        # object-storage, and file-format failures; unresolved facts remain for
        # explicit user confirmation and must not fail durable Intake.
        except Exception as exc:
            logger.debug(
                "deal_intake_identity_read_skipped",
                file_id=vault_file.id,
                error=str(exc)[:160],
            )
    return texts


def _price_from_text(text: str) -> tuple[Decimal | None, str | None]:
    labels = r"(?:asking price|purchase price|target price|financing request|requested loan amount)"
    money = r"(?:(ZAR|USD|EUR|GBP|AUD|CAD|SGD|HKD|JPY|AED|INR|NZD|R|US\$|\$|£|€)\s*)?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(bn|billion|m|million|k|thousand)?"
    match = re.search(rf"(?i)\b{labels}\b\s*[:\-]?\s*{money}", text)
    if not match:
        return None, None
    value = _scaled_decimal(match.group(2), match.group(3))
    raw_currency = (match.group(1) or "").upper()
    currency = {
        "R": "ZAR",
        "$": "USD",
        "US$": "USD",
        "£": "GBP",
        "€": "EUR",
    }.get(raw_currency, raw_currency or None)
    return value, currency


def _area_from_text(text: str) -> tuple[Decimal | None, str | None]:
    match = re.search(
        r"(?i)\b(?:gross leasable area|gross lettable area|rentable area|GLA|NLA)\b"
        r"\s*[:\-]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*"
        r"(sqm|sq\.?\s*m|m²|sqft|sq\.?\s*ft|ft²)",
        text,
    )
    if not match:
        return None, None
    unit = "sqm" if "m" in match.group(2).lower() else "sqft"
    return _decimal_from_number(match.group(1)), unit


def _decimal_from_number(raw: str) -> Decimal | None:
    cleaned = re.sub(r"[^0-9.\-]", "", str(raw).replace(",", ""))
    try:
        return Decimal(cleaned) if cleaned else None
    except ArithmeticError:
        return None


def _scaled_decimal(raw: str, scale: str | None) -> Decimal | None:
    value = _decimal_from_number(raw)
    if value is None:
        return None
    multiplier = {
        "bn": Decimal("1000000000"),
        "billion": Decimal("1000000000"),
        "m": Decimal("1000000"),
        "million": Decimal("1000000"),
        "k": Decimal("1000"),
        "thousand": Decimal("1000"),
    }.get((scale or "").lower(), Decimal("1"))
    return value * multiplier


def _set_if(payload: dict[str, Any], key: str, value: Any) -> None:
    if value in (None, ""):
        return
    if isinstance(value, Decimal):
        value = format(value, "f")
    elif isinstance(value, (date, datetime)):
        value = value.isoformat()
    elif isinstance(value, (dict, list)):
        # Force a JSON-compatible copy at the boundary to PostgreSQL JSONB.
        value = json.loads(json.dumps(value, default=str))
    payload[key] = value


def _clean_code(value: Any) -> str | None:
    return str(value or "").strip().upper() or None


def _clean_text(value: Any) -> str | None:
    return str(value or "").strip() or None


def _clean_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _clean_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(422, f"Invalid datetime value: {value}") from exc
