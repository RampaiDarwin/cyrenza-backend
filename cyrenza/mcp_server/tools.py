"""Phase I (2026-05-16) — Cyrenza tool surface exposed via MCP.

Four high-value tools the plan calls out:

  * ``cyrenza.invoke_specialist(specialist_id, prompt, attachments)``
    — runs a Cyrenza specialist agent end-to-end and returns the
    final assistant message plus any artifact metadata.
  * ``cyrenza.firm_knowledge_check(query)`` — Verification-Before-
    Denial: does the firm have prior work on this topic?
  * ``cyrenza.vault_search(query)`` — semantic vault search across
    the tenant's documents.
  * ``cyrenza.create_artifact(spec)`` — generate a DOCX / PDF /
    PPTX / XLSX artifact from a content spec.

Each tool registers as an ``MCPToolDefinition`` with:

  * ``name`` — the dotted ``cyrenza.<verb>`` name external clients
    reference.
  * ``description`` — what the tool does + when to call it.
    External LLMs use this to choose the tool.
  * ``input_schema`` — JSON Schema describing the parameters.
  * ``execute`` — async function taking a parsed args dict + an
    :class:`MCPToolContext` and returning a dict the server
    serialises into the JSON-RPC result.

Tools fail open with a structured ``error`` field in the returned
dict so the MCP client surfaces the error to its user rather than
crashing the request.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from collections.abc import Awaitable, Callable


@dataclass
class MCPToolContext:
    """Auth + DB context handed to every tool execute call.

    Mirrors :class:`cyrenza.tools.base.ToolContext` but scoped to
    MCP — there's no Redis (sessions don't carry over between MCP
    calls), no conversation_id (each MCP call is a single-shot),
    no message_id. Tools that need those wrap with a fake.
    """
    tenant_id: str
    user_id: str
    workspace_id: str
    db: Any  # AsyncSession


# A tool execute is async + takes (args, ctx) + returns a dict.
MCPToolExecute = Callable[
    [dict[str, Any], MCPToolContext], Awaitable[dict[str, Any]],
]


@dataclass
class MCPToolDefinition:
    """One MCP tool entry."""
    name: str
    description: str
    input_schema: dict[str, Any]
    execute: MCPToolExecute

    def manifest(self) -> dict[str, Any]:
        """Public-facing tool definition (no execute reference)."""
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


# ---------------------------------------------------------------------------
# Tool: cyrenza.firm_knowledge_check
# ---------------------------------------------------------------------------


async def _execute_firm_knowledge_check(
    args: dict[str, Any], ctx: MCPToolContext,
) -> dict[str, Any]:
    """Verification-Before-Denial check. Returns prior firm-generated
    artifacts on a topic + a structured 'denial_class' field so the
    calling MCP client knows whether the firm has worked on this."""
    from cyrenza.knowledge.retrieval import firm_knowledge_search
    from cyrenza.rag.embeddings import embed_text

    topic = (args.get("query") or args.get("topic") or "").strip()
    if not topic:
        return {"error": "query is required"}
    top_k = min(int(args.get("top_k", 8) or 8), 20)
    try:
        vector = embed_text(topic)
        hits = await firm_knowledge_search(
            query_vector=vector, query_text=topic,
            tenant_id=ctx.tenant_id, user_id=ctx.user_id,
            workspace_id=ctx.workspace_id,
            top_k=top_k, firm_only=True, db=ctx.db,
        )
    # rationale: MCP-tool failure returns a structured error so the
    # external client surfaces it cleanly instead of crashing.
    except Exception as e:
        return {"error": f"firm_knowledge_check_failed: {e!s}"[:500]}

    return {
        "topic": topic,
        "hit_count": len(hits),
        "denial_class": "absent_results" if not hits else "verified",
        "hits": [
            {
                "artifact_id": h.get("firm_knowledge_artifact_id"),
                "source_name": h.get("source_name"),
                "content_preview": (h.get("content") or "")[:500],
                "score": round(float(h.get("score") or 0.0), 4),
                "firm_knowledge_class": h.get("firm_knowledge_class"),
            }
            for h in hits
        ],
    }


# ---------------------------------------------------------------------------
# Tool: cyrenza.vault_search
# ---------------------------------------------------------------------------


async def _execute_vault_search(
    args: dict[str, Any], ctx: MCPToolContext,
) -> dict[str, Any]:
    """Hybrid (filename + semantic) search across the tenant's vault."""
    from cyrenza.tools.vault.hybrid_search import hybrid_search

    query = (args.get("query") or "").strip()
    if len(query) < 3:
        return {"error": "query must be at least 3 characters"}
    top_k = min(int(args.get("top_k", 10) or 10), 30)
    document_type = args.get("document_type")
    try:
        results = await hybrid_search(
            query=query, tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id, db=ctx.db,
            document_type=document_type, limit=top_k,
        )
    # rationale: MCP path returns structured JSON-RPC error rather than propagating; external client surfaces to user
    except Exception as e:
        return {"error": f"vault_search_failed: {e!s}"[:500]}

    return {
        "query": query,
        "total_found": len(results),
        "results": [
            {
                "file_id": r.get("file_id"),
                "filename": r.get("filename"),
                "document_type": r.get("document_type"),
                "snippet": r.get("snippet"),
                "match_type": r.get("match_type"),
                "score": r.get("combined_score"),
            }
            for r in results
        ],
    }


# ---------------------------------------------------------------------------
# Tool: cyrenza.invoke_specialist
# ---------------------------------------------------------------------------


async def _execute_invoke_specialist(
    args: dict[str, Any], ctx: MCPToolContext,
) -> dict[str, Any]:
    """Run a Cyrenza specialist agent end-to-end. Returns the final
    assistant message + any artifact_id produced + the tool-call
    trace + citation provenance the agent emitted.

    Phase I verification (2026-05-17) — wires through the existing
    ``cyrenza.pipeline.stream.run_pipeline_sync`` so an external MCP
    client gets the same fully-cited output a chat user would see
    via ``POST /v1/chat/completions``. Streaming via MCP progress
    notifications still ships in a follow-on (this returns the
    complete response in one JSON-RPC result), but the response now
    has real content — not a queue-ack stub.
    """
    from cyrenza.agents.registry import get_registry as get_agent_registry

    specialist_id = (args.get("specialist_id") or "").strip()
    prompt = (args.get("prompt") or "").strip()
    if not specialist_id:
        return {"error": "specialist_id is required"}
    if not prompt:
        return {"error": "prompt is required"}

    registry = get_agent_registry()
    agent = registry.get(specialist_id)
    if agent is None:
        return {
            "error": (
                f"unknown specialist_id: {specialist_id!r}. "
                f"Call cyrenza.list_specialists to discover valid ids."
            ),
        }

    # Build the minimal AuthContext + ChatRequest the pipeline
    # expects. MCP doesn't carry conversation history; each invoke
    # is a single-shot turn (the MCP client is responsible for
    # carrying state if it wants multi-turn).
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import ChatRequest
    from cyrenza.pipeline.stream import run_pipeline_sync

    auth = AuthContext(
        user_id=ctx.user_id,
        tenant_id=ctx.tenant_id,
        email="",  # MCP carries no email on the context
        role="user",
    )
    attachments = args.get("attachments") or []
    if not isinstance(attachments, list):
        attachments = []
    request = ChatRequest(
        message=prompt,
        conversation_id=None,
        agent_id=specialist_id,
        workspace_id=ctx.workspace_id,
        # MCP clients explicitly opt in to a specialist; bypass the
        # router so the caller's choice is honoured (otherwise the
        # router might route to a sibling specialist if the prompt
        # looks like a better match).
        override_routing=False,
        vault_file_ids=[
            str(a) for a in attachments if isinstance(a, str)
        ],
        # MCP responses are returned whole — no streaming yet — so
        # toggle the request's ``stream`` field off. The sync path
        # collects every SSE delta and returns the final ChatResponse.
        stream=False,
        # MCP runs are batch-style; we want the deliverable, not the
        # reasoning trace, so hide the thinking blocks.
        show_thinking=False,
    )

    try:
        # ctx.db is the AsyncSession; ctx doesn't carry a Redis
        # client because MCP single-shot doesn't need it for state.
        # run_pipeline_sync expects redis — pass a no-op shim so the
        # negative-cache + accumulator code paths short-circuit
        # gracefully rather than crash on attribute access.
        redis = _MCPRedisShim()
        response = await run_pipeline_sync(
            request=request, auth=auth, registry=registry,
            db=ctx.db, redis=redis,
        )
    # rationale: pipeline failure surfaces to the MCP client as a
    # structured error rather than a JSON-RPC exception; downstream
    # callers can retry or surface to the user.
    except Exception as e:
        return {
            "error": f"specialist_execution_failed: {type(e).__name__}",
            "detail": str(e)[:500],
        }

    return {
        "specialist_id": agent.agent_id,
        "specialist_name": agent.name,
        "industry": agent.industry,
        "message_id": getattr(response, "message_id", "") or "",
        "conversation_id": (
            getattr(response, "conversation_id", "") or ""
        ),
        "content": getattr(response, "content", "") or "",
        "usage": {
            "input_tokens": getattr(
                getattr(response, "usage", None), "input_tokens", 0,
            ),
            "output_tokens": getattr(
                getattr(response, "usage", None), "output_tokens", 0,
            ),
            "total_tokens": getattr(
                getattr(response, "usage", None), "total_tokens", 0,
            ),
        },
        "status": "completed",
    }


class _MCPRedisShim:
    """No-op Redis stand-in for the MCP invocation path.

    MCP single-shot calls don't carry session state — there's no
    conversation_id to look up an accumulator for, no rate-limit
    bucket to consult (the API-key middleware already gated the
    parent JSON-RPC call). Rather than require an MCP caller to
    provision Redis, we hand the pipeline an object that returns
    None / 0 for every operation it tries; the pipeline's
    best-effort cache + accumulator branches treat the absence as
    "no cached state" and proceed cleanly.
    """

    async def get(self, *args, **kwargs):
        return None

    async def set(self, *args, **kwargs):
        return None

    async def setex(self, *args, **kwargs):
        return None

    async def delete(self, *args, **kwargs):
        return 0

    async def expire(self, *args, **kwargs):
        return False

    async def incr(self, *args, **kwargs):
        return 1

    async def lpush(self, *args, **kwargs):
        return 0

    async def rpush(self, *args, **kwargs):
        return 0

    async def lrange(self, *args, **kwargs):
        return []

    async def exists(self, *args, **kwargs):
        return 0

    async def hget(self, *args, **kwargs):
        return None

    async def hset(self, *args, **kwargs):
        return 0

    async def hgetall(self, *args, **kwargs):
        return {}

    async def keys(self, *args, **kwargs):
        return []

    async def ttl(self, *args, **kwargs):
        return -1

    def pipeline(self, *args, **kwargs):
        return self

    async def execute(self, *args, **kwargs):
        return []


# ---------------------------------------------------------------------------
# Tool: cyrenza.list_specialists  (helper — not in the original plan
# but trivially useful for an MCP client to discover what specialists
# exist before calling invoke_specialist).
# ---------------------------------------------------------------------------


async def _execute_list_specialists(
    args: dict[str, Any], ctx: MCPToolContext,
) -> dict[str, Any]:
    """Return a paginated list of available specialists for the tenant."""
    from cyrenza.agents.registry import get_registry as get_agent_registry

    industry = (args.get("industry") or "").strip().lower()
    limit = min(int(args.get("limit", 50) or 50), 200)
    registry = get_agent_registry()

    if industry:
        agents = registry.get_by_industry(industry)
    else:
        agents = registry.list_all()

    # Drop internal/system agents (industry starts with _).
    visible = [
        a for a in agents
        if not (a.industry or "").startswith("_")
    ][:limit]

    return {
        "industry_filter": industry or None,
        "specialist_count": len(visible),
        "specialists": [
            {
                "specialist_id": a.agent_id,
                "name": a.name,
                "industry": a.industry,
                "archetype": a.archetype,
            }
            for a in visible
        ],
    }


# ---------------------------------------------------------------------------
# Tool: cyrenza.create_artifact  (non-synthesis path — uses pre-
# supplied content; full synthesis lands with streaming in the
# follow-on batch).
# ---------------------------------------------------------------------------


async def _execute_create_artifact(
    args: dict[str, Any], ctx: MCPToolContext,
) -> dict[str, Any]:
    """Render OR synthesise an artifact and return the bytes.

    Two execution paths:

      * **Pass-through render** — caller supplies ``content``;
        server renders via ``RENDERERS[fmt].render(spec)`` and returns
        the bytes. No reviewer loop, no quality gate, no synthesis.
        Lightweight + fast; suitable when the caller already has
        polished content (e.g. a notebook export).
      * **Full synthesis** (Phase I verification, 2026-05-17) — caller
        supplies ``findings`` (the same dict shape the chat
        ``create_artifact`` tool accepts); server routes through the
        full synthesis engine — six-marker provenance, quality gate
        with tier escalation, reviewer agent loop, integrity gate,
        persistence to ``ArtifactRow`` — and returns the bytes
        alongside the persisted ``artifact_id`` so the MCP client
        can deep-link the artifact in its UI. Equivalent to what a
        Cyrenza chat user gets via the in-app ``create_artifact``
        tool.

    The path is chosen by which fields the caller supplies:
    ``findings`` triggers synthesis; otherwise content/sections
    trigger render.
    """
    import base64

    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec

    title = (args.get("title") or "").strip()
    fmt = (args.get("format") or "").strip().lower()
    if not title:
        return {"error": "title is required"}
    if fmt not in RENDERERS:
        return {
            "error": (
                f"unsupported format: {fmt!r}. "
                f"Supported: {sorted(RENDERERS.keys())}"
            ),
        }

    findings = args.get("findings")
    if isinstance(findings, dict) and findings:
        # Full synthesis path — delegate to the chat tool so MCP
        # clients get the same reviewer-loop + persistence behaviour
        # in-app users get.
        return await _execute_create_artifact_synthesis(
            args=args, ctx=ctx, title=title, fmt=fmt,
        )

    # Pass-through render path.
    content = (args.get("content") or "").strip()
    if not content:
        return {
            "error": (
                "content is required for render-only path. "
                "Pass 'findings' instead to run the full synthesis "
                "+ reviewer pipeline."
            ),
        }
    branding = args.get("branding") or {}
    spec = RenderSpec(
        title=title, content=content,
        sections=args.get("sections") or [],
        branding=branding if isinstance(branding, dict) else None,
        professional_format=bool(args.get("professional_format", True)),
    )
    try:
        blob = RENDERERS[fmt].render(spec)
    # rationale: MCP path returns structured JSON-RPC error rather than propagating; external client surfaces to user
    except Exception as e:
        return {"error": f"artifact_render_failed: {e!s}"[:500]}
    return {
        "title": title,
        "format": fmt,
        "size_bytes": len(blob),
        "content_base64": base64.b64encode(blob).decode("ascii"),
        "synthesis_used": False,
    }


async def _execute_create_artifact_synthesis(
    *,
    args: dict[str, Any], ctx: MCPToolContext,
    title: str, fmt: str,
) -> dict[str, Any]:
    """Phase I verification (2026-05-17) — full synthesis path.

    Builds a minimal ToolContext wrapping the MCPToolContext + a
    no-op Redis shim, then delegates to the existing
    ``CreateArtifactTool.execute`` so the full reviewer loop +
    quality gate + persistence ships. Returns the artifact_id +
    rendered bytes + synthesis metadata so the MCP client can
    surface the same info chat users see.
    """
    import base64

    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.create_artifact import CreateArtifactTool

    branding = args.get("branding") or {}
    tool_ctx = ToolContext(
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        workspace_id=ctx.workspace_id,
        db=ctx.db,
        redis=_MCPRedisShim(),
        conversation_id=None,
        message_id=None,
        agent_name="MCP Client",
    )
    tool_args = {
        "title": title,
        "format": fmt,
        "findings": args["findings"],
        "audience": args.get("audience", "executive"),
        "artifact_type": args.get("artifact_type") or "generic_report",
        "branding": branding if isinstance(branding, dict) else {},
    }
    if args.get("narrative"):
        tool_args["narrative"] = args["narrative"]
    if args.get("professional_format") is not None:
        tool_args["professional_format"] = bool(
            args["professional_format"]
        )

    tool = CreateArtifactTool()
    try:
        result = await tool.execute(tool_args, tool_ctx)
    # rationale: synthesis failure → structured MCP error; client
    # can surface to the user + retry.
    except Exception as e:
        return {
            "error": f"synthesis_failed: {type(e).__name__}",
            "detail": str(e)[:500],
        }
    if result.is_error:
        return {
            "error": "synthesis_returned_error",
            "detail": (result.error_message or "")[:500],
        }
    data = result.data or {}
    blob_b64 = ""
    raw_bytes = data.get("bytes")
    if isinstance(raw_bytes, (bytes, bytearray)):
        blob_b64 = base64.b64encode(bytes(raw_bytes)).decode("ascii")
    synthesis = data.get("synthesis") or {}
    return {
        "title": title,
        "format": fmt,
        "size_bytes": data.get("size_bytes") or len(raw_bytes or b""),
        "artifact_id": data.get("artifact_id"),
        "content_base64": blob_b64,
        "synthesis_used": bool(synthesis.get("used", True)),
        "synthesis_model": synthesis.get("model"),
        "quality_score": synthesis.get("quality_score"),
        "word_count": synthesis.get("word_count"),
        "review_status": data.get("review_status"),
    }


# ---------------------------------------------------------------------------
# Registry — exported as ``MCP_TOOLS``.
# ---------------------------------------------------------------------------


def _build_mcp_tools() -> dict[str, MCPToolDefinition]:
    return {
        "cyrenza.firm_knowledge_check": MCPToolDefinition(
            name="cyrenza.firm_knowledge_check",
            description=(
                "Verification-Before-Denial: check whether the firm "
                "has previously produced, concluded, committed to, "
                "or addressed something on a given topic. Returns "
                "matching firm-generated + firm-authored-legacy "
                "artifacts. REQUIRED before any categorical claim "
                "about firm history. The denial_class field is "
                "'absent_results' when nothing matches + 'verified' "
                "when hits exist."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "Free-text description of the firm work being "
                            "checked. Be specific."
                        ),
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Max hits (default 8, max 20).",
                        "default": 8,
                    },
                },
                "required": ["query"],
            },
            execute=_execute_firm_knowledge_check,
        ),
        "cyrenza.vault_search": MCPToolDefinition(
            name="cyrenza.vault_search",
            description=(
                "Hybrid (filename + semantic) search across the "
                "tenant's vault. Returns ranked files with snippet "
                "previews + match-type tags."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query (≥3 chars).",
                    },
                    "document_type": {
                        "type": "string",
                        "description": (
                            "Optional filter by type "
                            "(pdf | docx | xlsx | csv | ...)."
                        ),
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Max hits (default 10, max 30).",
                        "default": 10,
                    },
                },
                "required": ["query"],
            },
            execute=_execute_vault_search,
        ),
        "cyrenza.invoke_specialist": MCPToolDefinition(
            name="cyrenza.invoke_specialist",
            description=(
                "Invoke a Cyrenza specialist agent. Pass a "
                "specialist_id (use cyrenza.list_specialists to "
                "discover) + a prompt; returns the specialist's "
                "metadata + a status acknowledgement. Phase I batch 1 "
                "is a queued/acknowledge path; streaming MCP progress "
                "notifications + full synchronous execution ship in a "
                "follow-on batch."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "specialist_id": {
                        "type": "string",
                        "description": (
                            "Cyrenza specialist id "
                            "(e.g. 'finance-cma', 'legal-contract-review')."
                        ),
                    },
                    "prompt": {
                        "type": "string",
                        "description": "The user prompt for the specialist.",
                    },
                    "attachments": {
                        "type": "array",
                        "description": (
                            "Optional list of vault file_ids to attach."
                        ),
                        "items": {"type": "string"},
                    },
                },
                "required": ["specialist_id", "prompt"],
            },
            execute=_execute_invoke_specialist,
        ),
        "cyrenza.list_specialists": MCPToolDefinition(
            name="cyrenza.list_specialists",
            description=(
                "List the Cyrenza specialists available to the tenant. "
                "Useful as a discovery call before "
                "cyrenza.invoke_specialist. Filter by industry "
                "(legal | finance | insurance | consulting | marketing "
                "| business | commercial_real_estate | "
                "residential_real_estate)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "industry": {
                        "type": "string",
                        "description": (
                            "Optional industry filter. Omit for all."
                        ),
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max results (default 50, max 200).",
                        "default": 50,
                    },
                },
            },
            execute=_execute_list_specialists,
        ),
        "cyrenza.create_artifact": MCPToolDefinition(
            name="cyrenza.create_artifact",
            description=(
                "Render OR synthesise an artifact. Two paths:\n\n"
                "1. RENDER-ONLY (pass 'content') — server renders "
                "the bytes via the renderer registry. No reviewer, "
                "no quality gate, no persistence.\n\n"
                "2. FULL SYNTHESIS (pass 'findings') — Phase I "
                "verification path: server runs the same engine "
                "in-app users hit — six-marker provenance + quality "
                "gate + reviewer-agent loop + integrity gate + "
                "persistence — and returns the artifact_id + bytes + "
                "quality_score + review_status. Use this when the "
                "MCP client wants the full Cyrenza output, not just "
                "a render of pre-supplied text."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "format": {
                        "type": "string",
                        "description": (
                            "One of: docx | pdf | pptx | xlsx | html | "
                            "markdown | txt | json | csv."
                        ),
                    },
                    "content": {
                        "type": "string",
                        "description": (
                            "RENDER-ONLY path: body content. Markdown "
                            "for DOCX / PDF / HTML / PPTX; ignored "
                            "when 'sections' is set."
                        ),
                    },
                    "findings": {
                        "type": "object",
                        "description": (
                            "FULL SYNTHESIS path: structured findings "
                            "dict (same shape the in-app create_artifact "
                            "tool accepts). When present, the synthesis "
                            "+ reviewer loop runs."
                        ),
                    },
                    "narrative": {
                        "type": "string",
                        "description": (
                            "FULL SYNTHESIS path: optional narrative "
                            "text the agent would have written; informs "
                            "synthesis."
                        ),
                    },
                    "audience": {
                        "type": "string",
                        "description": (
                            "FULL SYNTHESIS path: target audience "
                            "(executive | technical | board | etc.). "
                            "Drives tone + length."
                        ),
                    },
                    "artifact_type": {
                        "type": "string",
                        "description": (
                            "FULL SYNTHESIS path: artifact-type slug "
                            "(e.g. 'cma', 'fairness_opinion', "
                            "'memo'). Drives template + reviewer "
                            "selection."
                        ),
                    },
                    "sections": {
                        "type": "array",
                        "description": (
                            "Optional structured sections list "
                            "(RENDER-ONLY path)."
                        ),
                    },
                    "branding": {
                        "type": "object",
                        "description": (
                            "Optional branding overrides "
                            "(primary_color, company_name, locale)."
                        ),
                    },
                    "professional_format": {
                        "type": "boolean",
                        "default": True,
                    },
                },
                "required": ["title", "format"],
            },
            execute=_execute_create_artifact,
        ),
    }


MCP_TOOLS: dict[str, MCPToolDefinition] = _build_mcp_tools()


__all__ = [
    "MCPToolContext",
    "MCPToolDefinition",
    "MCPToolExecute",
    "MCP_TOOLS",
]
