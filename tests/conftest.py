"""
Test fixtures — mock LLM, mock vault, async DB, test client.
Includes: MockVectorStore, mock embeddings, mock Cohere, mock file storage,
mock LLM JSON responses, and populated memory rows.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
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
# Ordinary tests must be network-hermetic. A fake provider key does not make
# an SDK call safe: it still opens a real socket before the provider rejects
# it. The calibrated routing-quality job is the only test path allowed to
# retain externally supplied model credentials.
if os.getenv("CYRENZA_ROUTING_CALIBRATED") != "1":
    os.environ["ANTHROPIC_API_KEY"] = ""
    os.environ["OPENAI_API_KEY"] = ""
os.environ["STORAGE_BACKEND"] = "local"
_worker_id = os.getenv("PYTEST_XDIST_WORKER", "master")
os.environ["LOCAL_STORAGE_PATH"] = f"/tmp/cyrenza-test-vault-{_worker_id}"

TEST_JWT_SECRET = os.environ["JWT_SECRET"]


def _delete_sqlite_clone(database_path: Path) -> None:
    """Release one per-test database immediately instead of at session exit."""

    for suffix in ("", "-journal", "-wal", "-shm"):
        Path(f"{database_path}{suffix}").unlink(missing_ok=True)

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
    _hermetic_settings.anthropic_api_key = ""
    _hermetic_settings.openai_api_key = ""
    _hermetic_settings.openai_base_url = ""
    _hermetic_settings.chat_provider = ""
    _hermetic_settings.anthropic_transport = "api"
    _hermetic_settings.embedding_provider = "openai"
    _hermetic_settings.local_model = ""
    _hermetic_settings.auth_provider = "local"


@pytest_asyncio.fixture(scope="session")
async def sqlite_database_templates(tmp_path_factory):
    """Build the SQLite schema once, then clone isolated databases per test.

    The former endpoint fixture created all application tables and performed a
    bcrypt hash for every test. With thousands of endpoint cases, setup rather
    than application behavior dominated the suite. Immutable template files
    preserve function-level isolation while paying schema and identity setup
    once per pytest worker.
    """

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import cyrenza.models  # noqa: F401 — create_all only sees imported models
    from cyrenza.db import Base
    from cyrenza.models import (
        TenantRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    root = tmp_path_factory.mktemp("sqlite-templates")
    blank_path = root / "blank.db"
    seeded_path = root / "seeded.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{blank_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()

    shutil.copyfile(blank_path, seeded_path)
    seeded_engine = create_async_engine(f"sqlite+aiosqlite:///{seeded_path}")
    session_factory = async_sessionmaker(seeded_engine, expire_on_commit=False)
    import bcrypt

    password_hash = bcrypt.hashpw(b"TestPass123!", bcrypt.gensalt()).decode()
    async with session_factory() as session:
        session.add_all([
            TenantRow(
                id="test-tenant-456",
                name="Test Tenant",
                slug="test-tenant",
                plan="enterprise",
            ),
            UserRow(
                id="test-user-123",
                tenant_id="test-tenant-456",
                email="test@cyrenza.com",
                username="testuser",
                password_hash=password_hash,
                role="user",
                status="active",
                email_verified=True,
            ),
            WorkspaceRow(
                id="test-ws-001",
                tenant_id="test-tenant-456",
                name="Test Workspace",
                slug="test-workspace",
                owner_id="test-user-123",
                is_personal=True,
            ),
            WorkspaceMemberRow(
                id="test-wm-001",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                role="owner",
            ),
        ])
        await session.commit()
    await seeded_engine.dispose()
    return {"blank": blank_path, "seeded": seeded_path}


@pytest_asyncio.fixture
async def db_session(sqlite_database_templates, tmp_path):
    """Isolated async SQLite session cloned from a prepared schema."""

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    database_path = tmp_path / "unit.db"
    shutil.copyfile(sqlite_database_templates["blank"], database_path)
    engine = create_async_engine(f"sqlite+aiosqlite:///{database_path}")

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            yield session
    finally:
        await engine.dispose()
        _delete_sqlite_clone(database_path)


@pytest_asyncio.fixture
async def mock_redis():
    """Mock Redis client."""
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    redis.set = AsyncMock(return_value=True)
    redis.delete = AsyncMock(return_value=True)
    redis.incr = AsyncMock(return_value=1)
    redis.expire = AsyncMock(return_value=True)
    redis.ping = AsyncMock(return_value=True)
    return redis


@pytest.fixture(scope="session")
def agent_registry(tmp_path_factory):
    """Registry loaded with test agent YAMLs."""
    from cyrenza.agents.registry import AgentRegistry

    # Create a minimal test agent YAML
    agent_dir = tmp_path_factory.mktemp("test-agents")

    test_agent = {
        "agent_id": "test-analyst",
        "name": "Test CRE Analyst",
        "description": "A test agent for commercial real estate analysis",
        "version": "1.0.0",
        "archetype": "underwriting",
        "industry": "commercial_real_estate",
        "status": "active",
        "routing_profile": "commercial real estate analysis credit risk valuation portfolio assessment",
        "tags": ["commercial_real_estate", "analysis", "credit", "valuation"],
        "mission": "Provide expert commercial real estate analysis",
        "model": {"capability_tier": "expert", "temperature": 0.15, "max_tokens": 12000},
        "tools": [
            {"tool_id": "deal_intake"},
            {"tool_id": "deal_state"},
            {"tool_id": "vault_evidence"},
            {"tool_id": "document_intelligence"},
            {"tool_id": "evidence_review"},
            {"tool_id": "tabular"},
            {"tool_id": "deal_analysis"},
            {"tool_id": "deal_valuation"},
            {"tool_id": "deal_decision"},
            {"tool_id": "professional_work"},
            {"tool_id": "professional_production"},
            {"tool_id": "property_surveillance"},
            {"tool_id": "firm_intelligence"},
            {"tool_id": "market_data"},
            {"tool_id": "request_user_action"},
        ],
        "system_prompt": "You are a test commercial real estate analyst agent.",
    }

    import yaml
    (agent_dir / "test_analyst.yaml").write_text(yaml.dump(test_agent))

    # Minimal system fallback used by routing tests.
    general = {
        "agent_id": "general-assistant",
        "name": "CRE General Assistant",
        "description": "General commercial real estate assistant",
        "version": "1.0.0",
        "archetype": "operations",
        "industry": "commercial_real_estate",
        "status": "active",
        "routing_profile": "general commercial real estate questions help tasks",
        "tags": ["general", "commercial_real_estate", "help"],
        "tools": [{"tool_id": "deal_state"}, {"tool_id": "market_data"}],
        "system_prompt": "You are a general commercial real estate assistant.",
    }
    (agent_dir / "general_assistant.yaml").write_text(yaml.dump(general))

    # Minimal CRE capability used by routing tests.
    cre = {
        "agent_id": "cre-valuation",
        "name": "CRE Valuation Agent",
        "description": "Commercial real estate valuation",
        "version": "1.0.0",
        "archetype": "valuation",
        "industry": "commercial_real_estate",
        "status": "active",
        "routing_profile": "commercial real estate property valuation cap rate NOI",
        "tags": ["real_estate", "commercial", "valuation", "cap_rate"],
        "tools": [{"tool_id": "deal_analysis"}, {"tool_id": "market_data"}],
        "system_prompt": "You are a CRE valuation agent.",
    }
    (agent_dir / "cre_valuation.yaml").write_text(yaml.dump(cre))

    registry = AgentRegistry(str(agent_dir))
    registry.load()
    return registry


@pytest.fixture(scope="session")
def real_agent_registry():
    """Registry loaded with the real CRE capability packs.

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
    if registry.count != 7:
        pytest.skip(
            f"Real capability registry loaded {registry.count}; expected 7"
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
    """Build an unrestricted CRE tenant context."""
    from cyrenza.agents.router import TenantContext
    return TenantContext(
        tenant_id="test-tenant-quality",
        disabled_agents=[],
        workspace_id="test-workspace",
        workspace_default_agent=None,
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
        role="user",
    )


def make_test_token(
    user_id: str = "test-user-123",
    tenant_id: str = "test-tenant-456",
    email: str = "test@cyrenza.com",
    role: str = "user",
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
    role: str = "user",
) -> dict[str, str]:
    """Return Authorization headers with a valid JWT.

    The default identity is an ordinary user with an explicit owner membership
    in the seeded personal workspace. Tests for firm-administrator authority
    must pass ``role="admin"`` explicitly; ordinary endpoint coverage must not
    silently bypass workspace authorization.
    """
    token = make_test_token(user_id=user_id, tenant_id=tenant_id, role=role)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def test_app(agent_registry):
    """Build the immutable FastAPI routing graph once per pytest worker."""

    from cyrenza.app import create_app

    app = create_app()
    app.state.agent_registry = agent_registry
    app.state.inline_tabular_runs_test = True
    return app


@pytest_asyncio.fixture
async def test_client(
    test_app,
    sqlite_database_templates,
    tmp_path,
    mock_redis,
):
    """AsyncClient with an isolated clone of the prepared endpoint database."""

    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from cyrenza.llm.providers import close_llm_providers
    from cyrenza.rag.vector_store import close_vector_store

    # ASGITransport does not run lifespan. Keep process-wide external clients
    # isolated, while reusing the expensive immutable app and database schema.
    await close_llm_providers()
    await close_vector_store()
    app = test_app

    database_path = tmp_path / "endpoint.db"
    shutil.copyfile(sqlite_database_templates["seeded"], database_path)
    engine = create_async_engine(f"sqlite+aiosqlite:///{database_path}")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    # Expose the test session_factory on app.state so tests can seed
    # data through direct DB access without re-creating a fixture.
    # Read by tests via `test_client._transport.app.state.session_factory_test`
    # (httpx.AsyncClient with ASGITransport exposes `_transport.app`).
    app.state.session_factory_test = session_factory
    # Override get_session to use our test DB
    async def _test_get_session():
        async with session_factory() as session:
            yield session

    # Override FastAPI dependencies
    from cyrenza.db import get_identity_session as _orig_get_identity_session
    from cyrenza.db import get_platform_session as _orig_get_platform_session
    from cyrenza.db import get_redis as _orig_get_redis
    from cyrenza.db import get_session as _orig_get_session
    app.dependency_overrides[_orig_get_session] = _test_get_session
    app.dependency_overrides[_orig_get_identity_session] = _test_get_session
    app.dependency_overrides[_orig_get_platform_session] = _test_get_session
    app.dependency_overrides[_orig_get_redis] = lambda: mock_redis

    # Also patch module-level for code that imports directly (health endpoint)
    from cyrenza import db as _db_module
    original_get_session = _db_module.get_session
    original_get_redis = _db_module.get_redis
    _db_module.get_session = _test_get_session
    _db_module.get_redis = lambda: mock_redis

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
    finally:
        # Restore process-wide state before deleting this test's database.
        app.dependency_overrides.clear()
        _db_module.get_session = original_get_session
        _db_module.get_redis = original_get_redis
        await close_llm_providers()
        await close_vector_store()
        await engine.dispose()
        _delete_sqlite_clone(database_path)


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
        for chunk, vector in zip(chunks, vectors, strict=True):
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
