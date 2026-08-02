"""CRE entity-graph search across Vault documents.

Three query modes, one tool. The agent picks one by passing the
matching arg:

* ``entity`` alone → "every document that mentions X".
* ``related_to_document_id`` → "documents sharing entities with
  this doc" (2-hop traversal).
* ``list_entities_for_document_id`` → inverse lookup ("every
  entity mentioned in this doc").

All results are filtered by the caller's ``tenant_id``. Per-user
ACL is a separate concern — the read path here returns every
tenant-visible document; the agent's ambient ACL context on the
session restricts what actually reaches the user.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.tools.base import BaseTool, ToolContext, ToolResult

logger = structlog.get_logger(__name__)


class VaultEntitySearchTool(BaseTool):
    @property
    def name(self) -> str:
        return "vault_entity_search"

    @property
    def description(self) -> str:
        return (
            "Entity-graph search over vault documents. Three modes: "
            "(1) pass `entity` to get every document that mentions "
            "that person, organization, property, tenant, sponsor, "
            "lender, or contract. (2) pass `related_to_document_id` to find "
            "documents sharing entities with the given doc "
            "(2-hop graph traversal). (3) pass "
            "`list_entities_for_document_id` for the inverse "
            "lookup. Results are tenant-scoped."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "entity": {
                    "type": "string",
                    "description": (
                        "Entity text to look up (e.g. 'Acme Corp', "
                        "'John Smith'). Normalised for exact-match "
                        "lookup — case and trailing punctuation are "
                        "ignored."
                    ),
                },
                "entity_type": {
                    "type": "string",
                    "description": (
                        "Optional filter: person | organization | property | "
                        "tenant | sponsor | lender | contract."
                    ),
                },
                "related_to_document_id": {
                    "type": "string",
                    "description": (
                        "Find documents that share entities with "
                        "this one (2-hop graph traversal)."
                    ),
                },
                "list_entities_for_document_id": {
                    "type": "string",
                    "description": (
                        "Return every entity the extractor found in "
                        "this document."
                    ),
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 50, max 200).",
                    "default": 50,
                },
            },
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.knowledge.document_graph import (
            entities_in_document,
            find_documents_mentioning,
            related_documents,
        )

        entity = (args.get("entity") or "").strip()
        entity_type = (args.get("entity_type") or "").strip() or None
        related_doc = (args.get("related_to_document_id") or "").strip()
        list_for_doc = (
            args.get("list_entities_for_document_id") or ""
        ).strip()
        limit = min(200, max(1, int(args.get("limit") or 50)))

        # Exactly one mode must be selected.
        mode_count = sum(1 for x in (entity, related_doc, list_for_doc) if x)
        if mode_count == 0:
            return ToolResult.error(
                "Pass one of: entity, related_to_document_id, "
                "list_entities_for_document_id.",
            )
        if mode_count > 1:
            return ToolResult.error(
                "Pass exactly one query mode at a time.",
            )

        try:
            from cyrenza.observability.metrics import (
                record_vault_entity_search,
            )
        except ImportError:
            record_vault_entity_search = None  # type: ignore[assignment]

        try:
            if entity:
                rows = await find_documents_mentioning(
                    entity=entity, tenant_id=ctx.tenant_id,
                    db=ctx.db, entity_type=entity_type, limit=limit,
                )
                if record_vault_entity_search is not None:
                    record_vault_entity_search(mode="by_entity")
                return ToolResult.success({
                    "mode": "by_entity",
                    "entity": entity,
                    "entity_type": entity_type,
                    "results": rows,
                    "count": len(rows),
                })
            if list_for_doc:
                rows = await entities_in_document(
                    document_id=list_for_doc, tenant_id=ctx.tenant_id,
                    db=ctx.db,
                )
                if record_vault_entity_search is not None:
                    record_vault_entity_search(
                        mode="entities_in_document",
                    )
                return ToolResult.success({
                    "mode": "entities_in_document",
                    "document_id": list_for_doc,
                    "results": rows[:limit],
                    "count": min(len(rows), limit),
                })
            # related_doc branch
            rows = await related_documents(
                document_id=related_doc, tenant_id=ctx.tenant_id,
                db=ctx.db, limit=limit,
            )
            if record_vault_entity_search is not None:
                record_vault_entity_search(mode="related_to_document")
            return ToolResult.success({
                "mode": "related_to_document",
                "document_id": related_doc,
                "results": rows,
                "count": len(rows),
            })
        # rationale: search is a read-only surface — any exception is
        # logged and translated to a typed tool error rather than
        # bubbling through the agentic loop.
        except Exception as exc:
            logger.warning(
                "vault_entity_search_failed", error=str(exc)[:300],
            )
            return ToolResult.error(
                f"Entity search failed: {exc}",
            )
