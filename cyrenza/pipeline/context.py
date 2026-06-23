"""
Context compilation: multi-source fetch, token budget packing,
PII redaction, provenance tracking, deterministic ordering.

The 5 real CCF capabilities. No graph traversal, no semantic dedup,
no budget compression, no 4-database persistence.
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# Phase 6 — degraded-mode signals propagate from deep helpers
# (``_fetch_vault_documents``, ``pack_fragments_to_budget``,
# ``redact_fragments``) up to ``compile_context`` without churning
# every helper signature. ``compile_context`` snapshots the ContextVar
# at entry and reads it before returning. The Var is async-safe;
# concurrent ``compile_context`` calls each see their own flags.
_CTX_DEGRADED_FLAGS: contextvars.ContextVar[dict[str, Any] | None] = (
    contextvars.ContextVar("_CTX_DEGRADED_FLAGS", default=None)
)


def _mark_ctx_degraded(reason: str, **detail: Any) -> None:
    """Record a degraded-mode signal for the current ``compile_context``
    call. First-writer-wins for the headline reason; detail keys
    accumulate across all writers."""
    flags = _CTX_DEGRADED_FLAGS.get()
    if flags is None:
        # Outside a compile_context call — silently no-op.
        return
    if not flags.get("reason"):
        flags["reason"] = reason
    flags.setdefault("detail", {}).update(detail)

import structlog
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.models import (
    ArtifactRow,
    ConversationRow,
    MemoryRow,
    MessageRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)

logger = structlog.get_logger(__name__)


# Phase 6 — request-hash cache constants. The key prefix is isolated
# so ops can FLUSH this namespace if a schema change invalidates cached
# shapes. 30s TTL trades freshness (pending vault uploads appear on
# the next turn) for a material hit rate on retry / refresh patterns.
# v2 (2026-06-12): payloads are JSON, not pickle — `pickle.loads` on
# Redis-sourced bytes is an RCE primitive if Redis is ever compromised
# (audit finding). The version bump orphans old pickle entries; with a
# 30s TTL they age out before they could ever be read.
_CTX_CACHE_KEY_PREFIX = "cyrenza:ctx_cache:v2:"
_CTX_CACHE_TTL_SECONDS = 30


def _compiled_to_json(compiled: "CompiledContext") -> str:
    """Serialise for the cache. ``dataclasses.asdict`` recurses through
    fragments + provenance; ``FragmentType`` is a str-Enum so it lands
    as its plain value."""
    import dataclasses
    import json

    return json.dumps(dataclasses.asdict(compiled))


def _compiled_from_json(raw: bytes | str) -> "CompiledContext":
    """Rebuild a CompiledContext from the cache payload. Raises on any
    shape mismatch — the caller's fail-open catch turns that into a
    cache miss."""
    import json

    data = json.loads(raw)
    fragments = [
        ContextFragment(
            content=f["content"],
            fragment_type=FragmentType(f["fragment_type"]),
            provenance=Provenance(**f["provenance"]),
            token_estimate=f.get("token_estimate", 0),
            relevance_score=f.get("relevance_score", 0.5),
            importance_score=f.get("importance_score", 0.5),
            recency_score=f.get("recency_score", 0.5),
            content_hash=f.get("content_hash", ""),
        )
        for f in data.pop("fragments", [])
    ]
    provenance_records = [
        Provenance(**p) for p in data.pop("provenance_records", [])
    ]
    return CompiledContext(
        fragments=fragments,
        provenance_records=provenance_records,
        **data,
    )


async def _try_read_ctx_cache(request_hash: str) -> CompiledContext | None:
    """Redis-backed read of a previously-compiled context. Returns None
    on miss or on any Redis/deserialization error — the caller proceeds
    with a full compile.
    """
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        raw = await redis.get(_CTX_CACHE_KEY_PREFIX + request_hash)
        if not raw:
            return None
        return _compiled_from_json(raw)
    # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
    except Exception:
        # Redis unavailable, schema mismatch, or JSON error — fail
        # open so a broken cache never blocks context compilation.
        return None


async def _try_write_ctx_cache(request_hash: str, compiled: CompiledContext) -> None:
    """Fire-and-forget cache write with 30s TTL. Any failure is swallowed;
    a cache that cannot be written is not a request-level error.
    """
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        payload = _compiled_to_json(compiled)
        await redis.set(
            _CTX_CACHE_KEY_PREFIX + request_hash,
            payload,
            ex=_CTX_CACHE_TTL_SECONDS,
        )
    # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
    except Exception:
        return


# =============================================================================
# Data Structures
# =============================================================================

class FragmentType(str, Enum):
    IDENTITY = "identity"
    WORKSPACE = "workspace"
    # Phase 5 — the user's synthesized identity profile (preferences +
    # decisions + role). Renders under its own `## USER PROFILE` section
    # at the top of the compiled context.
    USER_PROFILE = "user_profile"
    MEMORY = "memory"
    SOURCE = "source"          # RAG chunks
    VAULT = "vault"            # Vault file references
    INLINE = "inline"          # Inline files (base64-encoded, not in vault)
    ARTIFACT = "artifact"      # Previously generated artifacts
    CONVERSATION = "conversation"
    # M3.3 — distilled agent-learned lesson (the firm's work-style learnings).
    LESSON = "lesson"


# ---------------------------------------------------------------------------
# M3.1 — memory-spine layers.
#
# Every context fragment belongs to one of the firm's memory layers. The
# composite score applies a per-layer weight so the unified context
# deliberately *blends* the layers — firm work product and the user's own
# profile/memory stay sticky under tight token budgets — rather than letting
# raw relevance/recency decide the mix incidentally. Precise weight tuning
# belongs to an eval pass (M3.1b); these are mild, defensible defaults. The
# ``agent_learned`` layer is reserved for M3.3 (lessons-as-recallable-memory)
# and has no fragment source yet.
# ---------------------------------------------------------------------------
MEMORY_LAYER_FIRM = "firm"
MEMORY_LAYER_INDIVIDUAL = "individual"
MEMORY_LAYER_AGENT_LEARNED = "agent_learned"
MEMORY_LAYER_CONVERSATION = "conversation"

_FRAGMENT_LAYER: dict[FragmentType, str] = {
    FragmentType.USER_PROFILE: MEMORY_LAYER_INDIVIDUAL,
    FragmentType.MEMORY: MEMORY_LAYER_INDIVIDUAL,
    FragmentType.IDENTITY: MEMORY_LAYER_INDIVIDUAL,
    FragmentType.SOURCE: MEMORY_LAYER_FIRM,
    FragmentType.VAULT: MEMORY_LAYER_FIRM,
    FragmentType.ARTIFACT: MEMORY_LAYER_FIRM,
    FragmentType.INLINE: MEMORY_LAYER_FIRM,
    FragmentType.WORKSPACE: MEMORY_LAYER_CONVERSATION,
    FragmentType.CONVERSATION: MEMORY_LAYER_CONVERSATION,
    FragmentType.LESSON: MEMORY_LAYER_AGENT_LEARNED,
}

# Governs firm-vs-individual-vs-conversation competition in the
# CONTESTABLE budget tier (the current turn's own documents are seated
# separately as a sacred tier — see pack_fragments_to_budget). 2026-06-13
# (context north-star pillar 1): firm work product is the moat, so it now
# out-weights personal memory in the contest — pre-fix individual (1.15)
# sat ABOVE firm (1.10), so a stale user memory could beat a firm prior
# memo / firm RAG chunk for a budget slot. These are defensible defaults;
# pillar 8's context eval tunes them against real CRE turns.
_LAYER_WEIGHT: dict[str, float] = {
    MEMORY_LAYER_FIRM: 1.20,
    MEMORY_LAYER_INDIVIDUAL: 1.10,
    MEMORY_LAYER_AGENT_LEARNED: 1.15,
    MEMORY_LAYER_CONVERSATION: 0.95,
}

# Context north-star pillar 2 — the SACRED tier. Fragments whose type is
# in this set are the documents the CURRENT TURN is about: files the user
# attached inline this turn (INLINE) and vault files referenced this turn
# (VAULT, incl. their always-cheap metadata signposts). They are seated
# in the budget BEFORE any scoring contest and are never silently
# dropped — overflow truncates with a tool-fetch breadcrumb so the agent
# knows to fetch the rest. Without this, a high-recency memory could win
# a budget slot over the rent roll the memo is built from.
_SACRED_FRAGMENT_TYPES: frozenset = frozenset({
    FragmentType.INLINE,
    FragmentType.VAULT,
})
# Sacred may consume at most this fraction of the available budget so a
# giant inline upload can't starve all retrieval + memory; the rest of
# the sacred content truncates (breadcrumbed) rather than dropping.
_SACRED_BUDGET_FRACTION = 0.85
# Even on the budget cliff (system prompt + message already fill the
# budget), carve this fraction of the GROSS budget for sacred so the
# task's own documents still reach the model. Eats into response reserve
# by design — the documents the task is about matter more than slack.
_SACRED_CLIFF_FLOOR = 0.10
_SACRED_TRUNCATE_NOTE = "\n[...truncated — fetch full content with the vault tools]"


class PIIType(str, Enum):
    EMAIL = "email"
    PHONE = "phone"
    SSN = "ssn"
    CREDIT_CARD = "credit_card"
    IP_ADDRESS = "ip_address"
    API_KEY = "api_key"


@dataclass
class Provenance:
    """Audit trail for every fragment — where it came from and how confident we are."""
    source_type: str          # "vault", "rag", "memory", "workspace", "conversation", "identity", "artifact"
    source_id: str            # File ID, chunk ID, conversation ID, user ID
    source_name: str = ""     # Human-readable: "Q3_Report.pdf", "workspace:Finance Team"
    document_id: str = ""     # Parent document for RAG chunks
    chunk_id: str = ""        # Specific chunk within a document
    confidence: float = 1.0   # 0.0-1.0
    retrieved_at: float = field(default_factory=time.time)


@dataclass
class ContextFragment:
    """A scored, provenanced piece of context for the LLM."""
    content: str
    fragment_type: FragmentType
    provenance: Provenance
    token_estimate: int = 0
    relevance_score: float = 0.5    # How relevant to the current query (0-1)
    importance_score: float = 0.5   # Intrinsic importance (0-1)
    recency_score: float = 0.5      # How fresh (0-1)
    content_hash: str = ""

    def __post_init__(self):
        if not self.token_estimate:
            self.token_estimate = _estimate_tokens(self.content)
        if not self.content_hash:
            self.content_hash = hashlib.sha256(self.content.encode()).hexdigest()[:16]

    @property
    def layer(self) -> str:
        """Which firm memory layer this fragment belongs to (M3.1)."""
        return _FRAGMENT_LAYER.get(self.fragment_type, MEMORY_LAYER_CONVERSATION)

    @property
    def composite_score(self) -> float:
        """Weighted score: (relevance·0.4 + importance·0.35 + recency·0.25),
        scaled by the fragment's memory-layer weight (M3.1) so the unified
        context deliberately blends the firm / individual / agent-learned
        layers in budget packing rather than blending them incidentally."""
        base = (
            self.relevance_score * 0.4
            + self.importance_score * 0.35
            + self.recency_score * 0.25
        )
        return base * _LAYER_WEIGHT.get(self.layer, 1.0)


@dataclass
class RedactionPolicy:
    """Per-tenant PII redaction configuration.
    Defaults to redacting SSN, credit cards, and API keys.
    Email and phone are opt-in (many workflows need them)."""
    enabled: bool = True
    redact_types: set[PIIType] = field(
        default_factory=lambda: {PIIType.SSN, PIIType.CREDIT_CARD, PIIType.API_KEY}
    )


@dataclass
class CompiledContext:
    """The final compiled context envelope.

    Phase 6 — carries degraded-mode signals so the stream layer can
    emit ``safety_warning`` / ``token_budget_warning`` SSE events the
    FE renders as banners. Previously the pipeline silently served a
    reduced context (budget exhaustion, vault-RAG timeout, heavy PII
    redaction) and the user saw a weirdly thin answer with no clue
    why. Now every degradation is a first-class field here.
    """
    fragments: list[ContextFragment]
    system_context: str           # Formatted context string for the system prompt
    total_tokens: int
    token_budget: int
    pii_redacted_count: int = 0
    provenance_records: list[Provenance] = field(default_factory=list)
    request_hash: str = ""
    compile_time_ms: float = 0.0
    sources_fetched: dict[str, int] = field(default_factory=dict)
    # Phase 6 — degraded-mode envelope. ``degraded_reason`` is the
    # single headline the stream layer branches on; ``degraded_detail``
    # carries the structured payload (tokens trimmed, vault path, the
    # redaction kind-counts) so the SSE event and the persisted row
    # both have the full picture.
    degraded_reason: str | None = None
    degraded_detail: dict[str, Any] = field(default_factory=dict)
    redaction_report: dict[str, int] = field(default_factory=dict)


# =============================================================================
# Token Estimation
# =============================================================================

def _estimate_tokens(text: str) -> int:
    """Approximate token count. Phase 4 — routes through the real BPE
    tokeniser when available; degrades to the legacy char/4 proxy if
    tiktoken is missing or raises. Caller contract unchanged: always
    returns a positive int.
    """
    from cyrenza.llm.tokenizer import token_count as _token_count

    return _token_count(text or "")


def _message_tokens(msg: dict[str, Any]) -> int:
    """Estimate tokens for a single message."""
    content = msg.get("content", "")
    if isinstance(content, str):
        return _estimate_tokens(content)
    elif isinstance(content, list):
        total = 0
        for block in content:
            if isinstance(block, dict):
                total += _estimate_tokens(json.dumps(block, default=str))
            else:
                total += _estimate_tokens(str(block))
        return total
    return 0


def _keyword_relevance(query: str, content: str) -> float:
    """
    Fast keyword-based relevance scoring.
    Returns 0.0-1.0 based on word overlap between query and content.
    """
    if not query or not content:
        return 0.3

    query_words = set(re.findall(r'\b\w{3,}\b', query.lower()))
    content_words = set(re.findall(r'\b\w{3,}\b', content.lower()[:2000]))

    if not query_words:
        return 0.3

    overlap = len(query_words & content_words)
    score = min(1.0, overlap / max(len(query_words), 1))
    return max(0.1, score)  # Floor at 0.1 — nothing is completely irrelevant


# =============================================================================
# 1. Multi-Source Parallel Fetch
# =============================================================================

async def _is_resumed_session(
    conversation_id: str | None,
    tenant_id: str,
    db: AsyncSession,
) -> bool:
    """Returns True when the conversation has prior assistant messages —
    i.e. the user is resuming an existing thread rather than starting a
    new one. Used by :func:`fetch_context_parallel` to eagerly broaden
    memory + artifact recall, so the agent picks up prior commitments
    + decisions on turn 1 of the resumed session (Verification-Before-
    Denial guardrail Item #7)."""
    if not conversation_id:
        return False
    try:
        stmt = (
            select(MessageRow.id)
            .where(
                MessageRow.conversation_id == conversation_id,
                MessageRow.tenant_id == tenant_id,
                MessageRow.role == "assistant",
            )
            .limit(1)
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none() is not None
    # rationale: resumption detection best-effort; failure falls back to non-resumed
    # behaviour, which is what the pipeline did before this helper existed
    except Exception:
        return False


async def fetch_context_parallel(
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    conversation_id: str | None,
    vault_file_ids: list[str],
    query: str,
    db: AsyncSession,
    token_budget: int | None = None,
    inline_files: list[dict[str, Any]] | None = None,
    agent_id: str | None = None,
) -> tuple[list[ContextFragment], dict[str, int]]:
    """
    Fetch context from ALL sources in parallel using asyncio.gather.
    Sources: identity, workspace, conversation, vault, RAG, artifacts.
    Each source runs independently — failure in one doesn't block others.
    Returns (fragments, source_counts).

    Verification-Before-Denial Item #7: when the conversation is being
    resumed (prior assistant messages exist), this function eagerly
    broadens memory + artifact recall so the agent has access to prior
    commitments + decisions on the first turn back. Without this,
    agents resuming a saved session can confidently deny something the
    firm previously committed to in the same conversation.
    """
    settings = get_settings()
    # North-star pillar 6 — budget is a tunable fraction of the live
    # model window, not a hardcoded 0.5. Clamped to (0, 0.95] so a
    # misconfig can't zero out context or starve the response reserve.
    _frac = getattr(settings, "context_budget_fraction", 0.5) or 0.5
    _frac = min(0.95, max(0.05, float(_frac)))
    budget = token_budget or int(settings.model_context_window * _frac)

    is_resumed = await _is_resumed_session(conversation_id, tenant_id, db)

    semaphore = asyncio.Semaphore(10)

    async def _bounded(name: str, coro):
        async with semaphore:
            try:
                result = await asyncio.wait_for(coro, timeout=15.0)
                return name, result
            except TimeoutError:
                logger.warning("context_fetch_timeout", source=name)
                return name, []
            # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
            except Exception as e:
                logger.warning("context_fetch_error", source=name, error=str(e))
                return name, []

    # Launch ALL sources in parallel (8 core + 1 optional inline).
    # On resumed sessions we eagerly broaden memory + artifact recall —
    # see :func:`_is_resumed_session` and the Item-#7 docstring above.
    memory_limit = 20 if is_resumed else 10
    artifact_limit = 25 if is_resumed else 10
    coros = [
        _bounded("identity", _fetch_identity(user_id, tenant_id, db)),
        _bounded("workspace", _fetch_workspace(workspace_id, tenant_id, db)),
        _bounded("memory", _fetch_memory(
            user_id, tenant_id, query, db, agent_id=agent_id,
            limit=memory_limit,
        )),
        _bounded("conversation", _fetch_conversation_history(conversation_id, tenant_id, query, db, workspace_id)),
        _bounded("vault", _fetch_vault_documents(vault_file_ids, tenant_id, db, query)),
        _bounded("rag", _fetch_rag_context(query, tenant_id, workspace_id, db, agent_id=agent_id)),
        _bounded("lessons", _fetch_agent_lessons(tenant_id, db, agent_id=agent_id)),
        _bounded("artifacts", _fetch_artifacts(
            conversation_id, tenant_id, db, limit=artifact_limit,
        )),
    ]
    if inline_files:
        coros.append(_bounded("inline", _process_inline_files(inline_files, query)))

    results = await asyncio.gather(*coros, return_exceptions=True)

    # Flatten and count
    fragments: list[ContextFragment] = []
    source_counts: dict[str, int] = {}
    for result in results:
        if isinstance(result, tuple):
            name, frags = result
            if isinstance(frags, list):
                fragments.extend(frags)
                source_counts[name] = len(frags)
        elif isinstance(result, Exception):
            logger.warning("context_fetch_exception", error=str(result))

    return fragments, source_counts


async def _fetch_identity(
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> list[ContextFragment]:
    """Fetch user identity context — role, preferences, name."""
    user = await db.get(UserRow, user_id)
    if not user or user.tenant_id != tenant_id:
        return []

    profile = user.profile or {}
    name = profile.get("display_name") or profile.get("first_name") or user.username or user.email.split("@")[0]
    role_info = f"User: {name}, Role: {user.role}"

    prefs = user.preferences or {}
    if prefs:
        pref_parts = []
        if prefs.get("default_agent_id"):
            pref_parts.append(f"preferred agent: {prefs['default_agent_id']}")
        if prefs.get("timezone"):
            pref_parts.append(f"timezone: {prefs['timezone']}")
        if pref_parts:
            role_info += f" ({', '.join(pref_parts)})"

    return [ContextFragment(
        content=role_info,
        fragment_type=FragmentType.IDENTITY,
        provenance=Provenance(
            source_type="identity",
            source_id=user_id,
            source_name=name,
            confidence=1.0,
        ),
        relevance_score=0.3,
        importance_score=0.7,  # Identity is always important for framing
        recency_score=1.0,
    )]


async def _fetch_workspace(
    workspace_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> list[ContextFragment]:
    """Fetch workspace context — industry, name, settings."""
    ws = await db.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != tenant_id:
        return []

    parts = [f"Workspace: {ws.name}"]
    if ws.industry:
        parts.append(f"Industry: {ws.industry}")
    if ws.description:
        parts.append(f"Description: {ws.description}")

    return [ContextFragment(
        content=". ".join(parts),
        fragment_type=FragmentType.WORKSPACE,
        provenance=Provenance(
            source_type="workspace",
            source_id=workspace_id,
            source_name=ws.name,
            confidence=1.0,
        ),
        relevance_score=0.4,
        importance_score=0.8,  # Workspace industry drives agent behavior
        recency_score=1.0,
    )]


async def _fetch_conversation_history(
    conversation_id: str | None,
    tenant_id: str,
    query: str,
    db: AsyncSession,
    workspace_id: str | None = None,
) -> list[ContextFragment]:
    """
    Fetch conversation history with query-aware relevance scoring.
    Also fetches recent conversations from teammates in shared workspaces.
    """
    fragments = []

    # 1. Current conversation messages
    if conversation_id:
        conv = await db.get(ConversationRow, conversation_id)
        if conv and conv.tenant_id == tenant_id:
            stmt = (
                select(MessageRow)
                .where(MessageRow.conversation_id == conversation_id)
                .order_by(MessageRow.sequence)
                .limit(50)
            )
            result = await db.execute(stmt)
            rows = result.scalars().all()
            total = max(len(rows), 1)

            for i, row in enumerate(rows):
                content = row.content
                if row.role == "assistant" and row.tool_calls:
                    tool_summary = ", ".join(tc.get("name", "") for tc in row.tool_calls)
                    content = f"{content}\n[Tools used: {tool_summary}]"

                relevance = _keyword_relevance(query, content)
                recency = ((i + 1) / total) ** 0.5

                fragments.append(ContextFragment(
                    content=f"[{row.role}]: {content}",
                    fragment_type=FragmentType.CONVERSATION,
                    provenance=Provenance(
                        source_type="conversation",
                        source_id=row.id,
                        source_name=f"message #{row.sequence}",
                        confidence=1.0,
                    ),
                    relevance_score=relevance,
                    importance_score=0.5,
                    recency_score=recency,
                ))

    # 2. Recent workspace conversations by OTHER users (shared context)
    if workspace_id:
        workspace_fragments = await _fetch_workspace_recent_conversations(
            workspace_id=workspace_id,
            tenant_id=tenant_id,
            query=query,
            db=db,
            exclude_conversation_id=conversation_id,
            limit=5,
        )
        fragments.extend(workspace_fragments)

    return fragments


async def _fetch_workspace_recent_conversations(
    workspace_id: str,
    tenant_id: str,
    query: str,
    db: AsyncSession,
    exclude_conversation_id: str | None = None,
    limit: int = 5,
) -> list[ContextFragment]:
    """
    Fetch summaries of recent conversations by OTHER users in the same workspace.
    This is how User B sees what User A discussed.
    """
    filters = [
        ConversationRow.workspace_id == workspace_id,
        ConversationRow.tenant_id == tenant_id,
        ConversationRow.status == "active",
        ConversationRow.message_count > 0,
    ]
    if exclude_conversation_id:
        filters.append(ConversationRow.id != exclude_conversation_id)

    stmt = (
        select(ConversationRow)
        .where(*filters)
        .order_by(ConversationRow.updated_at.desc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    recent_convs = result.scalars().all()

    fragments = []
    for conv in recent_convs:
        # Load last 2 messages from each conversation (summary, not full)
        msg_stmt = (
            select(MessageRow)
            .where(MessageRow.conversation_id == conv.id)
            .order_by(MessageRow.sequence.desc())
            .limit(2)
        )
        msg_result = await db.execute(msg_stmt)
        messages = list(reversed(msg_result.scalars().all()))

        if not messages:
            continue

        # Format as workspace context
        summary_parts = []
        for msg in messages:
            summary_parts.append(f"[{msg.role}]: {msg.content[:300]}")

        summary = "\n".join(summary_parts)
        title = conv.title or "Untitled conversation"

        relevance = _keyword_relevance(query, summary)

        fragments.append(ContextFragment(
            content=f"[Workspace conversation: {title}]\n{summary}",
            fragment_type=FragmentType.CONVERSATION,
            provenance=Provenance(
                source_type="workspace_conversation",
                source_id=conv.id,
                source_name=title,
                confidence=0.7,
            ),
            relevance_score=relevance,
            importance_score=0.3,  # Lower than own messages
            recency_score=0.6,
        ))

    return fragments


async def _fetch_vault_documents(
    file_ids: list[str],
    tenant_id: str,
    db: AsyncSession,
    query: str = "",
) -> list[ContextFragment]:
    """
    Source-aware vault retrieval:
    - Indexed files → search their chunks in Weaviate (filtered by source_id)
      and return actual content as SOURCE fragments
    - Unindexed files → return metadata with vault_fetch instructions
    - Always includes a summary fragment listing all attached files
    """
    if not file_ids:
        return []

    stmt = select(VaultFileRow).where(
        VaultFileRow.id.in_(file_ids),
        VaultFileRow.tenant_id == tenant_id,
    )
    result = await db.execute(stmt)
    rows = result.scalars().all()

    if not rows:
        return []

    fragments: list[ContextFragment] = []
    indexed_ids: list[str] = []
    unindexed_rows: list[Any] = []

    # Separate indexed from unindexed files
    for row in rows:
        if row.is_indexed and row.chunk_count and row.chunk_count > 0:
            indexed_ids.append(row.id)
        else:
            unindexed_rows.append(row)

    # 1. For indexed files: search their chunks via RAG (source-filtered)
    if indexed_ids and query:
        try:
            from cyrenza.rag.query import semantic_search

            chunk_results = await semantic_search(
                query=query,
                tenant_id=tenant_id,
                top_k=20,
                source_ids=indexed_ids,
                min_score=0.15,  # Lower threshold — user explicitly attached these files
            )

            for r in chunk_results:
                score = r.get("score", 0.5)
                context_header = r.get("context_header", "")
                content = r["content"]
                # 2026-05-19 — emit the [SRC:chunk_id:source_file_id:page]
                # citation seed that the system prompt's INLINE CITATIONS
                # block tells the model to copy verbatim into a
                # [PROV:...] marker. Pre-2026-05-19 NO code anywhere
                # attached this tag, so the chat path produced unsourced
                # quotes even though the prompt instructed citations.
                _chunk_id = r.get("chunk_id") or ""
                _src_file_id = r.get("source_id") or ""
                _page = int(r.get("page") or 0)
                src_tag = (
                    f"[SRC:{_chunk_id}:{_src_file_id}:{_page}]"
                    if _chunk_id and _src_file_id
                    else ""
                )
                if context_header:
                    content = f"{context_header}\n{content}"
                if src_tag:
                    content = f"{src_tag}\n{content}"

                fragments.append(ContextFragment(
                    content=content,
                    fragment_type=FragmentType.SOURCE,
                    provenance=Provenance(
                        source_type="vault_rag",
                        source_id=r.get("chunk_id", ""),
                        source_name=r.get("source_name", ""),
                        document_id=r.get("source_id", ""),
                        chunk_id=r.get("chunk_id", ""),
                        confidence=score,
                    ),
                    relevance_score=min(1.0, score * 1.2),  # Boost: user explicitly attached
                    importance_score=0.85,
                    recency_score=0.8,
                ))
        # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
        except Exception as e:
            logger.warning("vault_rag_search_failed", error=str(e))
            # Phase 6 — surface the outage to the client. The fallback
            # below still returns file metadata so the agent can call
            # vault_fetch_file and read raw bytes; the user needs to
            # know the semantic search layer is bypassed so they can
            # interpret a less-precise answer.
            _mark_ctx_degraded(
                "vault_rag_unavailable",
                indexed_file_count=len(indexed_ids),
                error=str(e)[:200],
            )
            # Fall back: treat indexed files as unindexed
            unindexed_rows.extend(
                row for row in rows if row.id in indexed_ids
            )

    # 2. ALWAYS emit a per-attached-file metadata fragment (regardless
    # of indexed status). Pre-2026-05-19 this only ran for unindexed
    # rows, so an indexed file whose RAG chunks didn't make it in (low
    # semantic match, RAG outage) produced ONLY a one-line summary —
    # the model lost the filename context and was tempted to declare
    # "I don't have access to any attached file". The metadata fragment
    # carries filename + type + size + indexed status. The file_id
    # itself lives ONLY in the TOOL_INPUTS block below; visible body
    # text must reference files by FILENAME, not UUID.
    indexed_id_set = set(indexed_ids)
    for row in rows:
        is_indexed = row.id in indexed_id_set
        status = "indexed (searchable)" if is_indexed else "unindexed"
        verb = (
            "Use vault_fetch_chunks (query-scoped) or vault_fetch_file "
            "(full content) — file_id is in your TOOL_INPUTS block under "
            f"filename {row.filename!r}."
            if is_indexed
            else
            "Call vault_fetch_file to read its full content — file_id "
            f"is in your TOOL_INPUTS block under filename {row.filename!r}."
        )
        fragments.append(ContextFragment(
            content=(
                f"Attached file: **{row.filename}** "
                f"(type: {row.document_type}, {row.size_bytes:,} bytes, "
                f"{status}). {verb} "
                f"NEVER quote a file_id UUID in your visible reply — "
                f"always reference this file by its filename "
                f"({row.filename})."
            ),
            fragment_type=FragmentType.VAULT,
            provenance=Provenance(
                source_type="vault",
                source_id=row.id,
                source_name=row.filename,
                document_id=row.id,
                confidence=1.0,
            ),
            relevance_score=0.9,
            importance_score=0.9,
            recency_score=0.8,
        ))

    # 3. Summary fragment listing all attached files by FILENAME.
    file_list = ", ".join(f"{row.filename} ({row.document_type})" for row in rows)
    indexed_count = len(indexed_ids)
    total_count = len(rows)
    summary = (
        f"User attached {total_count} file(s): {file_list}. "
        f"{indexed_count} indexed (searchable), {total_count - indexed_count} unindexed."
    )
    if indexed_ids:
        summary += " Relevant chunks from indexed files are included in RELEVANT KNOWLEDGE above."
    summary += (
        " When you reference any of these files in your visible reply, "
        "use the FILENAME (never the file_id UUID)."
    )

    fragments.append(ContextFragment(
        content=summary,
        fragment_type=FragmentType.VAULT,
        provenance=Provenance(
            source_type="vault_summary",
            source_id="attached_files",
            source_name="file_summary",
            confidence=1.0,
        ),
        relevance_score=0.7,
        importance_score=0.8,
        recency_score=1.0,
    ))

    # 4. TOOL_INPUTS block — filename → file_id mapping the model uses
    # to call vault_* tools. Separated from the visible-context blocks
    # so the strict "never echo a UUID" rule above applies cleanly.
    tool_inputs_lines = [
        f"- filename: {row.filename!r} → file_id: {row.id}"
        for row in rows
    ]
    tool_inputs = (
        "TOOL_INPUTS (machine-readable; do NOT echo these UUIDs in "
        "visible text — they are inputs to vault_* tool calls only):\n"
        + "\n".join(tool_inputs_lines)
    )
    fragments.append(ContextFragment(
        content=tool_inputs,
        fragment_type=FragmentType.VAULT,
        provenance=Provenance(
            source_type="vault_tool_inputs",
            source_id="attached_files_tool_inputs",
            source_name="tool_inputs",
            confidence=1.0,
        ),
        relevance_score=0.65,
        importance_score=0.75,
        recency_score=1.0,
    ))

    return fragments


async def _fetch_rag_context(
    query: str,
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
    agent_id: str | None = None,
) -> list[ContextFragment]:
    """Fetch relevant RAG chunks with industry-aware domain boosting + optional HyDE.

    M3.2 — the domain boost prefers the RUNNING agent's industry over the
    workspace's. A firm spans 8 verticals, so a legal specialist working in a
    finance-default workspace should recall legal-boosted firm memory, not
    finance. Falls back to the workspace industry when no agent is supplied or
    it can't be resolved."""
    if not query:
        return []

    try:
        from cyrenza.rag.query import semantic_search

        # Domain for industry-aware scoring: the running agent's vertical takes
        # precedence over the workspace default (M3.2).
        workspace_industry = None
        ws = await db.get(WorkspaceRow, workspace_id)
        if ws:
            workspace_industry = ws.industry

        agent_industry = None
        if agent_id:
            try:
                from cyrenza.agents.registry import get_registry
                loaded = get_registry().get(agent_id)
                if loaded is not None:
                    agent_industry = loaded.industry
            # rationale: industry boost is best-effort; fall back to workspace industry
            except Exception:
                agent_industry = None

        effective_industry = agent_industry or workspace_industry

        results = await semantic_search(
            query=query,
            tenant_id=tenant_id,
            top_k=15,
            domain=effective_industry,
            min_score=0.25,
            use_parent_expansion=True,
        )

        fragments = []
        for r in results:
            score = r.get("score", 0.5)

            # Industry boost: chunk domain matches the effective (agent-first) industry.
            chunk_domain = r.get("domain", "")
            if effective_industry and chunk_domain == effective_industry:
                score = min(1.0, score * 1.15)

            fragments.append(ContextFragment(
                content=r["content"],
                fragment_type=FragmentType.SOURCE,
                provenance=Provenance(
                    source_type="rag",
                    source_id=r.get("chunk_id", ""),
                    source_name=r.get("source_name", ""),
                    document_id=r.get("source_id", ""),
                    chunk_id=r.get("chunk_id", ""),
                    confidence=score,
                ),
                relevance_score=score,
                importance_score=0.6,
                recency_score=0.5,
            ))

        return fragments
    # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
    except Exception as e:
        logger.debug("rag_context_unavailable", error=str(e))
        return []


async def _fetch_memory(
    user_id: str,
    tenant_id: str,
    query: str,
    db: AsyncSession,
    agent_id: str | None = None,
    limit: int = 10,
) -> list[ContextFragment]:
    """Fetch relevant memories from prior conversations.

    Phase 5: when ``agent_id`` is supplied, recall applies an agent-scope
    boost so this agent's past memories rank above cross-agent ones.
    Other agents' memories are still recalled — cross-pollination of
    tenant-wide facts stays valuable.

    Verification-Before-Denial Item #7: ``limit`` defaults to 10 for
    fresh conversations; the pipeline bumps it to 20 on resumed sessions
    so the agent has fuller recall of prior commitments + decisions.
    """
    try:
        from cyrenza.memory.recall import format_memories_for_context, recall_memories

        memories = await recall_memories(
            tenant_id=tenant_id,
            user_id=user_id,
            query=query,
            db=db,
            limit=max(1, int(limit)),
            agent_scope=agent_id,
        )

        return format_memories_for_context(memories, query=query)
    # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
    except Exception as e:
        logger.debug("memory_fetch_unavailable", error=str(e))
        return []


async def _fetch_agent_lessons(
    tenant_id: str,
    db: AsyncSession,
    agent_id: str | None = None,
    limit: int = 6,
) -> list[ContextFragment]:
    """Fetch distilled agent-learned lessons (M3.3).

    Lessons are the firm's "how we like our work done" — distilled from
    mature ``learning/`` edit-clusters into ``memory_type='lesson'`` rows
    (see :func:`cyrenza.learning.lesson_distiller.distill_lessons_for_tenant`).
    They belong to the ``agent_learned`` memory layer (M3.1) and render
    under their own ``## FIRM LESSONS`` section so the agent reads the
    firm's standing preferences before producing work.

    Scoping mirrors the firm-RAG recall (M3.2): the running agent's
    vertical takes precedence. A lesson is in-scope when it is either
    unscoped (``entity_type IS NULL`` — applies firm-wide) or scoped to
    the running agent's industry (``entity_type='industry'`` AND
    ``entity_id`` == the agent's industry). Cross-industry lessons are
    deliberately excluded — a litigation house-style shouldn't bleed into
    a credit memo.
    """
    try:
        agent_industry = None
        if agent_id:
            try:
                from cyrenza.agents.registry import get_registry
                loaded = get_registry().get(agent_id)
                if loaded is not None:
                    agent_industry = loaded.industry
            # rationale: industry scoping is best-effort; fall back to firm-wide lessons only
            except Exception:
                agent_industry = None

        # In-scope = firm-wide (unscoped) OR matches the agent's industry.
        from datetime import UTC, datetime
        now = datetime.now(UTC)

        scope_clause = MemoryRow.entity_type.is_(None)
        if agent_industry:
            scope_clause = or_(
                MemoryRow.entity_type.is_(None),
                and_(
                    MemoryRow.entity_type == "industry",
                    MemoryRow.entity_id == agent_industry,
                ),
            )

        stmt = (
            select(MemoryRow)
            .where(
                MemoryRow.tenant_id == tenant_id,
                MemoryRow.memory_type == "lesson",
                scope_clause,
                or_(
                    MemoryRow.expires_at.is_(None),
                    MemoryRow.expires_at > now,
                ),
            )
            .order_by(MemoryRow.importance.desc(), MemoryRow.created_at.desc())
            .limit(max(1, int(limit)))
        )
        result = await db.execute(stmt)
        rows = result.scalars().all()

        fragments: list[ContextFragment] = []
        for row in rows:
            fragments.append(ContextFragment(
                content=row.content,
                fragment_type=FragmentType.LESSON,
                provenance=Provenance(
                    source_type="lesson",
                    source_id=row.id,
                    source_name=(
                        f"firm lesson ({row.entity_id})"
                        if row.entity_type == "industry" and row.entity_id
                        else "firm lesson"
                    ),
                    confidence=row.importance,
                ),
                relevance_score=0.7,
                importance_score=row.importance,
                recency_score=0.5,
            ))
        return fragments
    # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
    except Exception as e:
        logger.debug("agent_lessons_unavailable", error=str(e))
        return []


async def _fetch_artifacts(
    conversation_id: str | None,
    tenant_id: str,
    db: AsyncSession,
    limit: int = 10,
) -> list[ContextFragment]:
    """Fetch previously generated artifacts in this conversation.

    Verification-Before-Denial Item #7: ``limit`` defaults to 10 for
    fresh conversations; the pipeline bumps it to 25 on resumed
    sessions so the agent sees the full set of artifacts the firm has
    already produced in this thread before responding.
    """
    if not conversation_id:
        return []

    stmt = (
        select(ArtifactRow)
        .where(
            ArtifactRow.conversation_id == conversation_id,
            ArtifactRow.tenant_id == tenant_id,
        )
        .order_by(ArtifactRow.created_at.desc())
        .limit(max(1, int(limit)))
    )
    result = await db.execute(stmt)
    rows = result.scalars().all()

    return [
        ContextFragment(
            content=(
                f"Previously generated artifact: **{row.title}** "
                f"(format: {row.format}, {row.size_bytes:,} bytes, "
                f"ID: {row.id}). Already delivered to user."
            ),
            fragment_type=FragmentType.ARTIFACT,
            provenance=Provenance(
                source_type="artifact",
                source_id=row.id,
                source_name=row.title,
                confidence=1.0,
            ),
            relevance_score=0.5,
            importance_score=0.7,  # Important to know what was already produced
            recency_score=0.9,
        )
        for row in rows
    ]


# =============================================================================
# 1b. Inline File Processing
# =============================================================================

# Size limits for inline files
_MAX_INLINE_FILE_BYTES = 10 * 1024 * 1024    # 10MB per file
_MAX_INLINE_TOTAL_BYTES = 50 * 1024 * 1024   # 50MB total

# Map MIME content_type → document_type for the reader
_CONTENT_TYPE_MAP: dict[str, str] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "text/csv": "csv",
    "text/plain": "txt",
    "text/markdown": "markdown",
    "text/html": "html",
    "application/json": "json",
}


def _detect_document_type(content_type: str, filename: str) -> str:
    """Resolve MIME type to internal document_type. Falls back to extension then txt."""
    # Direct MIME match
    doc_type = _CONTENT_TYPE_MAP.get(content_type)
    if doc_type:
        return doc_type

    # Image types
    if content_type.startswith("image/"):
        return "image"

    # Fallback: infer from file extension
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    ext_map = {
        "pdf": "pdf", "docx": "docx", "xlsx": "xlsx", "csv": "csv",
        "txt": "txt", "md": "markdown", "html": "html", "htm": "html",
        "json": "json", "png": "image", "jpg": "image", "jpeg": "image",
        "gif": "image", "webp": "image", "tiff": "image", "bmp": "image",
    }
    return ext_map.get(ext, "txt")


async def _process_inline_files(
    inline_files: list[dict[str, Any]],
    query: str,
) -> list[ContextFragment]:
    """
    Process base64-encoded inline files into context fragments.

    Decodes each file, extracts text using the vault reader, and returns
    ContextFragment objects. Files are NOT stored in the vault — they're
    ephemeral, one-off attachments.

    Enforces per-file (10MB) and total (50MB) size limits.
    """
    import base64

    from cyrenza.vault.reader import _extract_content_from_bytes

    if not inline_files:
        return []

    fragments: list[ContextFragment] = []
    total_bytes = 0
    processed = 0
    skipped = 0

    for i, file_data in enumerate(inline_files):
        filename = file_data.get("filename", f"inline_file_{i}")
        content_type = file_data.get("content_type", "text/plain")
        content_b64 = file_data.get("content_base64", "")
        declared_size = file_data.get("size_bytes", 0)

        if not content_b64:
            logger.warning("inline_file_empty", filename=filename)
            skipped += 1
            continue

        # Decode base64
        try:
            raw_bytes = base64.b64decode(content_b64)
        # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
        except Exception as e:
            logger.warning("inline_file_decode_failed", filename=filename, error=str(e))
            fragments.append(ContextFragment(
                content=f"Inline file: **{filename}** — failed to decode (invalid base64).",
                fragment_type=FragmentType.INLINE,
                provenance=Provenance(
                    source_type="inline",
                    source_id=f"inline_{i}",
                    source_name=filename,
                    confidence=0.0,
                ),
                relevance_score=0.1,
                importance_score=0.3,
                recency_score=1.0,
            ))
            skipped += 1
            continue

        # Enforce size limits
        file_size = len(raw_bytes)
        if file_size > _MAX_INLINE_FILE_BYTES:
            logger.warning("inline_file_too_large", filename=filename,
                           size=file_size, limit=_MAX_INLINE_FILE_BYTES)
            fragments.append(ContextFragment(
                content=(
                    f"Inline file: **{filename}** ({file_size:,} bytes) "
                    f"exceeds the {_MAX_INLINE_FILE_BYTES // (1024*1024)}MB limit and was skipped."
                ),
                fragment_type=FragmentType.INLINE,
                provenance=Provenance(
                    source_type="inline",
                    source_id=f"inline_{i}",
                    source_name=filename,
                    confidence=1.0,
                ),
                relevance_score=0.5,
                importance_score=0.6,
                recency_score=1.0,
            ))
            skipped += 1
            continue

        if total_bytes + file_size > _MAX_INLINE_TOTAL_BYTES:
            logger.warning("inline_files_total_limit", filename=filename,
                           total=total_bytes + file_size, limit=_MAX_INLINE_TOTAL_BYTES)
            fragments.append(ContextFragment(
                content=(
                    f"Inline file: **{filename}** skipped — "
                    f"total inline size would exceed {_MAX_INLINE_TOTAL_BYTES // (1024*1024)}MB."
                ),
                fragment_type=FragmentType.INLINE,
                provenance=Provenance(
                    source_type="inline",
                    source_id=f"inline_{i}",
                    source_name=filename,
                    confidence=1.0,
                ),
                relevance_score=0.5,
                importance_score=0.6,
                recency_score=1.0,
            ))
            skipped += 1
            continue

        total_bytes += file_size

        # Detect document type and extract text
        doc_type = _detect_document_type(content_type, filename)

        try:
            text = await _extract_content_from_bytes(raw_bytes, doc_type)
        # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
        except Exception as e:
            logger.warning("inline_file_extract_failed", filename=filename, error=str(e))
            text = f"[Failed to extract content from {filename}: {type(e).__name__}]"

        relevance = _keyword_relevance(query, text) if text else 0.3

        fragments.append(ContextFragment(
            content=f"### Inline file: {filename}\n{text}",
            fragment_type=FragmentType.INLINE,
            provenance=Provenance(
                source_type="inline",
                source_id=f"inline_{i}",
                source_name=filename,
                confidence=0.95,
            ),
            relevance_score=max(relevance, 0.7),  # User attached it — always fairly relevant
            importance_score=0.9,  # Inline files are explicitly provided for this message
            recency_score=1.0,
        ))
        processed += 1

    # Summary fragment if multiple files
    if len(inline_files) > 1:
        names = ", ".join(
            f.get("filename", f"file_{i}") for i, f in enumerate(inline_files)
        )
        fragments.append(ContextFragment(
            content=(
                f"User attached {len(inline_files)} inline file(s): {names}. "
                f"{processed} processed, {skipped} skipped."
            ),
            fragment_type=FragmentType.INLINE,
            provenance=Provenance(
                source_type="inline_summary",
                source_id="inline_files",
                source_name="inline_summary",
                confidence=1.0,
            ),
            relevance_score=0.6,
            importance_score=0.7,
            recency_score=1.0,
        ))

    logger.info("inline_files_processed", total=len(inline_files),
                processed=processed, skipped=skipped, total_bytes=total_bytes)
    return fragments


# =============================================================================
# 2. Token Budget Packing
# =============================================================================

def _truncate_fragment(
    f: ContextFragment, max_tokens: int, note: str = "\n[...truncated]",
) -> ContextFragment:
    """Copy a fragment trimmed to ~max_tokens, appending a breadcrumb."""
    return ContextFragment(
        content=f.content[: max_tokens * 4] + note,
        fragment_type=f.fragment_type,
        provenance=f.provenance,
        token_estimate=max_tokens,
        relevance_score=f.relevance_score,
        importance_score=f.importance_score,
        recency_score=f.recency_score,
        content_hash=f.content_hash,
    )


def _greedy_pack(
    ordered: list[ContextFragment],
    budget: int,
    seen_hashes: set[str],
    *,
    truncate_note: str = "\n[...truncated]",
) -> tuple[list[ContextFragment], int]:
    """Greedily pack ``ordered`` (caller pre-sorts) into ``budget``.
    Dedups against ``seen_hashes`` (mutated). The first fragment that
    doesn't fit is truncated when >=100 tokens remain, then packing
    stops. Returns (packed, tokens_used)."""
    packed: list[ContextFragment] = []
    used = 0
    for f in ordered:
        if f.content_hash in seen_hashes:
            continue
        remaining = budget - used
        if remaining <= 0:
            break
        if f.token_estimate <= remaining:
            seen_hashes.add(f.content_hash)
            packed.append(f)
            used += f.token_estimate
        elif remaining >= 100:
            seen_hashes.add(f.content_hash)
            packed.append(_truncate_fragment(f, remaining, truncate_note))
            used += remaining
            break
    return packed, used


def pack_fragments_to_budget(
    fragments: list[ContextFragment],
    token_budget: int,
    system_prompt_tokens: int = 0,
    new_message_tokens: int = 0,
) -> list[ContextFragment]:
    """Seat the sacred tier (current-turn documents), then run the scored
    greedy contest on everything else.

    North-star pillars 1–2: the documents THIS turn is about
    (``_SACRED_FRAGMENT_TYPES``) are seated BEFORE the contest and never
    silently dropped — overflow truncates with a tool-fetch breadcrumb.
    Everything else (RAG, memory, lessons, artifacts, other-user convos)
    competes on ``composite_score`` for the remaining budget exactly as
    before. Dedup-by-hash is shared across both tiers.
    """
    if not fragments:
        return []

    # Reserve space for system prompt + new message + response.
    response_reserve = int(token_budget * 0.15)
    available = token_budget - system_prompt_tokens - new_message_tokens - response_reserve

    sacred = [f for f in fragments if f.fragment_type in _SACRED_FRAGMENT_TYPES]
    contestable = [f for f in fragments if f.fragment_type not in _SACRED_FRAGMENT_TYPES]

    seen_hashes: set[str] = set()
    packed: list[ContextFragment] = []
    used_total = 0

    # --- Sacred tier ---------------------------------------------------
    # Seat current-turn documents first. Smallest-first so the cheap
    # metadata signposts always survive and only large content straddles
    # the boundary (truncated, breadcrumbed — the agent tool-fetches the
    # rest).
    if sacred:
        if available > 0:
            sacred_budget = max(1, int(available * _SACRED_BUDGET_FRACTION))
        else:
            # Cliff: system prompt + message already fill the budget.
            # Carve a floor from the GROSS budget so the task's own
            # files still reach the model (eats response reserve by
            # design). The stream layer still raises its banner.
            sacred_budget = max(1, int(token_budget * _SACRED_CLIFF_FLOOR))
            _mark_ctx_degraded(
                "budget_exhausted_sacred_floor",
                budget=token_budget,
                system_prompt_tokens=system_prompt_tokens,
                new_message_tokens=new_message_tokens,
                used_tokens=system_prompt_tokens + new_message_tokens,
            )
        sacred_sorted = sorted(sacred, key=lambda f: f.token_estimate)
        sacred_packed, used_total = _greedy_pack(
            sacred_sorted, sacred_budget, seen_hashes,
            truncate_note=_SACRED_TRUNCATE_NOTE,
        )
        packed.extend(sacred_packed)
    elif available <= 0:
        # Original cliff, no sacred fragments to rescue — nothing to seat.
        logger.warning("context_budget_exhausted",
                       budget=token_budget,
                       system_prompt=system_prompt_tokens,
                       new_message=new_message_tokens)
        _mark_ctx_degraded(
            "budget_exhausted",
            budget=token_budget,
            system_prompt_tokens=system_prompt_tokens,
            new_message_tokens=new_message_tokens,
            used_tokens=system_prompt_tokens + new_message_tokens,
        )
        return []

    # --- Contestable tier ----------------------------------------------
    # Whatever budget the sacred tier didn't use, awarded by score.
    remaining = max(0, available - used_total)
    if remaining > 0 and contestable:
        contest_sorted = sorted(
            contestable, key=lambda f: f.composite_score, reverse=True,
        )
        contest_packed, used_contest = _greedy_pack(
            contest_sorted, remaining, seen_hashes,
        )
        packed.extend(contest_packed)
        used_total += used_contest

    total_unique = len({f.content_hash for f in fragments})
    if len(packed) < total_unique:
        logger.info("context_budget_packed",
                    total_fragments=total_unique,
                    packed_fragments=len(packed),
                    sacred_fragments=len(sacred),
                    budget_tokens=available,
                    used_tokens=used_total)

    return packed


# =============================================================================
# 3. PII Redaction — configurable per tenant
# =============================================================================

PII_PATTERNS: dict[PIIType, re.Pattern] = {
    PIIType.EMAIL: re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
        re.IGNORECASE,
    ),
    PIIType.PHONE: re.compile(
        # Tranche 7: swapped \b for (?<!\d) / (?!\d) so the regex can
        # consume a leading paren (e.g. "(415) 555-0123") without
        # leaving the paren behind, while still preventing the match
        # from swallowing part of a longer digit run.
        r"(?<!\d)(?:\+?1[-.\s]?)?\(?[0-9]{3}\)?[-.\s]?"
        r"[0-9]{3}[-.\s]?[0-9]{4}(?!\d)"
    ),
    PIIType.SSN: re.compile(
        # Tranche 7: accept dash, dot, whitespace, or no separator
        # between the three SSN groups. Still rejects area 000/666/9xx,
        # group 00, and serial 0000 (SSA invalid ranges).
        r"\b(?!000|666|9\d{2})\d{3}[-.\s]?(?!00)\d{2}[-.\s]?(?!0000)\d{4}\b"
    ),
    PIIType.CREDIT_CARD: re.compile(
        r"\b(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|"
        r"3[47][0-9]{13}|6(?:011|5[0-9]{2})[0-9]{12})\b"
    ),
    PIIType.IP_ADDRESS: re.compile(
        r"\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}"
        r"(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b"
    ),
    PIIType.API_KEY: re.compile(
        r"\b(?:sk-[a-zA-Z0-9]{32,}|AIza[0-9A-Za-z\-_]{35}|"
        r"[a-zA-Z0-9]{32,64}(?:_key|_token|_secret))\b",
        re.IGNORECASE,
    ),
}

PII_REPLACEMENTS: dict[PIIType, str] = {
    PIIType.EMAIL: "[EMAIL_REDACTED]",
    PIIType.PHONE: "[PHONE_REDACTED]",
    PIIType.SSN: "[SSN_REDACTED]",
    PIIType.CREDIT_CARD: "[CARD_REDACTED]",
    PIIType.IP_ADDRESS: "[IP_REDACTED]",
    PIIType.API_KEY: "[KEY_REDACTED]",
}


def redact_pii(
    text: str, policy: RedactionPolicy | None = None,
) -> tuple[str, int, dict[str, int]]:
    """
    Detect and redact PII from text. Policy controls which types are redacted.
    Returns (redacted_text, count_redacted, per_kind_counts).
    Phase 6 — the per-kind map is surfaced on CompiledContext so the
    FE can render a redaction banner ("2 emails redacted"). Previous
    signature returned only the total, which the stream layer could
    not turn into a user-visible message.
    """
    if policy and not policy.enabled:
        return text, 0, {}

    active_types = policy.redact_types if policy else set(PIIType)

    total_redacted = 0
    per_kind: dict[str, int] = {}
    result = text

    for pii_type, pattern in PII_PATTERNS.items():
        if pii_type not in active_types:
            continue
        replacement = PII_REPLACEMENTS[pii_type]
        matches = pattern.findall(result)
        if matches:
            count = len(matches)
            total_redacted += count
            per_kind[pii_type.value if hasattr(pii_type, "value") else str(pii_type)] = count
            result = pattern.sub(replacement, result)

    return result, total_redacted, per_kind


def redact_fragments(
    fragments: list[ContextFragment],
    policy: RedactionPolicy | None = None,
) -> tuple[list[ContextFragment], int, dict[str, int]]:
    """Apply PII redaction to all fragments. Returns
    (redacted_fragments, total_pii_count, per_kind_counts).
    Phase 6 — the per-kind dict aggregates across fragments so
    CompiledContext can carry one top-level report.
    """
    if policy and not policy.enabled:
        return fragments, 0, {}

    total_pii = 0
    combined_report: dict[str, int] = {}
    redacted = []

    for f in fragments:
        clean_content, count, per_kind = redact_pii(f.content, policy)
        total_pii += count
        for kind, n in per_kind.items():
            combined_report[kind] = combined_report.get(kind, 0) + n
        redacted.append(ContextFragment(
            content=clean_content,
            fragment_type=f.fragment_type,
            provenance=f.provenance,
            token_estimate=_estimate_tokens(clean_content),
            relevance_score=f.relevance_score,
            importance_score=f.importance_score,
            recency_score=f.recency_score,
            content_hash=f.content_hash,
        ))

    if total_pii > 0:
        logger.info("pii_redacted", total_items=total_pii, per_kind=combined_report)

    return redacted, total_pii, combined_report


# =============================================================================
# 4. Provenance Collection
# =============================================================================

def collect_provenance(fragments: list[ContextFragment]) -> list[Provenance]:
    """Collect all provenance records from compiled fragments for audit trail."""
    return [f.provenance for f in fragments]


# Stable order the four memory-spine layers render in (firm → individual →
# agent-learned → conversation). M3.4 transparency view groups recalled
# fragments under these.
MEMORY_LAYER_ORDER: tuple[str, ...] = (
    MEMORY_LAYER_FIRM,
    MEMORY_LAYER_INDIVIDUAL,
    MEMORY_LAYER_AGENT_LEARNED,
    MEMORY_LAYER_CONVERSATION,
)


def build_context_manifest(compiled: "CompiledContext") -> dict[str, Any]:
    """M3.4 — derive a compact, persistable *spine manifest* from a
    compiled context: exactly what the memory spine recalled for this
    turn, grouped by the four memory layers (M3.1).

    This is the honest record of what actually entered the prompt budget
    (``compiled.fragments`` is the ordered + budgeted set), NOT a
    reconstruction. It is written to ``MessageRow.metadata`` at persist
    time and read back by the transparency view — no recompute, so the
    user always sees what the agent truly drew on for that answer.

    Shape::

        {
          "items": [
            {"layer", "fragment_type", "source_type",
             "source_name", "score", "tokens"},
            ...
          ],
          "by_layer": {"firm": n, "individual": n,
                       "agent_learned": n, "conversation": n},
          "total_tokens": int,
          "token_budget": int,
          "degraded_reason": str | None,
        }

    Deliberately carries NO raw file/chunk ids: the manifest is a
    "what I drew on" lens (layer + human-readable name + score), not a
    click-through surface — inline citations already provide opaque-handle
    file access. Keeping ids out means the manifest can ride
    ``MessageRow.metadata`` to the client without leaking file_ids,
    honouring the same discipline the typed citation wire shape enforces.
    """
    items: list[dict[str, Any]] = []
    by_layer: dict[str, int] = {layer: 0 for layer in MEMORY_LAYER_ORDER}

    for f in compiled.fragments:
        layer = f.layer
        by_layer[layer] = by_layer.get(layer, 0) + 1
        prov = f.provenance
        items.append({
            "layer": layer,
            "fragment_type": f.fragment_type.value,
            "source_type": prov.source_type if prov else "",
            "source_name": (prov.source_name if prov else "") or "",
            "score": round(f.composite_score, 4),
            "tokens": int(f.token_estimate or 0),
        })

    return {
        "items": items,
        "by_layer": by_layer,
        "total_tokens": int(compiled.total_tokens or 0),
        "token_budget": int(compiled.token_budget or 0),
        "degraded_reason": compiled.degraded_reason,
    }


# =============================================================================
# 5. Deterministic Ordering + Structured Formatting
# =============================================================================

TYPE_ORDER: list[FragmentType] = [
    # Phase 5: USER_PROFILE sits second, just after core identity, so the
    # agent learns who it's working with before reading anything else.
    FragmentType.IDENTITY,
    FragmentType.USER_PROFILE,
    FragmentType.WORKSPACE,
    FragmentType.ARTIFACT,
    FragmentType.INLINE,
    FragmentType.VAULT,
    FragmentType.SOURCE,
    FragmentType.LESSON,
    FragmentType.CONVERSATION,
    FragmentType.MEMORY,
]

# Section headers for each fragment type — gives the LLM structure
TYPE_HEADERS: dict[FragmentType, str] = {
    FragmentType.IDENTITY: "## USER CONTEXT",
    FragmentType.USER_PROFILE: "## USER PROFILE",
    FragmentType.WORKSPACE: "## WORKSPACE CONTEXT",
    FragmentType.ARTIFACT: "## PREVIOUSLY GENERATED ARTIFACTS",
    FragmentType.INLINE: "## INLINE ATTACHMENTS",
    FragmentType.VAULT: "## ATTACHED FILES",
    FragmentType.SOURCE: "## RELEVANT KNOWLEDGE",
    FragmentType.LESSON: "## FIRM LESSONS",
    FragmentType.CONVERSATION: "## CONVERSATION HISTORY",
    FragmentType.MEMORY: "## MEMORY",
}


def order_fragments_deterministic(fragments: list[ContextFragment]) -> list[ContextFragment]:
    """
    Deterministic ordering: group by type (fixed order), then sort by
    composite score within type. Same input always produces same output.
    """
    type_positions = {t: i for i, t in enumerate(TYPE_ORDER)}

    def sort_key(f: ContextFragment) -> tuple[int, float, str]:
        pos = type_positions.get(f.fragment_type, len(TYPE_ORDER))
        return (pos, -f.composite_score, f.content_hash)

    return sorted(fragments, key=sort_key)


_CITABLE_SOURCE_TYPES = {"rag", "vault_rag"}
# Allowed characters for ids inside a [SRC:...] / [PROV:...] marker — mirrors
# the regex in cyrenza/tools/artifact_synthesis/provenance.py::PROV_RE.
_ID_SAFE_RE = re.compile(r"^[A-Za-z0-9._\-]+$")


def _src_tag(provenance: Provenance) -> str:
    """Return a ``[SRC:chunk_id:source_file_id:page]`` tag for citable
    fragments, or ``""`` when the fragment can't be cited (e.g. identity,
    workspace, raw conversation history).

    The agent is told to copy these ids verbatim into ``[PROV:...]``
    markers when stating a fact from the fragment. RAG chunks carry no
    page today, so we anchor at page 0 — the marker format reserves
    position 0 for "page unknown".
    """
    if provenance is None:
        return ""
    if provenance.source_type not in _CITABLE_SOURCE_TYPES:
        return ""
    chunk_id = (provenance.chunk_id or provenance.source_id or "").strip()
    source_file_id = (provenance.document_id or "").strip()
    if not chunk_id or not source_file_id:
        return ""
    if not _ID_SAFE_RE.match(chunk_id) or not _ID_SAFE_RE.match(source_file_id):
        return ""
    return f"[SRC:{chunk_id}:{source_file_id}:0]"


def format_context_structured(fragments: list[ContextFragment]) -> str:
    """
    Format fragments into structured context with section headers.
    Groups by type, adds headers, so the LLM knows what each piece is.

    Citable fragments (RAG / vault-RAG chunks) are suffixed with a
    ``[SRC:chunk_id:source_file_id:page]`` tag so the agent has the
    exact values it must drop into a ``[PROV:...]`` citation marker
    when quoting the fragment. Non-citable fragments (identity,
    workspace, conversation history) flow through unchanged.
    """
    if not fragments:
        return ""

    sections: dict[FragmentType, list[str]] = {}
    for f in fragments:
        if f.fragment_type not in sections:
            sections[f.fragment_type] = []
        content = f.content
        tag = _src_tag(f.provenance)
        if tag:
            content = f"{content}\n{tag}"
        sections[f.fragment_type].append(content)

    parts: list[str] = []
    for ftype in TYPE_ORDER:
        if ftype in sections:
            header = TYPE_HEADERS.get(ftype, f"## {ftype.value.upper()}")
            content = "\n".join(sections[ftype])
            parts.append(f"{header}\n{content}")

    return "\n\n".join(parts)


def compute_request_hash(
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    query: str,
    vault_file_ids: list[str],
    token_budget: int,
    conversation_id: str | None = None,
    agent_id: str | None = None,
) -> str:
    """Deterministic hash of request parameters — same request = same hash.

    ``conversation_id`` + ``agent_id`` are part of the identity
    (2026-06-12): compiled context includes conversation-sourced
    fragments, so omitting them let the same query in two different
    conversations (or to two different agents) within the 30s TTL share
    a cache entry — cross-conversation context bleed (audit finding).
    """
    key_parts = [
        tenant_id,
        workspace_id,
        user_id,
        conversation_id or "",
        agent_id or "",
        query,
        str(token_budget),
        ",".join(sorted(vault_file_ids)),
    ]
    return hashlib.sha256("|".join(key_parts).encode()).hexdigest()[:16]


# =============================================================================
# Main Compiler — Orchestrates all 5 capabilities
# =============================================================================

async def compile_context(
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    conversation_id: str | None,
    vault_file_ids: list[str],
    query: str,
    system_prompt: str,
    db: AsyncSession,
    redaction_policy: RedactionPolicy | None = None,
    inline_files: list[dict[str, Any]] | None = None,
    agent_id: str | None = None,
) -> CompiledContext:
    """
    Full context compilation pipeline:
    1. Parallel fetch from 6 sources (identity, workspace, conversation, vault, RAG, artifacts)
    2. PII redaction (configurable per tenant)
    3. Score and pack to token budget (with truncation, not discard)
    4. Deterministic ordering
    5. Structured formatting with section headers
    """
    start = time.monotonic()
    settings = get_settings()
    budget = settings.model_context_window

    # Phase 6 — request-hash cache. Computed first (cheap hash) so a
    # repeat-within-30s request (page refresh, retry, A/B click) hits
    # Redis instead of re-running the 6-source parallel fetch. 30s TTL
    # keeps data-staleness bounded: a user who uploads a vault file
    # and immediately asks about it sees the fresh fetch on the *next*
    # turn, not a cached earlier result.
    _req_hash = compute_request_hash(
        tenant_id, workspace_id, user_id, query, vault_file_ids, budget,
        conversation_id=conversation_id, agent_id=agent_id,
    )
    _cached = await _try_read_ctx_cache(_req_hash)
    if _cached is not None:
        try:
            from cyrenza.observability import metrics as _metrics
            _metrics.record_context_cache_hit()
        # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
        except Exception:
            pass
        return _cached

    # Phase 6 — set up the degraded-mode collector for this call.
    # ContextVar is async-safe: concurrent compile_context calls each
    # see their own flags. Token here resets on exit so we never leak
    # a flag dict across calls.
    _degraded: dict[str, Any] = {}
    _cv_token = _CTX_DEGRADED_FLAGS.set(_degraded)

    try:
        # 1. Parallel fetch from all sources (including inline files if present)
        fragments, source_counts = await fetch_context_parallel(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            user_id=user_id,
            conversation_id=conversation_id,
            vault_file_ids=vault_file_ids,
            query=query,
            db=db,
            token_budget=budget,
            inline_files=inline_files,
            agent_id=agent_id,
        )

        # 2. PII redaction
        fragments, pii_count, redaction_report = redact_fragments(
            fragments, redaction_policy,
        )

        # 3. Pack to budget
        system_tokens = _estimate_tokens(system_prompt)
        query_tokens = _estimate_tokens(query)
        packed = pack_fragments_to_budget(
            fragments=fragments,
            token_budget=budget,
            system_prompt_tokens=system_tokens,
            new_message_tokens=query_tokens,
        )

        # 4. Deterministic ordering
        ordered = order_fragments_deterministic(packed)

        # 5. Structured formatting
        system_context = format_context_structured(ordered)
        total_tokens = _estimate_tokens(system_context)

        # Collect provenance
        provenance_records = collect_provenance(ordered)

        compile_time = (time.monotonic() - start) * 1000

        # Phase 6 — if PII was redacted, record it as a degraded-mode
        # signal too. The *why* matters: the user should see a banner
        # saying "N items redacted per org policy" so they understand
        # the slight drop in answer quality when a sensitive term was
        # replaced with a placeholder.
        if pii_count > 0:
            _mark_ctx_degraded(
                "pii_redacted",
                pii_count=pii_count,
                per_kind=redaction_report,
            )

        logger.info("context_compiled",
                    sources=source_counts,
                    fragments_fetched=len(fragments),
                    fragments_packed=len(ordered),
                    pii_redacted=pii_count,
                    total_tokens=total_tokens,
                    budget_tokens=budget,
                    compile_time_ms=round(compile_time, 1),
                    degraded_reason=_degraded.get("reason"))

        compiled = CompiledContext(
            fragments=ordered,
            system_context=system_context,
            total_tokens=total_tokens,
            token_budget=budget,
            pii_redacted_count=pii_count,
            provenance_records=provenance_records,
            request_hash=_req_hash,
            compile_time_ms=compile_time,
            sources_fetched=source_counts,
            degraded_reason=_degraded.get("reason"),
            degraded_detail=_degraded.get("detail", {}),
            redaction_report=redaction_report,
        )
        if compiled.degraded_reason:
            try:
                from cyrenza.observability import metrics as _metrics
                _metrics.record_context_degraded(reason=compiled.degraded_reason)
            # rationale: context assembly best-effort; fall back to degraded context rather than block the turn
            except Exception:
                pass
        # Phase 6 — cache the compiled result so a repeat-within-30s
        # request hits it. We only cache *non-degraded* results: a
        # degraded compile was the product of transient infra (vault
        # RAG timeout, budget exhaustion from system-prompt bloat)
        # which should re-run rather than serve the same thin answer
        # twice. PII redaction still caches — the redaction is
        # deterministic and the user-visible behaviour is unchanged.
        if not _degraded.get("reason") or _degraded.get("reason") == "pii_redacted":
            await _try_write_ctx_cache(_req_hash, compiled)
        return compiled
    finally:
        _CTX_DEGRADED_FLAGS.reset(_cv_token)


# =============================================================================
# Conversation History — needed by stream.py for persistence + LLM message format
# =============================================================================

_HISTORY_TOOL_RESULT_MAX_CHARS = 16_000  # mirror stream.TOOL_RESULT_MAX_CHARS


def _truncate_history_tool_result(content: Any) -> Any:
    """Cap a persisted tool_result re-injected on history reload.

    Tool results are persisted at up to 256 KB each; replaying them at
    full size on the next turn's first provider call overflowed the
    request and cascaded to "all providers unavailable" (the "streaming
    fails on the next prompt" failure). Mirror the in-loop per-result cap
    so a heavy first turn can't poison turn N+1. Non-str payloads pass
    through unchanged.
    """
    if isinstance(content, str) and len(content) > _HISTORY_TOOL_RESULT_MAX_CHARS:
        return (
            content[:_HISTORY_TOOL_RESULT_MAX_CHARS]
            + "\n…[truncated on history reload]"
        )
    return content


async def load_conversation_history(
    conversation_id: str | None,
    tenant_id: str,
    db: AsyncSession,
    max_messages: int = 200,
) -> tuple[ConversationRow | None, list[dict[str, Any]], bool]:
    """
    Load conversation and format as Anthropic API messages.
    Used by stream.py for the LLM call (needs tool_use/tool_result blocks).

    Returns (conversation, messages, last_incomplete) where last_incomplete
    is True when the most recent assistant message was interrupted
    (stop_reason != "end_turn").
    """
    if not conversation_id:
        return None, [], False

    conv = await db.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != tenant_id:
        return None, [], False

    stmt = (
        select(MessageRow)
        .where(MessageRow.conversation_id == conversation_id)
        .order_by(MessageRow.sequence)
        .limit(max_messages)
    )
    result = await db.execute(stmt)
    rows = result.scalars().all()

    messages = []
    last_incomplete = False
    for row in rows:
        msg: dict[str, Any] = {"role": row.role, "content": row.content}
        if row.role == "assistant" and row.tool_calls:
            content_blocks: list[dict[str, Any]] = []
            if row.content:
                content_blocks.append({"type": "text", "text": row.content})
            for tc in row.tool_calls:
                # Skip a partial-persisted tool_call that lost its id
                # (crash/timeout mid-execution): an unmatched tool_use 400s
                # the provider on reload. The tool_result loop below skips
                # the same tcs, so the two sets stay balanced.
                if not tc.get("id"):
                    continue
                content_blocks.append({
                    "type": "tool_use",
                    "id": tc["id"],
                    "name": tc.get("name", "tool"),
                    "input": tc.get("input", {}),
                })
            msg["content"] = content_blocks or (row.content or "")
            messages.append(msg)
            # 2026-05-21 — Anthropic (and OpenAI's tool protocol)
            # require every assistant ``tool_use`` block to be
            # IMMEDIATELY followed by a user message carrying the
            # matching ``tool_result`` blocks. Pre-2026-05-21 this
            # loader emitted only the ``tool_use`` side on history
            # reload — so on any follow-up turn after a tool-using
            # assistant message, Anthropic returned a 400
            # ``tool_use ids were found without tool_result blocks``
            # and the fallback chain cascaded to "All LLM providers
            # unavailable" on the FE. The tool results were never
            # missing from persistence — they live on each tc dict
            # as ``result_content`` / ``result_is_error`` — they
            # just weren't being projected back to the LLM message
            # shape on reload.
            # 2026-06-16 — cap each replayed result. Tool results persist at
            # up to 256 KB each; replaying them full-size on turn N+1's first
            # provider call overflowed the request and cascaded to "all
            # providers unavailable" (the "streaming fails on the next prompt"
            # report). Mirror the in-loop per-result cap on reload.
            tool_result_blocks: list[dict[str, Any]] = []
            for tc in row.tool_calls:
                tc_id = tc.get("id")
                if not tc_id:
                    continue
                tool_result_blocks.append({
                    "type": "tool_result",
                    "tool_use_id": tc_id,
                    "content": _truncate_history_tool_result(tc.get(
                        "result_content",
                        "[tool result unavailable on history reload]",
                    )),
                    "is_error": bool(tc.get("result_is_error", False)),
                })
            if tool_result_blocks:
                messages.append({"role": "user", "content": tool_result_blocks})
            continue
        elif row.role == "tool" and row.tool_results:
            # Dead branch in production (no row is ever persisted
            # with role="tool" today). Kept defensively in case a
            # future migration starts persisting separate tool rows
            # — the projection still produces a valid Anthropic
            # message shape.
            tool_result_blocks = []
            for tr in row.tool_results:
                tool_result_blocks.append({
                    "type": "tool_result",
                    "tool_use_id": tr["tool_use_id"],
                    "content": tr.get("content", ""),
                    "is_error": tr.get("is_error", False),
                })
            msg = {"role": "user", "content": tool_result_blocks}
        messages.append(msg)

    # Check if the last assistant message was interrupted
    if rows:
        last_assistant = next(
            (r for r in reversed(rows) if r.role == "assistant"), None,
        )
        if last_assistant and getattr(last_assistant, "stop_reason", "end_turn") != "end_turn":
            last_incomplete = True

    return conv, messages, last_incomplete


# ---------------------------------------------------------------------------
# Continuation intent detection
# ---------------------------------------------------------------------------

_CONTINUATION_PATTERNS: frozenset[str] = frozenset({
    "continue",
    "try again",
    "keep going",
    "go on",
    "resume",
    "carry on",
    "finish",
    "finish that",
    "you were saying",
    "pick up where you left off",
    "continue where you left off",
    "please continue",
    "can you continue",
    "keep writing",
})


def detect_continuation_intent(user_message: str) -> bool:
    """Return True if the user message is a short, unambiguous retry/continue request.

    Only matches exact phrases -- if the user writes something more complex like
    "Continue the analysis and also add X", the LLM already sees the partial response
    in history and can handle it without explicit injection.
    """
    normalized = user_message.strip().lower().rstrip(".!?")
    return normalized in _CONTINUATION_PATTERNS
