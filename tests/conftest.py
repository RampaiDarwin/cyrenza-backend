"""
Test fixtures — mock LLM, mock vault, async DB, test client.
Includes: MockVectorStore, mock embeddings, mock Cohere, mock file storage,
mock LLM JSON responses, and populated memory rows.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import jwt as pyjwt
import numpy as np
import pytest
import pytest_asyncio

# Set test environment before importing app
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///test.db"
os.environ["REDIS_URL"] = "redis://localhost:6379/15"
os.environ["JWT_SECRET"] = "test-secret-key-for-testing-1234567890"
os.environ["ANTHROPIC_API_KEY"] = "test-key"
# Stub the OpenAI key for the default (mocked) test runs so nothing makes a
# real call. The calibrated routing-quality benchmark is the one path that
# needs a real embedding key, so leave an env-provided key intact when
# CYRENZA_ROUTING_CALIBRATED=1 (the CI routing-quality job sets both).
if os.getenv("CYRENZA_ROUTING_CALIBRATED") != "1":
    os.environ["OPENAI_API_KEY"] = "test-key"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_STORAGE_PATH"] = "/tmp/cyrenza-test-vault"

TEST_JWT_SECRET = os.environ["JWT_SECRET"]

# ---------------------------------------------------------------------------
# Hermetic settings (2026-07-02). Unit tests used to inherit the developer's
# live .env through pydantic-settings — a dead GOOGLE_API_KEY made the routing
# LLM tiebreak fire a REAL Gemini call (timeout -> different route -> a replay
# fixture flipped red), and ANTHROPIC_TRANSPORT=bedrock pointed provider
# construction at live AWS. Env-var overrides don't reliably win (pydantic
# ignores empty env values), so mutate the lru_cached Settings instance
# directly: the mocked suite must never see a live provider credential. The
# calibrated routing benchmark opts back in via CYRENZA_ROUTING_CALIBRATED=1.
if os.getenv("CYRENZA_ROUTING_CALIBRATED") != "1":
    from cyrenza.config import get_settings as _get_settings

    _hermetic_settings = _get_settings()
    _hermetic_settings.google_api_key = ""
    _hermetic_settings.anthropic_transport = "api"
    _hermetic_settings.embedding_provider = "openai"
    _hermetic_settings.local_model = ""


@pytest_asyncio.fixture
async def db_session():
    """In-memory async SQLite session for testing."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import cyrenza.models  # noqa: F401 — create_all only sees imported models
    from cyrenza.db import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def mock_redis():
    """Mock Redis client."""
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    redis.set = AsyncMock(return_value=True)
    redis.delete = AsyncMock(return_value=True)
    return redis


@pytest.fixture
def agent_registry(tmp_path):
    """Registry loaded with test agent YAMLs."""
    from cyrenza.agents.registry import AgentRegistry

    # Create a minimal test agent YAML
    agent_dir = tmp_path / "agents"
    agent_dir.mkdir()

    test_agent = {
        "agent_id": "test-analyst",
        "name": "Test Financial Analyst",
        "description": "A test agent for financial analysis",
        "version": "1.0.0",
        "archetype": "analysis",
        "industry": "finance",
        "status": "active",
        "routing_profile": "financial analysis credit risk valuation portfolio assessment",
        "tags": ["finance", "analysis", "credit", "valuation"],
        "mission": "Provide expert financial analysis",
        "non_objectives": ["Do not provide personal financial advice"],
        "model": {"capability_tier": "expert", "temperature": 0.15, "max_tokens": 12000},
        "tool_usage_guidance": "Use calculator for all math. Use vault_search to find documents.",
        "tools": [
            {"tool_id": "web_search"},
            {"tool_id": "calculator"},
            {"tool_id": "vault_search"},
            {"tool_id": "vault_fetch"},
            {"tool_id": "create_artifact"},
        ],
        "system_prompt": "You are a test financial analyst agent.",
        "few_shot_examples": [
            {
                "input": "What is the debt to equity ratio for a company with $100M debt and $200M equity?",
                "output": "The debt-to-equity ratio is 0.5x ($100M / $200M).",
            },
            {
                "input": "Calculate the EBITDA margin for a company with $500M revenue and $75M EBITDA.",
                "output": "EBITDA margin is 15% ($75M / $500M).",
            },
        ],
    }

    import yaml
    (agent_dir / "test_analyst.yaml").write_text(yaml.dump(test_agent))

    # General assistant — Phase 2 validator requires >=2 few_shot_examples.
    general = {
        "agent_id": "general-assistant",
        "name": "Cy General Assistant",
        "description": "General purpose assistant",
        "version": "1.0.0",
        "archetype": "hybrid",
        "industry": "business",
        "status": "active",
        "routing_profile": "general questions help tasks business operations",
        "tags": ["general", "business", "help"],
        "tools": [{"tool_id": "web_search"}, {"tool_id": "calculator"}],
        "system_prompt": "You are a general assistant.",
        "few_shot_examples": [
            {"input": "What can you help with?", "output": "I handle general business questions and basic calculations."},
            {"input": "What is 12% of $50k?", "output": "12% of $50,000 is $6,000."},
        ],
    }
    (agent_dir / "general_assistant.yaml").write_text(yaml.dump(general))

    # CRE agent — Phase 2 validator requires >=2 few_shot_examples.
    cre = {
        "agent_id": "cre-valuation",
        "name": "CRE Valuation Agent",
        "description": "Commercial real estate valuation",
        "version": "1.0.0",
        "archetype": "analysis",
        "industry": "commercial_real_estate",
        "status": "active",
        "routing_profile": "commercial real estate property valuation cap rate NOI",
        "tags": ["real_estate", "commercial", "valuation", "cap_rate"],
        "tools": [{"tool_id": "calculator"}, {"tool_id": "web_search"}],
        "system_prompt": "You are a CRE valuation agent.",
        "few_shot_examples": [
            {"input": "Value a property with $1M NOI and 6% cap rate.", "output": "Value = $1M / 0.06 = $16.67M."},
            {"input": "If NOI is $750k and cap rate is 7%, what is the value?", "output": "Value = $750k / 0.07 = $10.71M."},
        ],
    }
    (agent_dir / "cre_valuation.yaml").write_text(yaml.dump(cre))

    registry = AgentRegistry(str(agent_dir))
    registry.load()
    return registry


@pytest.fixture(scope="session")
def real_agent_registry():
    """Registry loaded with the REAL 80 production agent YAMLs.

    Session-scoped so all tests in the quality regression suite share
    the same registry — avoids re-parsing 80 YAML files per test.
    Read-only from the perspective of the tests.
    """
    from pathlib import Path

    from cyrenza.agents.registry import AgentRegistry

    # Walk up from tests/ to find cyrenza/agents/definitions
    here = Path(__file__).resolve().parent
    repo_root = here.parent
    definitions_path = repo_root / "cyrenza" / "agents" / "definitions"
    if not definitions_path.exists():
        pytest.skip(
            f"Real agent definitions not found at {definitions_path}"
        )

    registry = AgentRegistry(str(definitions_path))
    registry.load()
    if registry.count < 10:
        pytest.skip(
            f"Real agent registry only loaded {registry.count} agents "
            "— test suite requires at least 10"
        )
    return registry


@pytest.fixture(scope="session")
def real_agent_registry_with_embeddings(real_agent_registry):
    """Real registry with embeddings precomputed.

    Session-scoped because embedding computation is expensive (one
    embedding call per agent). This is a CALIBRATED quality benchmark, so
    it opts in EXPLICITLY via CYRENZA_ROUTING_CALIBRATED=1 (mirroring the
    real_db / real_redis convention) and SKIPS CLEAN otherwise — running it
    against a non-calibrated provider (e.g. gemini 768d vs the OpenAI-1536d
    distribution the thresholds + ground truth were built for) would grade
    the wrong vector space and produce meaningless failures.
    """
    import os

    from cyrenza.agents.router import compute_agent_embeddings
    from cyrenza.agents.routing_pre_and_post import is_embeddings_ready
    from cyrenza.rag.embeddings import embed_batch

    # Explicit opt-in for the calibrated routing stack. CI runs this in a
    # dedicated job that sets CYRENZA_ROUTING_CALIBRATED=1 alongside the
    # calibrated embedding provider + a live router-LLM key. Locally and in
    # the default CI matrix it skips clean — never silently grading a
    # mismatched provider against an OpenAI-calibrated ground truth. (The
    # source!=fallback assertion in the suite is the canary that catches a
    # broken router-LLM tiebreak, so it stays armed under the calibrated run.)
    if os.getenv("CYRENZA_ROUTING_CALIBRATED") != "1":
        pytest.skip(
            "routing-quality benchmark requires a calibrated embedding+LLM "
            "stack; set CYRENZA_ROUTING_CALIBRATED=1 (with the calibrated "
            "provider + a live router-LLM key) to run. Skipping clean."
        )

    try:
        compute_agent_embeddings(real_agent_registry, embed_fn=embed_batch)
    except Exception as e:
        pytest.skip(f"Failed to compute agent embeddings: {e}")

    if not is_embeddings_ready():
        pytest.skip(
            "Embeddings did not become ready after compute — see "
            "routing_pre_and_post logs"
        )

    return real_agent_registry


@pytest.fixture
def permissive_tenant_context():
    """Build a TenantContext that allows all industries.

    Shared helper for the quality / ambiguity / multilingual / adversarial
    test suites where tenant filtering is not under test.
    """
    from cyrenza.agents.router import TenantContext
    return TenantContext(
        tenant_id="test-tenant-quality",
        enabled_industries=[],  # empty = all
        disabled_agents=[],
        workspace_id="test-workspace",
        workspace_industry=None,
        workspace_default_agent=None,
        attachment_industry_hint=None,
        user_id="test-user",
        conversation_id=None,
    )


@pytest.fixture
def auth_context():
    """Default test auth context."""
    from cyrenza.auth.middleware import AuthContext
    return AuthContext(
        user_id="test-user-123",
        tenant_id="test-tenant-456",
        email="test@cyrenza.com",
        role="admin",
    )


def make_test_token(
    user_id: str = "test-user-123",
    tenant_id: str = "test-tenant-456",
    email: str = "test@cyrenza.com",
    role: str = "admin",
    expires_minutes: int = 60,
) -> str:
    """Create a valid JWT for testing API endpoints."""
    from datetime import datetime, timedelta
    payload = {
        "sub": user_id,
        "user_id": user_id,
        "tenant_id": tenant_id,
        "email": email,
        "role": role,
        "exp": datetime.now(UTC) + timedelta(minutes=expires_minutes),
    }
    return pyjwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


def auth_headers(
    user_id: str = "test-user-123",
    tenant_id: str = "test-tenant-456",
    role: str = "admin",
) -> dict[str, str]:
    """Return Authorization headers with a valid JWT.

    ``role`` defaults to ``"admin"`` for back-compat with existing tests
    that don't care about workspace-membership checks (admin bypass means
    they continue to pass without test rewrites). Pass ``role="user"``
    explicitly when testing membership / workspace-role enforcement —
    tenant admins bypass the workspace gate by design.
    """
    token = make_test_token(user_id=user_id, tenant_id=tenant_id, role=role)
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def test_client(agent_registry):
    """AsyncClient wrapping the FastAPI app for endpoint testing."""
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from cyrenza.app import create_app
    from cyrenza.db import Base

    # Create test app with in-memory DB
    app = create_app()

    # Override DB to in-memory SQLite
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    # Seed test tenant + user
    import bcrypt

    from cyrenza.models import TenantRow, UserRow, WorkspaceRow

    async with session_factory() as session:
        tenant = TenantRow(
            id="test-tenant-456",
            name="Test Tenant",
            slug="test-tenant",
            plan="enterprise",
            enabled_industries=[
                "business", "commercial_real_estate", "consulting", "finance",
                "insurance", "legal", "marketing", "residential_real_estate",
            ],
        )
        session.add(tenant)

        pw = bcrypt.hashpw(b"TestPass123!", bcrypt.gensalt()).decode()
        user = UserRow(
            id="test-user-123",
            tenant_id="test-tenant-456",
            email="test@cyrenza.com",
            username="testuser",
            password_hash=pw,
            role="admin",
            status="active",
            email_verified=True,
        )
        session.add(user)

        workspace = WorkspaceRow(
            id="test-ws-001",
            tenant_id="test-tenant-456",
            name="Test Workspace",
            slug="test-workspace",
            owner_id="test-user-123",
            is_personal=True,
        )
        session.add(workspace)
        await session.commit()

    # Inject test dependencies
    app.state.agent_registry = agent_registry
    # Expose the test session_factory on app.state so tests can seed
    # data through direct DB access without re-creating a fixture.
    # Read by tests via `test_client._transport.app.state.session_factory_test`
    # (httpx.AsyncClient with ASGITransport exposes `_transport.app`).
    app.state.session_factory_test = session_factory

    # Override get_session to use our test DB
    async def _test_get_session():
        async with session_factory() as session:
            yield session

    # Override get_redis with mock
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=None)
    mock_redis.set = AsyncMock(return_value=True)
    mock_redis.delete = AsyncMock(return_value=True)
    mock_redis.incr = AsyncMock(return_value=1)
    mock_redis.expire = AsyncMock(return_value=True)
    mock_redis.ping = AsyncMock(return_value=True)

    # Override FastAPI dependencies
    from cyrenza.db import get_redis as _orig_get_redis
    from cyrenza.db import get_session as _orig_get_session
    app.dependency_overrides[_orig_get_session] = _test_get_session
    app.dependency_overrides[_orig_get_redis] = lambda: mock_redis

    # Also patch module-level for code that imports directly (health endpoint)
    from cyrenza import db as _db_module
    original_get_session = _db_module.get_session
    original_get_redis = _db_module.get_redis
    _db_module.get_session = _test_get_session
    _db_module.get_redis = lambda: mock_redis

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    # Restore
    app.dependency_overrides.clear()
    _db_module.get_session = original_get_session
    _db_module.get_redis = original_get_redis
    await engine.dispose()


class MockAnthropicStream:
    """Mock Anthropic streaming response for testing."""

    def __init__(self, text: str, tool_calls: list[dict] | None = None):
        self._text = text
        self._tool_calls = tool_calls or []
        self._events: list[Any] = []
        self._build_events()

    def _build_events(self):
        # Text block
        self._events.append(_MockEvent("content_block_start", content_block=_MockBlock("text")))
        for i in range(0, len(self._text), 20):
            chunk = self._text[i:i + 20]
            self._events.append(_MockEvent(
                "content_block_delta",
                delta=_MockDelta("text_delta", text=chunk),
            ))
        self._events.append(_MockEvent("content_block_stop"))

        # Tool calls
        for tc in self._tool_calls:
            self._events.append(_MockEvent(
                "content_block_start",
                content_block=_MockBlock("tool_use", id=tc["id"], name=tc["name"]),
            ))
            input_json = json.dumps(tc["input"])
            self._events.append(_MockEvent(
                "content_block_delta",
                delta=_MockDelta("input_json_delta", partial_json=input_json),
            ))
            self._events.append(_MockEvent("content_block_stop"))

        # Message delta
        stop = "tool_use" if self._tool_calls else "end_turn"
        self._events.append(_MockEvent(
            "message_delta",
            delta=_MockDelta("message_delta", stop_reason=stop),
        ))

    async def __aiter__(self):
        for event in self._events:
            yield event

    async def get_final_message(self):
        return _MockFinalMessage(input_tokens=100, output_tokens=50)


class _MockEvent:
    def __init__(self, event_type: str, **kwargs):
        self.type = event_type
        for k, v in kwargs.items():
            setattr(self, k, v)


class _MockBlock:
    def __init__(self, block_type: str, **kwargs):
        self.type = block_type
        for k, v in kwargs.items():
            setattr(self, k, v)


class _MockDelta:
    def __init__(self, delta_type: str, **kwargs):
        self.type = delta_type
        for k, v in kwargs.items():
            setattr(self, k, v)


class _MockFinalMessage:
    def __init__(self, input_tokens: int, output_tokens: int):
        self.usage = _MockUsage(input_tokens, output_tokens)


class _MockUsage:
    def __init__(self, input_tokens: int, output_tokens: int):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


def make_mock_stream(text: str, tool_calls: list[dict] | None = None):
    """Create a mock that replaces client.messages.stream()."""
    stream = MockAnthropicStream(text, tool_calls)

    class MockContextManager:
        async def __aenter__(self):
            return stream

        async def __aexit__(self, *args):
            pass

    return MockContextManager()


# =============================================================================
# Mock Vector Store — in-memory with real cosine similarity
# =============================================================================

def _deterministic_vector(text: str, dims: int = 1536) -> list[float]:
    """Generate a deterministic vector from text via hash-seeded RNG."""
    seed = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    vec = rng.standard_normal(dims).astype(np.float32)
    norm = np.linalg.norm(vec)
    return (vec / norm).tolist() if norm > 0 else vec.tolist()


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    a_arr, b_arr = np.array(a), np.array(b)
    dot = np.dot(a_arr, b_arr)
    denom = np.linalg.norm(a_arr) * np.linalg.norm(b_arr)
    return float(dot / denom) if denom > 0 else 0.0


class MockVectorStore:
    """In-memory vector store matching the VectorStore interface."""

    def __init__(self):
        self._documents: list[dict[str, Any]] = []
        self._memories: list[dict[str, Any]] = []

    async def connect(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def store(
        self,
        chunks: list[dict[str, Any]],
        vectors: list[list[float]],
        tenant_id: str,
    ) -> int:
        for chunk, vector in zip(chunks, vectors):
            self._documents.append({
                **chunk,
                "_vector": vector,
                "_tenant_id": tenant_id,
                "chunk_id": chunk.get("chunk_id", str(uuid.uuid4())),
            })
        return len(chunks)

    async def delete_by_source(self, source_id: str, tenant_id: str) -> int:
        before = len(self._documents)
        self._documents = [
            d for d in self._documents
            if not (d.get("source_id") == source_id and d["_tenant_id"] == tenant_id)
        ]
        return before - len(self._documents)

    async def search(
        self,
        query_vector: list[float],
        tenant_id: str,
        query_text: str = "",
        top_k: int = 10,
        domain: str | None = None,
        source_ids: list[str] | None = None,
        min_score: float = 0.0,
        alpha: float | None = None,
        chunk_types: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        results = []
        for doc in self._documents:
            if doc["_tenant_id"] != tenant_id:
                continue
            if domain and doc.get("domain") != domain:
                continue
            if source_ids and doc.get("source_id") not in source_ids:
                continue
            if chunk_types and doc.get("chunk_type", "standard") not in chunk_types:
                continue

            # Cosine similarity for vector component
            vec_score = _cosine_similarity(query_vector, doc["_vector"])

            # Simple BM25 proxy: keyword overlap
            bm25_score = 0.0
            if query_text:
                q_words = set(query_text.lower().split())
                d_words = set(doc.get("content", "").lower().split())
                overlap = len(q_words & d_words)
                bm25_score = overlap / max(len(q_words), 1)

            _alpha = alpha if alpha is not None else 0.7
            score = _alpha * vec_score + (1 - _alpha) * bm25_score

            if score >= min_score:
                results.append({
                    "content": doc.get("content", ""),
                    "score": score,
                    "source_id": doc.get("source_id"),
                    "source_name": doc.get("source_name"),
                    "chunk_id": doc.get("chunk_id", str(uuid.uuid4())),
                    "chunk_index": doc.get("chunk_index", 0),
                    "domain": doc.get("domain"),
                    "chunk_type": doc.get("chunk_type", "standard"),
                    "parent_chunk_id": doc.get("parent_chunk_id", ""),
                    "context_header": doc.get("context_header", ""),
                    "section_path": doc.get("section_path", ""),
                })

        results.sort(key=lambda r: r["score"], reverse=True)
        return results[:top_k]

    async def search_with_parent_expansion(
        self,
        query_vector: list[float],
        tenant_id: str,
        query_text: str = "",
        top_k: int = 10,
        **kwargs,
    ) -> list[dict[str, Any]]:
        child_results = await self.search(
            query_vector, tenant_id, query_text,
            top_k=top_k * 2, chunk_types=["child", "standard"], **kwargs,
        )
        if not child_results:
            return []

        parent_ids = set()
        standard_results = []
        child_scores: dict[str, float] = {}

        for r in child_results:
            pid = r.get("parent_chunk_id", "")
            if pid and r.get("chunk_type") == "child":
                if pid not in child_scores or r["score"] > child_scores[pid]:
                    child_scores[pid] = r["score"]
                parent_ids.add(pid)
            else:
                standard_results.append(r)

        if not parent_ids:
            return child_results[:top_k]

        parents = [
            d for d in self._documents
            if d["_tenant_id"] == tenant_id
            and d.get("chunk_type") == "parent"
            and d.get("chunk_id") in parent_ids
        ]
        parent_results = []
        for p in parents:
            cid = p.get("chunk_id", "")
            parent_results.append({
                "content": p.get("content", ""),
                "score": child_scores.get(cid, 0.5),
                "source_id": p.get("source_id"),
                "source_name": p.get("source_name"),
                "chunk_id": cid,
                "chunk_index": p.get("chunk_index", 0),
                "domain": p.get("domain"),
                "chunk_type": "parent",
                "parent_chunk_id": "",
                "context_header": p.get("context_header", ""),
                "section_path": p.get("section_path", ""),
            })

        combined = parent_results + standard_results
        combined.sort(key=lambda x: x["score"], reverse=True)
        return combined[:top_k]

    async def store_memory_vector(
        self,
        memory_id: str,
        content: str,
        tenant_id: str,
        user_id: str,
        memory_type: str,
        vector: list[float],
    ) -> None:
        self._memories.append({
            "memory_id": memory_id,
            "content": content,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "memory_type": memory_type,
            "_vector": vector,
        })

    async def search_memories(
        self,
        query_vector: list[float],
        tenant_id: str,
        user_id: str,
        top_k: int = 10,
        min_score: float = 0.0,
    ) -> list[dict[str, Any]]:
        results = []
        for mem in self._memories:
            if mem["tenant_id"] != tenant_id or mem["user_id"] != user_id:
                continue
            score = _cosine_similarity(query_vector, mem["_vector"])
            if score >= min_score:
                results.append({
                    "memory_id": mem["memory_id"],
                    "content": mem["content"],
                    "memory_type": mem["memory_type"],
                    "score": score,
                })
        results.sort(key=lambda r: r["score"], reverse=True)
        return results[:top_k]


@pytest.fixture
def mock_vector_store():
    """Fresh in-memory vector store."""
    return MockVectorStore()


# =============================================================================
# Mock Embeddings — deterministic hash-based vectors
# =============================================================================

@pytest.fixture
def mock_embeddings():
    """Patches async_embed_text and async_embed_batch with deterministic vectors."""

    async def _mock_embed_text(text: str) -> list[float]:
        return _deterministic_vector(text)

    async def _mock_embed_batch(texts: list[str]) -> list[list[float]]:
        return [_deterministic_vector(t) for t in texts]

    def _mock_sync_embed_text(text: str) -> list[float]:
        return _deterministic_vector(text)

    def _mock_sync_embed_batch(texts: list[str]) -> list[list[float]]:
        return [_deterministic_vector(t) for t in texts]

    patches = [
        patch("cyrenza.rag.embeddings.async_embed_text", side_effect=_mock_embed_text),
        patch("cyrenza.rag.embeddings.async_embed_batch", side_effect=_mock_embed_batch),
        patch("cyrenza.rag.embeddings.embed_text", side_effect=_mock_sync_embed_text),
        patch("cyrenza.rag.embeddings.embed_batch", side_effect=_mock_sync_embed_batch),
    ]
    mocks = [p.start() for p in patches]
    yield mocks
    for p in patches:
        p.stop()


# =============================================================================
# Mock Cohere Reranking
# =============================================================================

@pytest.fixture
def mock_cohere_rerank():
    """Patches Cohere rerank to return results reordered by content length."""

    async def _mock_post(*args, **kwargs):
        resp = MagicMock()
        # Default: return indices sorted by content length (deterministic)
        results = []
        for i in range(5):  # Return up to 5
            results.append({"index": i, "relevance_score": 1.0 - (i * 0.15)})
        resp.status_code = 200
        resp.json.return_value = {"results": results}
        resp.raise_for_status = MagicMock()
        return resp

    with patch("httpx.AsyncClient.post", side_effect=_mock_post) as mock:
        yield mock


# =============================================================================
# Mock File Storage
# =============================================================================

@pytest.fixture
def mock_file_storage(tmp_path):
    """Patches vault reader/storage to use tmp_path."""
    file_contents: dict[str, str] = {}

    async def _mock_read(storage_path: str, document_type: str, pages=None) -> str:
        if storage_path in file_contents:
            return file_contents[storage_path]
        # Check tmp_path
        local = tmp_path / storage_path
        if local.exists():
            return local.read_text()
        return f"Mock content for {storage_path}"

    async def _mock_upload(data: bytes, path: str, **kwargs) -> str:
        dest = tmp_path / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return str(dest)

    def _mock_download_url(path: str, **kwargs) -> str:
        return f"file://{tmp_path / path}"

    patcher_read = patch(
        "cyrenza.vault.reader.read_file_content",
        side_effect=_mock_read,
    )
    patcher_artifact = patch(
        "cyrenza.vault.storage.store_artifact",
        side_effect=_mock_upload,
    )
    patcher_url = patch(
        "cyrenza.vault.storage.get_download_url",
        side_effect=_mock_download_url,
    )

    mock_read = patcher_read.start()
    mock_artifact = patcher_artifact.start()
    mock_url = patcher_url.start()
    yield {
        "read": mock_read,
        "store_artifact": mock_artifact,
        "url": mock_url,
        "contents": file_contents,
        "tmp_path": tmp_path,
    }
    patcher_read.stop()
    patcher_artifact.stop()
    patcher_url.stop()


# =============================================================================
# Mock LLM Provider — normalized stream events for any test
# =============================================================================

def make_mock_provider_events(text: str, tool_calls: list[dict] | None = None):
    """Create normalized provider StreamEvent sequence for testing.
    Use this when testing modules that consume provider events directly
    (batch extractor, memory extraction, etc.)."""
    from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd

    events: list[Any] = []
    # Text block
    events.append(BlockStart(block_type="text"))
    for i in range(0, len(text), 50):
        events.append(BlockDelta(delta_type="text_delta", text=text[i:i + 50]))
    events.append(BlockStop())

    # Tool calls
    if tool_calls:
        for tc in tool_calls:
            events.append(BlockStart(
                block_type="tool_use", block_id=tc["id"], tool_name=tc["name"],
            ))
            events.append(BlockDelta(
                delta_type="input_json_delta", partial_json=json.dumps(tc["input"]),
            ))
            events.append(BlockStop())

    stop = "tool_use" if tool_calls else "end_turn"
    events.append(MessageEnd(stop_reason=stop, input_tokens=100, output_tokens=50))
    return events


def make_mock_llm_json_response(data: Any):
    """Create mock provider events that return a JSON string — useful for
    batch planner, memory extraction, etc."""
    return make_mock_provider_events(json.dumps(data))


# =============================================================================
# Populated Memory Rows
# =============================================================================

@pytest_asyncio.fixture
async def populated_memories(db_session):
    """Insert 10 MemoryRow objects with varying types, ages, and entities."""
    from cyrenza.models import MemoryRow

    now = datetime.now(UTC)
    memories = [
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="Apple reported $120B revenue in Q4 2025",
            memory_type="numeric_fact",
            importance=0.9,
            entities=["Apple"],
            created_at=now - timedelta(days=5),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="User prefers detailed financial tables over summaries",
            memory_type="preference",
            importance=0.7,
            entities=[],
            created_at=now - timedelta(days=15),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="Board decided to proceed with Series C at $200M valuation",
            memory_type="decision",
            importance=0.95,
            entities=["Board"],
            created_at=now - timedelta(days=30),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="John Smith is the CFO of Acme Corp",
            memory_type="entity",
            importance=0.8,
            entities=["John Smith", "Acme"],
            created_at=now - timedelta(days=60),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="Quarterly review task is in progress",
            memory_type="task_status",
            importance=0.4,
            entities=[],
            created_at=now - timedelta(days=45),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="Company uses GAAP accounting standards",
            memory_type="fact",
            importance=0.6,
            entities=[],
            created_at=now - timedelta(days=90),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="Acme Corp has 500 employees across 3 offices",
            memory_type="entity",
            importance=0.7,
            entities=["Acme"],
            created_at=now - timedelta(days=120),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="User wants all artifacts in DOCX format",
            memory_type="preference",
            importance=0.6,
            entities=[],
            created_at=now - timedelta(days=200),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="Debt to equity target ratio is 0.5x",
            memory_type="numeric_fact",
            importance=0.85,
            entities=[],
            created_at=now - timedelta(days=10),
        ),
        MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            content="Migration to new CRM system deadline is 2026-06-01",
            memory_type="task_status",
            importance=0.75,
            entities=["CRM"],
            created_at=now - timedelta(days=3),
        ),
    ]

    for m in memories:
        db_session.add(m)
    await db_session.flush()
    return memories
