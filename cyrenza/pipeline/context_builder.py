"""Pre-loop setup helpers for the agentic pipeline.

Extracted from ``pipeline/stream.py`` in Phase D1 (2026-04-16) to reduce
that file's surface area. Everything here runs BEFORE the agentic loop:

* Title generation & sanitisation
* Attachment-based industry hint probing
* Tenant context assembly
* Agent resolution (explicit / continuation / auto-route)
* Thinking-budget computation
* Message-list assembly (few-shot + history + new message)
"""

from __future__ import annotations

import re
from typing import Any

import structlog

from cyrenza.agents.registry import AgentRegistry, LoadedAgent
from cyrenza.auth.middleware import AuthContext
from cyrenza.llm.providers import BlockDelta
from cyrenza.models import ChatRequest
from cyrenza.pipeline.prompt import build_few_shot_messages

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Title generation constants
# ---------------------------------------------------------------------------

TITLE_MAX_LEN = 60

# Models love rendering titles as "**Bold**", "`code`", "Title: ...",
# or "[Topic](link)". Strip every common markdown / prefix pattern
# before the title hits ``ConversationRow.title`` -- the FE renders
# titles as plain text and any leftover markdown shows up raw.
_TITLE_PREFIX_RE = re.compile(
    r"^\s*(?:title|conversation|chat|topic|subject)\s*[:\-\u2013\u2014]\s*",
    re.IGNORECASE,
)
_TITLE_MD_LINK_RE = re.compile(
    r"\[([^\]]+)\]\((?:[^)]*)\)"
)
# Bare bracket notation "[SOX] compliance" -- keep the text, drop the
# brackets. Applied AFTER the full markdown-link pass so real links
# are handled first (their inner text is already unwrapped by then).
# Conservative: inner text must be short + alphanumeric-ish so we
# don't strip legitimate bracketed content like citation fragments.
_TITLE_BARE_BRACKET_RE = re.compile(
    r"\[([A-Za-z0-9][A-Za-z0-9 _.\-]{0,30})\]"
)
_TITLE_CODE_FENCE_RE = re.compile(
    r"^\s*```[a-zA-Z]*\s*|\s*```\s*$"
)
_TITLE_MD_CHARS_RE = re.compile(r"[*_`#~>]")
_TITLE_TRAILING_PUNCT_RE = re.compile(
    r"[\s\.,;:!?\-\u2013\u2014]+$"
)
_TITLE_LEADING_PUNCT_RE = re.compile(
    r"^[\s\.,;:!?\-\u2013\u2014]+"
)
_TITLE_QUOTE_CHARS = '"\'\u201c\u201d\u2018\u2019\u00ab\u00bb'


def clean_conversation_title(raw: str, *, max_len: int = TITLE_MAX_LEN) -> str:
    """Sanitise a generated conversation title.

    Strips markdown emphasis / code fences / link syntax / common
    prefixes ("Title:", "Conversation:") / wrapping quotes / trailing
    punctuation. Truncates to ``max_len`` and trims again so we never
    leave a hanging hyphen at the end.

    Returns the sanitised string. Returns "" when the input is empty
    or becomes empty after cleaning -- callers fall back to the
    user-message snippet in that case.
    """
    if not raw:
        return ""
    s = str(raw).strip()
    # Code fences first -- they may wrap the entire title.
    s = _TITLE_CODE_FENCE_RE.sub("", s).strip()
    # Markdown links: keep the visible text, drop the URL.
    s = _TITLE_MD_LINK_RE.sub(r"\1", s)
    # Bare brackets: "[SOX] compliance" -> "SOX compliance". Inner
    # text must be short + alphanumeric-ish to avoid false strips.
    s = _TITLE_BARE_BRACKET_RE.sub(r"\1", s)
    # Strip markdown emphasis / heading / blockquote chars BEFORE
    # the prefix check, so "**Title**: foo" reduces to "Title: foo"
    # which the prefix regex can then catch.
    s = _TITLE_MD_CHARS_RE.sub("", s)
    # Common LLM prefix: "Title: ...", "Conversation: ...". Loop
    # twice because nested forms ("Title: Conversation: ...") show up.
    for _ in range(2):
        prev = s
        s = _TITLE_PREFIX_RE.sub("", s).strip()
        if s == prev:
            break
    # Wrapping quotes (straight + curly + guillemets). Loop because
    # models sometimes nest: "**'Title'**".
    for _ in range(3):
        prev = s
        s = s.strip().strip(_TITLE_QUOTE_CHARS)
        if s == prev:
            break
    # Collapse whitespace runs.
    s = " ".join(s.split())
    # Trim leading + trailing punctuation that often survives.
    s = _TITLE_LEADING_PUNCT_RE.sub("", s)
    s = _TITLE_TRAILING_PUNCT_RE.sub("", s)
    # Truncate AFTER cleanup so we don't slice mid-markdown-pair.
    if len(s) > max_len:
        s = s[:max_len].rstrip()
        # Avoid ending mid-word.
        if " " in s and not s.endswith(("\u2026", "...")):
            s = s.rsplit(" ", 1)[0]
    return s.strip()


_TITLE_SYSTEM_PROMPT = (
    "You generate conversation titles. You are NOT a chat assistant for "
    "this turn \u2014 do not answer, refuse, or comment on the user's "
    "request; produce ONLY a topic title that names what the "
    "conversation is about. Pre-2026-05-19 this prompt did not forbid "
    "responding, and small models confabulated refusals ('I don't have "
    "access to any attached vault file') as the title.\n"
    "\n"
    "Hard rules:\n"
    "- Output 4-7 words. ONLY the title text. No preamble, no quotes, "
    "no trailing punctuation.\n"
    "- NEVER refuse, apologise, or describe your limitations. NEVER "
    "start with 'I' or 'Sorry'. If the user message is ambiguous, "
    "title it by its NOUN topic (e.g. 'Attached File Memo Request').\n"
    "- Plain text. NEVER include markdown \u2014 no **bold**, "
    "*italic*, `backticks`, # heading marks, > blockquotes, "
    "underscores, or [bracket](link) syntax.\n"
    "- No 'Title:' or 'Conversation:' prefix.\n"
    "- Title case (Capitalised Words). No emojis.\n"
    "Examples:\n"
    "  Q3 Earnings Review\n"
    "  Sea Point CMA Build\n"
    "  Vendor Contract Risk Review\n"
    "  Attached File Summary Request"
)


# 2026-05-19 \u2014 reject titles that read like a refusal/declination
# rather than a topic name. Cheap background models sometimes treat
# the message as a request to answer and produce a refusal-shaped
# sentence in the title slot. Caller falls back to the deterministic
# heuristic title when this fires.
_TITLE_REFUSAL_PATTERN = re.compile(
    r"\b(?:"
    r"i\s+(?:don['\u2019]?t|do\s+not|can(?:no|')t|cannot|am\s+unable|"
    r"don['\u2019]?t\s+have)"
    r"|sorry"
    r"|unable\s+to"
    r"|no\s+(?:file|access|attachment)"
    r"|haven['\u2019]?t\s+(?:been|received|seen)"
    r"|there\s+(?:is|are)\s+no\s+(?:file|attachment)"
    r")\b",
    re.IGNORECASE,
)


def _looks_like_refusal_title(title: str) -> bool:
    """True when a generated title reads as a refusal/declination
    rather than a topic name \u2014 e.g. 'I don't have access to any
    attached vault file'. Caller drops these and uses the deterministic
    fallback so the conversation list never shows a refusal as a
    title."""
    return bool(title) and bool(_TITLE_REFUSAL_PATTERN.search(title))


async def _generate_title_inline(user_message: str, api_key: str) -> str | None:
    """Generate a short conversation title using the cheapest available model.

    Tries the background model first, then walks the fallback chain.
    Returns the title string or None on failure -- never raises. The
    returned title has been sanitised by :func:`clean_conversation_title`
    so callers can persist it directly.
    """
    from cyrenza.llm.providers import get_provider
    from cyrenza.llm.registry import (
        BACKGROUND_MODEL,
        get_fallback_models,
        live_equivalent_model,
    )
    from cyrenza.llm.registry import get_model as _get_model

    msgs = [{"role": "user", "content": user_message[:500]}]

    # Try background model first, then its fallback chain
    bg_model = _get_model(BACKGROUND_MODEL)
    models_to_try = [bg_model] + get_fallback_models(bg_model.provider)

    for model in models_to_try:
        try:
            # Redirect the billing-dead model id to the live equivalent so the
            # direct provider.stream() call never hits a dead provider (the
            # all-Bedrock config maps OpenAI tier models to Claude on Bedrock).
            # stream_with_fallback does this for the main loop.
            model = live_equivalent_model(model)
            provider = get_provider(model.provider)
            title_text = ""
            event_iter = provider.stream(
                model=model,
                system_prompt=_TITLE_SYSTEM_PROMPT,
                messages=msgs,
                tools=None,
                temperature=0.3,
                max_tokens=30,
            )
            async for event in event_iter:
                if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                    title_text += event.text

            title = clean_conversation_title(title_text)
            if title and _looks_like_refusal_title(title):
                # Cheap background model confabulated a refusal as the
                # title (e.g. "I don't have access to any attached
                # vault file"). Drop it; caller falls back to the
                # deterministic heuristic so the user never sees a
                # refusal-shaped title.
                logger.warning(
                    "title_rejected_refusal_shaped",
                    candidate=title[:120],
                    model=model.model_id,
                )
                continue
            if title:
                logger.debug("title_generated", title=title, model=model.model_id)
                return title
        # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
        except Exception as e:
            logger.debug("title_generation_failed", model=model.model_id, error=str(e))
            continue

    logger.warning("title_generation_all_failed", models=[m.model_id for m in models_to_try])
    return None


def _generate_title_fallback(user_message: str, max_len: int = TITLE_MAX_LEN) -> str:
    """Generate a fallback title from the user message.

    Uses first sentence boundary within max_len, or truncates with
    ellipsis. Always passes through :func:`clean_conversation_title`
    so a user message that happens to contain markdown ("**urgent**:
    review this") doesn't leak markdown into the title bar.
    """
    text = (user_message or "").strip()
    if not text:
        return "New conversation"
    candidate = ""
    for sep in (".", "?", "!", "\n"):
        idx = text.find(sep, 0, max_len)
        if idx != -1:
            candidate = text[: idx + 1]
            break
    if not candidate:
        candidate = text[:max_len] + ("..." if len(text) > max_len else "")
    cleaned = clean_conversation_title(candidate, max_len=max_len)
    return cleaned or "New conversation"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _fetch_attachment_industry_hint(
    vault_file_ids: list[str],
    tenant_id: str,
    db: Any,
    max_files: int = 20,
) -> str | None:
    """
    Peek at attached vault file filenames to infer an industry routing hint.

    This is a CHEAP probe that runs BEFORE routing so Phase 3 can use the
    hint as an additive bias. Only one SELECT of filename + tenant_id filter
    for tenant safety. Content inspection is out of scope (Tier 3 future work).

    Returns the inferred industry string (e.g., "legal") or None if there's
    no confident hint. See `cyrenza/agents/routing_pre_and_post.py` for
    the pattern dictionary.
    """
    if not vault_file_ids or not db:
        return None

    try:
        from sqlalchemy import select

        from cyrenza.agents.routing_pre_and_post import (
            infer_industry_from_filenames,
        )
        from cyrenza.models import VaultFileRow

        ids = list(vault_file_ids)[:max_files]  # cap to avoid N+1 pathology
        stmt = select(VaultFileRow.filename).where(
            VaultFileRow.id.in_(ids),
            VaultFileRow.tenant_id == tenant_id,
            VaultFileRow.deleted_at.is_(None),
        )
        result = await db.execute(stmt)
        filenames = [row[0] for row in result.all() if row[0]]
        hint = infer_industry_from_filenames(filenames)
        return hint.industry
    # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
    except Exception as _e:
        logger.debug(
            "attachment_hint_probe_failed",
            error=str(_e)[:200],
        )
        return None


async def _build_tenant_context(
    request: ChatRequest,
    auth: AuthContext,
    db: Any,
    *,
    stream_id: str | None = None,
    request_id: str | None = None,
) -> TenantContext:
    """
    Assemble the TenantContext that the router needs for tenant-safe routing.

    Reads:
      - auth.tenant_id / user_id
      - TenantRow.enabled_industries + settings.disabled_agents
      - WorkspaceRow.settings.default_agent_id + .default_industry (or .industry)
      - Attachment filenames (for industry hint)

    The result is a frozen dataclass that the router never mutates. It's the
    single source of tenant-scoped truth for one routing call.
    """
    from cyrenza.agents.router import TenantContext
    from cyrenza.models import TenantRow, WorkspaceRow

    enabled_industries: list[str] = []
    disabled_agents: list[str] = []
    workspace_default_agent: str | None = None
    workspace_industry: str | None = None

    # Tenant-level entitlements
    if db and auth.tenant_id:
        try:
            tenant = await db.get(TenantRow, auth.tenant_id)
            if tenant:
                enabled_industries = list(tenant.enabled_industries or [])
                disabled_agents = list(
                    (tenant.settings or {}).get("disabled_agents", [])
                )
        # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
        except Exception as _e:
            logger.debug("tenant_context_load_failed", error=str(_e)[:200])

    # Workspace-level defaults
    if db and request.workspace_id:
        try:
            ws = await db.get(WorkspaceRow, request.workspace_id)
            if ws:
                ws_settings = ws.settings or {}
                workspace_default_agent = ws_settings.get("default_agent_id")
                workspace_industry = (
                    ws_settings.get("default_industry") or ws.industry
                )
        # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
        except Exception as _e:
            logger.debug("workspace_context_load_failed", error=str(_e)[:200])

    # Attachment industry hint
    attachment_hint = await _fetch_attachment_industry_hint(
        vault_file_ids=list(request.vault_file_ids or []),
        tenant_id=auth.tenant_id,
        db=db,
    )

    return TenantContext(
        tenant_id=auth.tenant_id,
        enabled_industries=enabled_industries,
        disabled_agents=disabled_agents,
        workspace_id=request.workspace_id,
        workspace_industry=workspace_industry,
        workspace_default_agent=workspace_default_agent,
        attachment_industry_hint=attachment_hint,
        user_id=auth.user_id,
        conversation_id=request.conversation_id,
        stream_id=stream_id,
        request_id=request_id,
    )


async def _resolve_agent(
    request: ChatRequest,
    auth: AuthContext,
    registry: AgentRegistry,
    db: Any = None,
    *,
    stream_id: str | None = None,
    request_id: str | None = None,
) -> tuple[LoadedAgent, RouteDecision]:
    """
    Resolve which agent handles this request.

    Resolution priority (each step validates tenant membership):
      1. Explicit `request.agent_id` -- tenant-validated before return
      2. Conversation continuation lock -- tenant re-validated on every turn;
         bypassable via `request.override_routing=True`
      3. Auto-route via route_to_agent -- tenant filtering enforced in the
         router itself (Phase 2 of the cascade)

    Returns (agent, routing_decision) so the pipeline can stream routing
    metadata to the frontend and persist it to the audit table.
    """
    from cyrenza.agents.router import RouteDecision, route_to_agent

    # Build the tenant context once -- the router will use it for filtering
    # and the decision handlers below use it for defense-in-depth validation.
    tenant_ctx = await _build_tenant_context(
        request, auth, db,
        stream_id=stream_id, request_id=request_id,
    )

    # Helper: does `agent_id` belong to the tenant's allowed set? We lean on
    # registry.get_for_tenant so tenant filtering has a single source of truth.
    def _agent_in_allowed_set(agent_id: str) -> bool:
        allowed = registry.get_for_tenant(
            enabled_industries=tenant_ctx.enabled_industries,
            disabled_agents=tenant_ctx.disabled_agents,
        )
        return any(a.agent_id == agent_id for a in allowed)

    # 1. Explicit agent_id (tenant-validated)
    if request.agent_id:
        agent = registry.get(request.agent_id)
        if not agent:
            raise ValueError(f"Agent '{request.agent_id}' not found")
        if not _agent_in_allowed_set(agent.agent_id):
            raise ValueError(
                f"Agent '{request.agent_id}' is not enabled for your tenant"
            )
        decision = RouteDecision(
            agent_id=agent.agent_id,
            agent_name=agent.name,
            industry=agent.industry,
            confidence=1.0,
            reason="User selected agent",
            source="explicit",
            confidence_tier="high",
        )
        return agent, decision

    # 2. Conversation continuation (tenant re-validated; override bypassable)
    if (
        request.conversation_id
        and db
        and not getattr(request, "override_routing", False)
    ):
        from cyrenza.models import ConversationRow
        try:
            conv = await db.get(ConversationRow, request.conversation_id)
        # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
        except Exception:
            conv = None
        if (
            conv
            and conv.agent_id
            and conv.tenant_id == auth.tenant_id
            and _agent_in_allowed_set(conv.agent_id)
        ):
            existing_agent = registry.get(conv.agent_id)
            if existing_agent:
                decision = RouteDecision(
                    agent_id=existing_agent.agent_id,
                    agent_name=existing_agent.name,
                    industry=existing_agent.industry,
                    confidence=1.0,
                    reason="Continuing conversation with same agent",
                    source="continuation",
                    confidence_tier="high",
                )
                return existing_agent, decision

    # 3. Auto-route via the new router (tenant filter enforced inside)
    agent, decision = await route_to_agent(
        request.message,
        registry,
        tenant_ctx=tenant_ctx,
        db=db,
    )

    # Defense-in-depth: verify the chosen agent really is in the allowed set.
    # Phase 2 guarantees this, but we double-check here because a mistake
    # slipping through means we'd leak a non-entitled agent to the user.
    if not _agent_in_allowed_set(agent.agent_id):
        logger.error(
            "routing_tenant_filter_bypass",
            chosen=agent.agent_id,
            tenant_id=auth.tenant_id,
        )
        raise ValueError(
            f"Routing returned agent '{agent.agent_id}' "
            "outside the tenant's allowed set"
        )

    return agent, decision


def _compute_thinking_budget(
    base_budget: int,
    context_tokens: int,
    num_files: int,
    message_tokens: int,
) -> int:
    """
    Scale thinking budget with input complexity.

    The base_budget (from archetype config) is the starting point for a simple
    single-message, no-file request. We scale up when the task is more complex:
    - More context tokens -> more material to reason about
    - More files -> more cross-referencing needed
    - Longer messages -> more nuanced instructions to parse

    Returns a budget between base_budget and 3x base_budget.
    """
    budget = base_budget

    # Scale for context volume: +50% at 10K tokens, +100% at 50K+
    if context_tokens > 50_000:
        budget = int(budget * 2.0)
    elif context_tokens > 20_000:
        budget = int(budget * 1.5)
    elif context_tokens > 5_000:
        budget = int(budget * 1.25)

    # Scale for multi-file cross-referencing: +25% per file beyond 1, up to +100%
    if num_files > 1:
        file_multiplier = min(2.0, 1.0 + (num_files - 1) * 0.25)
        budget = int(budget * file_multiplier)

    # Scale for complex instructions: +25% for long messages (500+ tokens)
    if message_tokens > 500:
        budget = int(budget * 1.25)

    # Cap at 3x base to avoid runaway budgets
    return min(budget, base_budget * 3)


def _build_messages(
    history: list[dict[str, Any]],
    user_message: str,
    agent_spec: dict[str, Any],
    workflow_context: Any = None,
) -> list[dict[str, Any]]:
    """Assemble the message list: few-shot + history + new message.

    When `workflow_context` is provided (request came from a saved workflow),
    the workflow's golden examples are appended to the few-shot list AFTER
    the agent's built-in examples -- same role/content shape.
    """
    messages: list[dict[str, Any]] = []

    # Few-shot examples (agent's built-ins + workflow golden examples)
    few_shot = build_few_shot_messages(agent_spec, workflow_context=workflow_context)
    messages.extend(few_shot)

    # Conversation history
    messages.extend(history)

    # New user message
    messages.append({"role": "user", "content": user_message})

    return messages
