"""Query-specific commercial-matter context for the one Assistant.

A Deal is one possible subject of an instruction. This module deliberately
does not serialize every Deal-owned record into the model prompt. It produces
one bounded, authorization-aware projection which the canonical context
compiler scores, budgets and records alongside Vault, conversation, memory,
Firm Intelligence and Tabular context.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from cyrenza.models import (
    DealDecisionPackageRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealInvestmentDecisionRow,
    DealProductionExceptionRow,
    DealRow,
    DealUnderwritingRunRow,
    DealVarianceRow,
    PropertyCovenantResultRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    TabularTableRow,
    TenantRow,
    WorkspaceRow,
)


class DealContextNotFoundError(LookupError):
    """The selected Deal is absent or outside the caller's authority."""


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def _query_topics(query: str) -> set[str]:
    lowered = query.lower()
    topics: set[str] = {"core"}
    mapping = {
        "evidence": (
            "document", "file", "source", "evidence", "lease", "amendment",
            "rent roll", "operating statement", "proposal",
        ),
        "tabular": (
            "table", "tabular", "compare", "reconcile", "schedule", "row", "column",
        ),
        "attention": (
            "risk", "issue", "variance", "conflict", "missing", "attention", "diligence",
        ),
        "economics": (
            "underwriting", "valuation", "economics", "return", "irr", "npv", "dscr",
            "ltv", "debt yield", "price", "loan", "financial",
        ),
        "decision": (
            "decision", "approve", "approval", "recommend", "authority", "committee",
        ),
        "performance": (
            "performance", "actual", "budget", "covenant", "surveillance", "variance",
        ),
    }
    for topic, words in mapping.items():
        if any(word in lowered for word in words):
            topics.add(topic)
    broad = not query.strip() or any(
        phrase in lowered
        for phrase in (
            "tell me about", "what do we know", "summarise", "summarize",
            "where do we stand", "status of", "this deal",
        )
    )
    if broad:
        topics.update(mapping)
    return topics


async def _authorize_deal(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str,
    user_id: str | None,
    tenant_role: str = "user",
) -> DealRow:
    if user_id:
        from fastapi import HTTPException

        from cyrenza.auth.middleware import AuthContext
        from cyrenza.security.deal_access import require_deal_access

        try:
            return await require_deal_access(deal_id=deal_id, auth=AuthContext(tenant_id=tenant_id, user_id=user_id, role=tenant_role), session=session, allow_shared_read=True)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
            raise DealContextNotFoundError(deal_id) from exc
    deal = await session.scalar(select(DealRow).where(
        DealRow.id == deal_id,
        DealRow.tenant_id == tenant_id,
        DealRow.workspace_id == workspace_id,
    ))
    if deal is None:
        raise DealContextNotFoundError(deal_id)
    return deal


async def build_deal_context_projection(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str,
    user_id: str | None = None,
    tenant_role: str = "user",
    query: str = "",
    professional_context=None,
) -> dict[str, Any]:
    """Return a compact Deal projection relevant to the current instruction.

    No Professional Work/component graph or generic Firm Intelligence records
    are included. Deal-linked document metadata passes through the canonical
    Vault ACL/ethical-wall resolver before it can enter the projection.
    """

    deal = await _authorize_deal(
        session,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        deal_id=deal_id,
        user_id=user_id,
        tenant_role=tenant_role,
    )
    topics = _query_topics(query)
    from cyrenza.security.deal_sharing import current_deal_share

    share = await current_deal_share(session=session, tenant_id=tenant_id, user_id=user_id, deal_id=deal.id) if user_id else None
    workspace_id = deal.workspace_id
    if share is not None:
        # Read sharing currently covers the commercial record and selected
        # evidence, not unrelated derived production or human authority.
        topics &= {"evidence"}
        topics.add("evidence")
    prop = await session.get(PropertyRow, deal.property_id) if deal.property_id else None
    if prop is not None and (
        prop.tenant_id != tenant_id or prop.workspace_id != workspace_id
    ):
        prop = None

    payload: dict[str, Any] = {
        "deal": {
            "id": deal.id,
            "name": deal.name,
            "type": deal.deal_type,
            "stage": deal.stage,
            "status": deal.status,
            "currency": deal.currency,
            "as_of_date": _json_value(deal.as_of_date),
            "target_close_date": _json_value(deal.target_close_date),
        },
        "property": (
            {
                "name": prop.name,
                "asset_class": prop.asset_class,
                "city": prop.city,
                "region": prop.region,
                "country_code": prop.country_code,
                "gross_leasable_area": _json_value(prop.gross_leasable_area),
                "area_unit": prop.area_unit,
            }
            if prop else None
        ),
    }
    revision_parts = [
        f"deal:{deal.id}:{_json_value(deal.updated_at)}",
        f"property:{getattr(prop, 'id', '')}:{_json_value(getattr(prop, 'updated_at', None))}",
    ]
    if share is not None:
        payload["shared_access"] = {"permission":"read", "version":share.version,
            "scope":"Commercial record and selected evidence only; private conversations and other production are not shared."}
        revision_parts.append(f"sharing:{share.id}:{share.version}")
    state = "found"

    documents: list[DealDocumentRow] = []
    if "evidence" in topics or "attention" in topics:
        documents = list((await session.scalars(
            select(DealDocumentRow)
            .where(
                DealDocumentRow.tenant_id == tenant_id,
                DealDocumentRow.workspace_id == workspace_id,
                DealDocumentRow.deal_id == deal.id,
            )
            .order_by(DealDocumentRow.updated_at.desc())
            .limit(100)
        )).all())
        authorized_files: dict[str, Any] = {}
        if documents and user_id:
            from cyrenza.vault.acl import authorized_vault_files

            allowed = await authorized_vault_files(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                db=session,
                requested_ids=[row.vault_file_id for row in documents],
            )
            authorized_files = {row.id: row for row in allowed}
        for row in documents:
            revision_parts.append(f"document:{row.id}:{_json_value(row.updated_at)}")
        visible = [
            row for row in documents
            if not user_id or row.vault_file_id in authorized_files
        ]
        counts: dict[str, int] = {}
        for row in visible:
            counts[row.document_kind] = counts.get(row.document_kind, 0) + 1
        payload["evidence"] = {
            "count": len(visible),
            "by_kind": counts,
            "processing_count": sum(
                row.extraction_status not in {
                    "completed", "complete", "extracted", "system_validated",
                }
                for row in visible
            ),
            "documents": [
                {
                    "vault_file_id": row.vault_file_id,
                    "name": (
                        authorized_files[row.vault_file_id].filename
                        if row.vault_file_id in authorized_files else row.document_kind
                    ),
                    "kind": row.document_kind,
                    "as_of_date": _json_value(row.as_of_date),
                    "effective_date": _json_value(row.effective_date),
                    "extraction_state": row.extraction_status,
                    "review_state": row.review_status,
                    "file_version": (
                        authorized_files[row.vault_file_id].version
                        if row.vault_file_id in authorized_files else None
                    ),
                    "content_hash": (
                        authorized_files[row.vault_file_id].content_hash
                        if row.vault_file_id in authorized_files else None
                    ),
                }
                for row in visible[:20]
            ],
        }
        if payload["evidence"]["processing_count"]:
            state = "processing"
        elif len(visible) < len(documents):
            state = "degraded"

    if "tabular" in topics:
        tables = list((await session.scalars(
            select(TabularTableRow).where(
                TabularTableRow.tenant_id == tenant_id,
                TabularTableRow.workspace_id == workspace_id,
                TabularTableRow.deal_id == deal.id,
                TabularTableRow.status != "archived",
            ).order_by(TabularTableRow.updated_at.desc()).limit(12)
        )).all())
        payload["tabular"] = [
            {
                "id": row.id,
                "title": row.title,
                "purpose": row.purpose,
                "row_subject_type": row.row_subject_type,
                "status": row.status,
                "version": row.version,
            }
            for row in tables
        ]
        revision_parts.extend(
            f"tabular:{row.id}:{row.version}:{_json_value(row.updated_at)}"
            for row in tables
        )

    if "attention" in topics:
        variances = list((await session.scalars(
            select(DealVarianceRow).where(
                DealVarianceRow.tenant_id == tenant_id,
                DealVarianceRow.deal_id == deal.id,
                DealVarianceRow.status == "open",
            ).order_by(DealVarianceRow.updated_at.desc()).limit(20)
        )).all())
        issues = list((await session.scalars(
            select(DealDiligenceIssueRow).where(
                DealDiligenceIssueRow.tenant_id == tenant_id,
                DealDiligenceIssueRow.deal_id == deal.id,
                DealDiligenceIssueRow.status.in_({"open", "in_review"}),
            ).order_by(DealDiligenceIssueRow.updated_at.desc()).limit(20)
        )).all())
        production_exceptions = list((await session.scalars(
            select(DealProductionExceptionRow).where(
                DealProductionExceptionRow.tenant_id == tenant_id,
                DealProductionExceptionRow.deal_id == deal.id,
                DealProductionExceptionRow.status == "open",
            ).order_by(DealProductionExceptionRow.updated_at.desc()).limit(20)
        )).all())
        payload["material_attention"] = {
            "open_variances": [
                {
                    "category": row.category,
                    "key": row.canonical_key,
                    "materiality": row.materiality,
                    "financial_impact": _json_value(row.financial_impact),
                }
                for row in variances
            ],
            "open_issues": [
                {
                    "title": row.title,
                    "category": row.category,
                    "severity": row.severity,
                    "impact": row.impact,
                }
                for row in issues
            ],
            "system_exceptions": [
                {
                    "category": row.category,
                    "route": row.route,
                    "severity": row.severity,
                    "title": row.title,
                    "detail": row.detail,
                }
                for row in production_exceptions
            ],
        }
        revision_parts.extend(
            f"variance:{row.id}:{_json_value(row.updated_at)}" for row in variances
        )
        revision_parts.extend(
            f"issue:{row.id}:{_json_value(row.updated_at)}" for row in issues
        )
        revision_parts.extend(
            f"production_exception:{row.id}:{_json_value(row.updated_at)}"
            for row in production_exceptions
        )

    if "economics" in topics:
        underwriting = await session.scalar(
            select(DealUnderwritingRunRow).where(
                DealUnderwritingRunRow.tenant_id == tenant_id,
                DealUnderwritingRunRow.deal_id == deal.id,
            ).order_by(DealUnderwritingRunRow.created_at.desc()).limit(1)
        )
        payload["economics"] = (
            {
                "status": underwriting.status,
                "readiness": underwriting.readiness,
                "metrics": underwriting.metrics,
                "warnings": underwriting.warnings,
            }
            if underwriting else None
        )
        if underwriting:
            revision_parts.append(
                f"underwriting:{underwriting.id}:{_json_value(underwriting.created_at)}"
            )

    if "decision" in topics:
        package = await session.scalar(select(DealDecisionPackageRow).where(
            DealDecisionPackageRow.tenant_id == tenant_id,
            DealDecisionPackageRow.deal_id == deal.id,
        ).order_by(DealDecisionPackageRow.created_at.desc()).limit(1))
        decision = await session.scalar(select(DealInvestmentDecisionRow).where(
            DealInvestmentDecisionRow.tenant_id == tenant_id,
            DealInvestmentDecisionRow.deal_id == deal.id,
        ).order_by(DealInvestmentDecisionRow.decided_at.desc()).limit(1))
        payload["decision"] = {
            "current_material": (
                {
                    "status": package.status,
                    "recommendation": package.recommendation,
                    "conditions": package.conditions,
                }
                if package else None
            ),
            "authorized_decision": (
                {
                    "decision": decision.decision,
                    "rationale": decision.rationale,
                    "conditions": decision.conditions,
                    "decided_at": _json_value(decision.decided_at),
                }
                if decision else None
            ),
        }
        if package:
            revision_parts.append(f"package:{package.id}:{_json_value(package.created_at)}")
        if decision:
            revision_parts.append(f"decision:{decision.id}:{_json_value(decision.decided_at)}")

    if "performance" in topics and prop is not None:
        performance = await session.scalar(select(PropertyPerformancePeriodRow).where(
            PropertyPerformancePeriodRow.tenant_id == tenant_id,
            PropertyPerformancePeriodRow.property_id == prop.id,
            PropertyPerformancePeriodRow.status == "approved",
        ).order_by(PropertyPerformancePeriodRow.period_end.desc()).limit(1))
        covenant_count = int(await session.scalar(select(func.count(
            PropertyCovenantResultRow.id
        )).where(
            PropertyCovenantResultRow.tenant_id == tenant_id,
            PropertyCovenantResultRow.property_id == prop.id,
        )) or 0)
        payload["performance"] = {
            "latest_approved_period": (
                {
                    "period_start": _json_value(performance.period_start),
                    "period_end": _json_value(performance.period_end),
                    "actual_metrics": performance.actual_metrics,
                    "budget_metrics": performance.budget_metrics,
                }
                if performance else None
            ),
            "covenant_test_count": covenant_count,
        }
        if performance:
            revision_parts.append(
                f"performance:{performance.id}:{_json_value(performance.updated_at)}"
            )

    if user_id:
        try:
            from cyrenza.tools.authorization import (
                ROLE_CAPABILITIES,
                resolve_actor_workspace_role,
            )

            workspace_role = "viewer" if share is not None else await resolve_actor_workspace_role(
                session,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                tenant_role=tenant_role,
            )
            payload["authority"] = {
                "workspace_role": workspace_role,
                "capabilities": sorted(ROLE_CAPABILITIES[workspace_role]),
            }
        except PermissionError as exc:
            raise DealContextNotFoundError(deal_id) from exc

    del professional_context  # Tabular focus is resolved by its own provider.

    revision = hashlib.sha256("|".join(sorted(revision_parts)).encode()).hexdigest()
    content = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return {
        "payload": payload,
        "version": revision[:16],
        "source_hash": hashlib.sha256(content.encode()).hexdigest(),
        "effective_at": _json_value(deal.updated_at),
        "state": state,
    }


async def build_deal_context(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str,
    user_id: str | None = None,
    tenant_role: str = "user",
    professional_context=None,
    query: str = "",
) -> str:
    """Compatibility formatter for tools; the compiler uses the projection."""
    projection = await build_deal_context_projection(
        session,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        deal_id=deal_id,
        user_id=user_id,
        tenant_role=tenant_role,
        query=query,
        professional_context=professional_context,
    )
    return "## SELECTED COMMERCIAL MATTER\n" + json.dumps(
        projection["payload"], sort_keys=True, separators=(",", ":"), default=str,
    )


async def build_active_context_manifest(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str | None,
    user_id: str,
    professional_context=None,
) -> dict[str, Any]:
    """Return the small visible selection summary, not the model receipt."""
    firm = await session.get(TenantRow, tenant_id)
    workspace = await session.get(WorkspaceRow, workspace_id)
    manifest: dict[str, Any] = {
        "firm": {"firm_id": tenant_id, "name": firm.name if firm else None},
        "workspace": {
            "workspace_id": workspace_id,
            "name": (
                workspace.name
                if workspace is not None and workspace.tenant_id == tenant_id else None
            ),
        },
        "deal": None,
        "surface": None,
        "selection": None,
    }
    if not deal_id:
        return manifest
    try:
        deal = await _authorize_deal(
            session,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            deal_id=deal_id,
            user_id=user_id,
        )
    except DealContextNotFoundError:
        return manifest
    manifest["deal"] = {
        "deal_id": deal.id,
        "name": deal.name,
        "deal_type": deal.deal_type,
    }
    if professional_context is not None:
        value = (
            professional_context.model_dump(mode="json")
            if hasattr(professional_context, "model_dump")
            else dict(professional_context)
        )
        manifest["surface"] = {
            "name": value.get("surface"),
            "component_id": value.get("component_id"),
        }
        selection = value.get("selection")
        if selection:
            manifest["selection"] = {
                "kind": selection.get("kind"),
                "count": len(selection.get("ids") or []),
            }
    return manifest


__all__ = [
    "DealContextNotFoundError",
    "build_active_context_manifest",
    "build_deal_context",
    "build_deal_context_projection",
]
