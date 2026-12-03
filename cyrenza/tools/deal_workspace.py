"""Agent-facing actions for the active CRE deal."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class DealStateTool(BaseTool):
    user_visible = False

    def authorization_requirement(self, args: dict[str, Any]):
        from cyrenza.tools.authorization import ToolAuthorizationRequirement

        return ToolAuthorizationRequirement("viewer", "read", allow_shared_read=True)

    @property
    def name(self) -> str:
        return "deal_state"

    @property
    def description(self) -> str:
        return (
            "Find and compare the firm's authoritative CRE Deals, or read the "
            "complete state of the active Deal. Use list or resolve when the "
            "user names a Deal, Property, party, stage, type, or deadline but "
            "the conversation has no active Deal. Use compare only with Deal "
            "IDs returned by this tool. Never invent a Deal ID. Use status "
            "before answering detailed questions about active Deal evidence, "
            "work, analysis, diligence, decisions, or performance."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status", "list", "resolve", "compare"],
                },
                "query": {
                    "type": "string",
                    "description": "Deal, Property, counterparty, or Deal-code text to resolve.",
                },
                "deal_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 8,
                    "description": "Only Deal IDs returned by list or resolve.",
                },
                "deal_type": {"type": "string"},
                "stage": {"type": "string"},
                "status": {
                    "type": "string",
                    "enum": ["active", "on_hold", "completed", "archived"],
                },
                "critical_from": {"type": "string", "format": "date"},
                "critical_to": {"type": "string", "format": "date"},
                "needs_attention": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
            },
            "required": ["action"],
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        action = str(args.get("action") or "")
        if action in {"list", "resolve", "compare"}:
            return await self._execute_deal_universe(action, args, ctx)

        deal_id = getattr(ctx, "deal_id", None)
        if not deal_id:
            return ToolResult.error(
                "No active deal is attached to this conversation.",
                code=ErrorCode.VALIDATION,
            )
        from cyrenza.models import DealRow

        deal = await ctx.db.get(DealRow, deal_id)
        if (
            deal is None
            or deal.tenant_id != ctx.tenant_id
        ):
            return ToolResult.error(
                "Active deal not found.", code=ErrorCode.NOT_FOUND,
            )

        if action == "status":
            from cyrenza.cre.context import build_deal_context

            context = await build_deal_context(
                ctx.db,
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                deal_id=deal.id,
                user_id=ctx.user_id,
                tenant_role=getattr(ctx, "tenant_role", "user") or "user",
            )
            payload = json.loads(context.rsplit("\n", 1)[-1])
            return ToolResult.success(
                payload,
                preview_text=f"Deal status: {deal.name}",
            )
        return ToolResult.error(
            "Unsupported deal action.", code=ErrorCode.VALIDATION,
        )

    async def _execute_deal_universe(
        self,
        action: str,
        args: dict[str, Any],
        ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.cre.queries import deal_list_signals, deal_transaction_summary
        from cyrenza.models import (
            DealCriticalDateRow,
            DealParticipantRow,
            DealRow,
            PropertyRow,
        )
        from cyrenza.security.deal_sharing import active_deal_shares
        from cyrenza.security.walls import excluded_entity_ids_for_user

        shared_ids = {share.deal_id for share in (await ctx.db.scalars(
            active_deal_shares(tenant_id=ctx.tenant_id, user_id=ctx.user_id))).all()}
        if args.get("critical_from") or args.get("critical_to") or args.get("needs_attention"):
            shared_ids = set()

        excluded_deal_ids = await excluded_entity_ids_for_user(
            user_id=ctx.user_id,
            tenant_id=ctx.tenant_id,
            entity_type="deal",
            db=ctx.db,
        )

        if action == "compare":
            requested_ids = list(dict.fromkeys(
                str(value) for value in (args.get("deal_ids") or []) if value
            ))
            if len(requested_ids) < 2:
                return ToolResult.error(
                    "Choose at least two resolved Deals to compare.",
                    code=ErrorCode.VALIDATION,
                )
            if len(requested_ids) > 8:
                return ToolResult.error(
                    "Compare no more than eight Deals at once.",
                    code=ErrorCode.VALIDATION,
                )
            if set(requested_ids) & set(excluded_deal_ids):
                return ToolResult.error(
                    "One or more Deals are not visible in this workspace.",
                    code=ErrorCode.NOT_FOUND,
                )
            rows = (await ctx.db.execute(
                select(DealRow, PropertyRow).outerjoin(
                    PropertyRow, PropertyRow.id == DealRow.property_id,
                ).where(
                    DealRow.tenant_id == ctx.tenant_id,
                    DealRow.workspace_id == ctx.workspace_id,
                    DealRow.id.in_(requested_ids),
                )
            )).all()
            by_id = {deal.id: (deal, property_row) for deal, property_row in rows}
            if len(by_id) != len(requested_ids):
                return ToolResult.error(
                    "One or more Deals are not visible in this workspace.",
                    code=ErrorCode.NOT_FOUND,
                )
            compared = []
            for deal_id in requested_ids:
                deal, property_row = by_id[deal_id]
                position = await deal_transaction_summary(
                    ctx.db, tenant_id=ctx.tenant_id, deal_id=deal.id,
                )
                compared.append({
                    **_deal_identity(deal, property_row),
                    "position": {
                        "document_count": position.get("document_count"),
                        "open_material_variance_count": position.get("open_material_variance_count"),
                        "open_diligence_issue_count": position.get("open_diligence_issue_count"),
                        "open_blocking_issue_count": position.get("open_blocking_issue_count"),
                        "latest_underwriting": position.get("latest_underwriting"),
                        "latest_decision_package": position.get("latest_decision_package"),
                        "latest_decision": position.get("latest_decision"),
                    },
                })
            return ToolResult.success(
                {"deals": compared, "count": len(compared)},
                preview_text=f"Compared {len(compared)} Deals",
                presentation=_deal_presentation(
                    compared,
                    kind="comparison",
                    title="Deal comparison",
                ),
            )

        query = str(args.get("query") or "").strip()
        if action == "resolve" and len(query) < 2:
            return ToolResult.error(
                "Provide at least two characters to resolve a Deal.",
                code=ErrorCode.VALIDATION,
            )
        stmt = select(DealRow, PropertyRow).outerjoin(
            PropertyRow, PropertyRow.id == DealRow.property_id,
        ).where(
            DealRow.tenant_id == ctx.tenant_id,
            or_(DealRow.workspace_id == ctx.workspace_id, DealRow.id.in_(shared_ids)),
        )
        if excluded_deal_ids:
            stmt = stmt.where(DealRow.id.notin_(excluded_deal_ids))
        if query:
            search = f"%{query}%"
            stmt = stmt.where(or_(
                DealRow.name.ilike(search),
                DealRow.deal_code.ilike(search),
                DealRow.subject_label.ilike(search),
                PropertyRow.name.ilike(search),
                PropertyRow.address_line_1.ilike(search),
                PropertyRow.city.ilike(search),
                PropertyRow.region.ilike(search),
                select(DealParticipantRow.id).where(
                    DealRow.workspace_id == ctx.workspace_id,
                    DealParticipantRow.tenant_id == ctx.tenant_id,
                    DealParticipantRow.deal_id == DealRow.id,
                    DealParticipantRow.name.ilike(search),
                ).correlate(DealRow).exists(),
            ))
        for field, column in (
            ("deal_type", DealRow.deal_type),
            ("stage", DealRow.stage),
            ("status", DealRow.status),
        ):
            if args.get(field):
                stmt = stmt.where(column == str(args[field]))
        critical_from = _date_arg(args.get("critical_from"))
        critical_to = _date_arg(args.get("critical_to"))
        if critical_from or critical_to:
            critical = select(DealCriticalDateRow.id).where(
                DealCriticalDateRow.tenant_id == ctx.tenant_id,
                DealCriticalDateRow.deal_id == DealRow.id,
            )
            if critical_from:
                critical = critical.where(DealCriticalDateRow.date_value >= critical_from)
            if critical_to:
                critical = critical.where(DealCriticalDateRow.date_value <= critical_to)
            stmt = stmt.where(or_(
                critical.correlate(DealRow).exists(),
                _legacy_close_date_match(DealRow, critical_from, critical_to),
            ))
        limit = max(1, min(int(args.get("limit") or 20), 25))
        rows = (await ctx.db.execute(
            stmt.order_by(DealRow.updated_at.desc()).limit(100)
        )).all()
        signals = await deal_list_signals(
            ctx.db,
            tenant_id=ctx.tenant_id,
            deal_ids=[deal.id for deal, _property in rows if deal.id not in shared_ids],
        )
        results = []
        for deal, property_row in rows:
            signal = {} if deal.id in shared_ids else signals.get(deal.id, {})
            attention_count = sum(int(signal.get(key) or 0) for key in (
                "open_material_variance_count",
                "open_diligence_issue_count",
                "documents_needing_attention_count",
            ))
            if args.get("needs_attention") is True and attention_count == 0:
                continue
            results.append({
                **_deal_identity(deal, property_row),
                "attention": {
                    "total": attention_count,
                    "material_variances": int(signal.get("open_material_variance_count") or 0),
                    "diligence_issues": int(signal.get("open_diligence_issue_count") or 0),
                    "blocking_issues": int(signal.get("open_blocking_issue_count") or 0),
                    "evidence": int(signal.get("documents_needing_attention_count") or 0),
                },
                "next_critical_date": _json_value(signal.get("next_critical_date")),
                "next_critical_date_type": signal.get("next_critical_date_type"),
            })
            if len(results) >= limit:
                break
        exact = [row for row in results if query and query.lower() in {
            row["name"].lower(),
            str(row.get("deal_code") or "").lower(),
            str(row.get("property", {}).get("name") or "").lower(),
        }]
        return ToolResult.success(
            {
                "query": query or None,
                "deals": results,
                "count": len(results),
                "resolution": (
                    "exact" if len(exact) == 1
                    else "single_match" if len(results) == 1
                    else "ambiguous" if len(results) > 1
                    else "not_found"
                ),
            },
            preview_text=(
                f"Found {len(results)} Deal{'s' if len(results) != 1 else ''}"
            ),
            presentation=_deal_presentation(
                results,
                kind="collection",
                title=(f"Deals matching “{query}”" if query else "Deals"),
            ),
        )


def _deal_presentation(
    deals: list[dict[str, Any]],
    *,
    kind: str,
    title: str,
) -> dict[str, Any]:
    """Project authoritative Deal data into one calm customer-facing table."""

    columns = [
        {"key": "deal", "label": "Deal"},
        {"key": "type", "label": "Type"},
        {"key": "stage", "label": "Stage"},
        {"key": "property", "label": "Property"},
    ]
    if kind == "comparison":
        columns.extend([
            {"key": "evidence", "label": "Evidence", "align": "right"},
            {"key": "open_matters", "label": "Open matters", "align": "right"},
            {"key": "decision", "label": "Decision"},
        ])
    else:
        columns.extend([
            {"key": "critical_date", "label": "Next date"},
            {"key": "attention", "label": "Attention", "align": "right"},
        ])

    presentation_rows: list[dict[str, Any]] = []
    for deal in deals[:25]:
        prop = deal.get("property") or {}
        values: dict[str, Any] = {
            "deal": deal.get("name") or deal.get("deal_code") or "Deal",
            "type": _human_label(deal.get("deal_type")),
            "stage": _human_label(deal.get("stage")),
            "property": prop.get("name") or deal.get("subject") or "—",
        }
        if kind == "comparison":
            position = deal.get("position") or {}
            values.update({
                "evidence": int(position.get("document_count") or 0),
                "open_matters": (
                    int(position.get("open_material_variance_count") or 0)
                    + int(position.get("open_diligence_issue_count") or 0)
                ),
                "decision": _decision_label(position),
            })
        else:
            values.update({
                "critical_date": deal.get("next_critical_date") or deal.get("target_close_date") or "—",
                "attention": int((deal.get("attention") or {}).get("total") or 0),
            })
        presentation_rows.append({
            "id": deal.get("deal_id"),
            "href": f"/deals/{deal.get('deal_id')}",
            "values": values,
        })
    return {
        "kind": kind,
        "title": title,
        "columns": columns,
        "rows": presentation_rows,
        "empty_message": "No Deals matched this request.",
    }


def _decision_label(position: dict[str, Any]) -> str:
    decision = position.get("latest_decision") or {}
    package = position.get("latest_decision_package") or {}
    return _human_label(
        decision.get("decision")
        or decision.get("status")
        or package.get("status")
    ) or "Not requested"


def _human_label(value: Any) -> str:
    return str(value or "").replace("_", " ").strip().title()


def _deal_identity(deal, property_row) -> dict[str, Any]:
    return {
        "deal_id": deal.id,
        "name": deal.name,
        "deal_code": deal.deal_code,
        "deal_type": deal.deal_type,
        "subject": deal.subject_label,
        "stage": deal.stage,
        "status": deal.status,
        "currency": deal.currency,
        "headline_amount_type": deal.headline_amount_type,
        "headline_amount": _json_value(deal.headline_amount),
        "owner_user_id": deal.assigned_user_id,
        "target_close_date": _json_value(deal.target_close_date),
        "updated_at": _json_value(deal.updated_at),
        "property": ({
            "property_id": property_row.id,
            "name": property_row.name,
            "asset_class": property_row.asset_class,
            "location": ", ".join(filter(None, (
                property_row.city, property_row.region, property_row.country_code,
            ))),
        } if property_row else None),
    }


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date,)) or hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _date_arg(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _legacy_close_date_match(deal_row, start: date | None, end: date | None):
    conditions = [deal_row.target_close_date.is_not(None)]
    if start:
        conditions.append(deal_row.target_close_date >= start)
    if end:
        conditions.append(deal_row.target_close_date <= end)
    from sqlalchemy import and_
    return and_(*conditions)


__all__ = ["DealStateTool"]
