"""Tests for the five post-capability follow-up items:

  1. Embedding-budget observation surface (shadow counter, per-tenant
     override, readiness endpoint).
  2. Benchmark prompt count expansion (≥25 per vertical).
  3. Vendor API paid paths (smoke — the stub-shape swap).
  4. Email provider selection + SMTP misconfiguration fallback.
  5. Consultation delta batching in the delegated loop.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.models import TenantEmbeddingBudgetRow, TenantRow


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "followup_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


# ---------------------------------------------------------------------------
# 1. Embedding-budget shadow counter + per-tenant override
# ---------------------------------------------------------------------------


@pytest.mark.skip(reason="per-tenant embedding-budget enforcement (observe-mode shadow tick + enforcement_enabled override) is unimplemented in cyrenza/rag/budget.py — infra, deferred; unskip when built (see project_cy_cleanup_backlog Stage 3)")
@pytest.mark.asyncio
async def test_shadow_counter_ticks_when_over_cap_observe_mode(isolated_db):
    """Global enforcement off + over-cap request → observe-only
    path + shadow counter +1."""
    from cyrenza.rag.budget import check_and_reserve

    isolated_db.add(TenantRow(id="t1", name="t1", slug="t1", plan="pro"))
    isolated_db.add(TenantEmbeddingBudgetRow(
        tenant_id="t1",
        tokens_used_today=0,
        daily_cap_tokens=1000,
        would_have_rejected_count=0,
    ))
    await isolated_db.commit()

    class _S:
        vault_embedding_budget_enforced = False
    with patch("cyrenza.rag.budget.get_settings", new=lambda: _S):
        # Under cap — no tick.
        await check_and_reserve("t1", 500, isolated_db)
        # Over cap — shadow tick.
        await check_and_reserve("t1", 700, isolated_db)

    row = (await isolated_db.execute(
        select(TenantEmbeddingBudgetRow).where(
            TenantEmbeddingBudgetRow.tenant_id == "t1",
        )
    )).scalar_one()
    assert row.would_have_rejected_count == 1


@pytest.mark.skip(reason="per-tenant embedding-budget enforcement (enforcement_enabled override) is unimplemented in cyrenza/rag/budget.py — infra, deferred; unskip when built (see project_cy_cleanup_backlog Stage 3)")
@pytest.mark.asyncio
async def test_per_tenant_enforcement_override_true_raises(isolated_db):
    """Per-tenant ``enforcement_enabled=True`` wins over global=False."""
    from cyrenza.rag.budget import EmbeddingBudgetExceeded, check_and_reserve

    isolated_db.add(TenantRow(id="t2", name="t2", slug="t2", plan="pro"))
    isolated_db.add(TenantEmbeddingBudgetRow(
        tenant_id="t2",
        tokens_used_today=0,
        daily_cap_tokens=500,
        enforcement_enabled=True,  # per-tenant ON even when global OFF
    ))
    await isolated_db.commit()

    class _S:
        vault_embedding_budget_enforced = False

    with patch("cyrenza.rag.budget.get_settings", new=lambda: _S), \
         pytest.raises(EmbeddingBudgetExceeded):
        await check_and_reserve("t2", 700, isolated_db)


@pytest.mark.skip(reason="per-tenant embedding-budget enforcement (enforcement_enabled override) is unimplemented in cyrenza/rag/budget.py — infra, deferred; unskip when built (see project_cy_cleanup_backlog Stage 3)")
@pytest.mark.asyncio
async def test_per_tenant_enforcement_override_false_never_raises(isolated_db):
    """Per-tenant ``enforcement_enabled=False`` wins over global=True."""
    from cyrenza.rag.budget import check_and_reserve

    isolated_db.add(TenantRow(id="t3", name="t3", slug="t3", plan="pro"))
    isolated_db.add(TenantEmbeddingBudgetRow(
        tenant_id="t3",
        tokens_used_today=0,
        daily_cap_tokens=500,
        enforcement_enabled=False,  # per-tenant OFF even when global ON
    ))
    await isolated_db.commit()

    class _S:
        vault_embedding_budget_enforced = True

    with patch("cyrenza.rag.budget.get_settings", new=lambda: _S):
        # Doesn't raise even though over cap + global enforcement ON.
        await check_and_reserve("t3", 700, isolated_db)


# ---------------------------------------------------------------------------
# 2. Benchmark prompt curation expansion
# ---------------------------------------------------------------------------


@pytest.mark.skip(reason="cyrenza.eval.benchmarks was deleted (94abbc2, dead competitive-benchmark harness); rebuild or delete this test before unskipping")
def test_curated_benchmarks_have_meaningful_prompt_counts():
    from cyrenza.eval.benchmarks import available_verticals, load_benchmark
    for vertical in available_verticals():
        spec = load_benchmark(vertical)
        assert len(spec.prompts) >= 25, (
            f"{vertical} benchmark should have >=25 curated prompts "
            f"before the leaderboard goes public; got {len(spec.prompts)}"
        )


# ---------------------------------------------------------------------------
# 3. Vendor API paid paths — shape smoke
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_capiq_http_falls_back_on_token_non_200():
    """The vendor http path returns an empty results shape on auth /
    network failure so the caller uses the free fallback instead of
    crashing the agent turn."""
    from cyrenza.connectors.finance.capiq import _capiq_http

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict | None = None):
            self.status_code = status_code
            self._payload = payload or {}
        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, *args, **kwargs): ...
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return None
        async def post(self, url, **kwargs):
            return _FakeResp(500)  # token endpoint fails
        async def get(self, url, **kwargs):
            return _FakeResp(200, {"results": []})

    with patch("httpx.AsyncClient", new=_FakeClient):
        result = await _capiq_http(
            query="Apple", client_id="x", client_secret="y", limit=10,
        )
    assert result == {"results": []}


@pytest.mark.asyncio
async def test_westlaw_http_falls_back_on_non_200():
    from cyrenza.connectors.legal.westlaw import _westlaw_http

    class _FakeResp:
        status_code = 403
        def json(self):
            return {}

    class _FakeClient:
        def __init__(self, *a, **k): ...
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return None
        async def get(self, url, **kwargs):
            return _FakeResp()

    with patch("httpx.AsyncClient", new=_FakeClient):
        out = await _westlaw_http(query="q", api_key="k", limit=10)
    assert out == {"results": []}


@pytest.mark.asyncio
async def test_costar_http_falls_back_on_network_error():
    from cyrenza.connectors.commercial_real_estate.costar import _costar_http

    class _FakeClient:
        def __init__(self, *a, **k): ...
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return None
        async def get(self, *a, **k):
            raise ConnectionError("network down")

    with patch("httpx.AsyncClient", new=_FakeClient):
        out = await _costar_http(query="q", api_key="k", limit=10)
    assert out == {"properties": []}


# ---------------------------------------------------------------------------
# 4. Email provider selection + fallback
# ---------------------------------------------------------------------------


def test_stub_is_default_provider():
    from cyrenza.email import StubEmailProvider, get_email_provider

    class _S:
        email_provider = "stub"
    with patch("cyrenza.config.get_settings", new=lambda: _S):
        provider = get_email_provider()
    assert isinstance(provider, StubEmailProvider)


def test_smtp_misconfiguration_falls_back_to_stub():
    """``email_provider=smtp`` but missing host/from → stub instead
    of silently queuing nothing (misconfigured deploys must not drop
    mail on the floor without warning)."""
    from cyrenza.email import StubEmailProvider, get_email_provider

    class _S:
        email_provider = "smtp"
        email_smtp_host = ""  # missing
        email_from_address = ""
    with patch("cyrenza.config.get_settings", new=lambda: _S):
        provider = get_email_provider()
    assert isinstance(provider, StubEmailProvider)


def test_smtp_provider_picked_up_when_configured():
    from cyrenza.email import SmtpEmailProvider, get_email_provider

    class _S:
        email_provider = "smtp"
        email_smtp_host = "email-smtp.us-east-1.amazonaws.com"
        email_smtp_port = 587
        email_smtp_user = "AKIA..."
        email_smtp_password = "secret"
        email_smtp_starttls = True
        email_from_address = "briefs@cyrenza.com"
    with patch("cyrenza.config.get_settings", new=lambda: _S):
        provider = get_email_provider()
    assert isinstance(provider, SmtpEmailProvider)
    assert provider.host == "email-smtp.us-east-1.amazonaws.com"
    assert provider.from_address == "briefs@cyrenza.com"


@pytest.mark.asyncio
async def test_stub_email_provider_logs_without_network():
    from cyrenza.email import StubEmailProvider
    out = await StubEmailProvider().send_email(
        to="u@x.test", subject="hi", body_text="body",
    )
    assert out["provider"] == "stub"
    assert out["status"] == "sent"
    assert out["detail"]["bytes"] == len("body")


# ---------------------------------------------------------------------------
# 5. Consultation delta batching via on_text_chunk
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_delegated_loop_batches_text_into_chunks():
    """Verify the on_text_chunk callback fires at the ~80-char batch
    size, not per-token, so the consultation_delta queue isn't flooded.
    """
    from cyrenza.llm.providers import BlockDelta, MessageEnd
    from cyrenza.tools.delegate_agent import _run_delegated_loop

    # Stream ~250 chars of text in 25-char chunks (10 events).
    chunks_in = ["0123456789" * 25]  # one big chunk
    # Break into 10-char events.
    flat = chunks_in[0]
    tiny_events = [
        BlockDelta("text_delta", text=flat[i : i + 10])
        for i in range(0, len(flat), 10)
    ]
    tiny_events.append(MessageEnd(input_tokens=100, output_tokens=50))

    async def _fake_stream():
        for ev in tiny_events:
            yield ev

    received: list[str] = []

    async def _callback(chunk: str) -> None:
        received.append(chunk)

    class _FakeModel:
        provider = "anthropic"
        model_id = "claude-haiku-4-5"

    class _FakeTarget:
        spec = {"model": {"temperature": 0.2}}

    class _FakeSettings:
        delegation_max_rounds = 1

    class _FakeCtx:
        tenant_id = "t"
        user_id = "u"
        workspace_id = "w"
        delegation_depth = 0
        db = None
        redis = None
        conversation_id = None
        message_id = None

    # _run_delegated_loop now drives the LLM via stream_with_fallback
    # (commit 8d62976), which is async and returns
    # (event_iterator, active_model, active_provider).
    async def _fake_stream_with_fallback(**kwargs):
        return _fake_stream(), _FakeModel(), "anthropic"

    with patch(
        "cyrenza.llm.providers.stream_with_fallback",
        new=_fake_stream_with_fallback,
    ), patch(
        "cyrenza.llm.registry.resolve_model",
        return_value=_FakeModel(),
    ):
        result = await _run_delegated_loop(
            ctx=_FakeCtx(),
            target=_FakeTarget(),
            registry=None,
            tool_registry=None,
            delegated_tools=None,
            system_prompt="You are a test agent.",
            messages=[{"role": "user", "content": "Test"}],
            settings=_FakeSettings(),
            on_text_chunk=_callback,
        )

    # 250 chars total / 80-char batch → ~3 emissions + final flush
    assert 2 <= len(received) <= 5, (
        f"Expected 2-5 batched emissions, got {len(received)}: {received}"
    )
    # Joined received chunks reconstruct the full text.
    assert "".join(received) == flat
    # Final loop result carries the full text.
    assert result.response_text == flat


@pytest.mark.asyncio
async def test_run_delegated_loop_without_callback_is_backwards_compat():
    """Legacy call sites that don't pass on_text_chunk must still
    work. Regression guard for the callers other than
    delegate_agent.execute."""
    from cyrenza.llm.providers import BlockDelta, MessageEnd
    from cyrenza.tools.delegate_agent import _run_delegated_loop

    events = [
        BlockDelta("text_delta", text="hello world"),
        MessageEnd(input_tokens=100, output_tokens=50),
    ]

    async def _fake_stream():
        for ev in events:
            yield ev

    class _FakeModel:
        provider = "anthropic"
        model_id = "m"

    class _FakeTarget:
        spec = {"model": {"temperature": 0.2}}

    class _FakeSettings:
        delegation_max_rounds = 1

    class _FakeCtx:
        tenant_id = "t"
        user_id = "u"
        workspace_id = "w"
        delegation_depth = 0
        db = None
        redis = None
        conversation_id = None
        message_id = None

    # See the batching test above — _run_delegated_loop drives the LLM
    # via the async stream_with_fallback (3-tuple return).
    async def _fake_stream_with_fallback(**kwargs):
        return _fake_stream(), _FakeModel(), "anthropic"

    with patch(
        "cyrenza.llm.providers.stream_with_fallback",
        new=_fake_stream_with_fallback,
    ), patch(
        "cyrenza.llm.registry.resolve_model",
        return_value=_FakeModel(),
    ):
        result = await _run_delegated_loop(
            ctx=_FakeCtx(),
            target=_FakeTarget(),
            registry=None, tool_registry=None, delegated_tools=None,
            system_prompt="sp",
            messages=[{"role": "user", "content": "q"}],
            settings=_FakeSettings(),
            # on_text_chunk omitted — legacy shape
        )
    assert result.response_text == "hello world"
