"""PR8 — extracted prompt_refiner module.

The refactor is pure (refinement.py used to inline these functions);
existing test_tranche8_* suites still pass against the new
``_llm_refine`` re-export. This file locks in the new module's
direct contract:

  * ``llm_refine_cluster`` returns the directive text on a happy
    path, the sentinel ``"NO OVERRIDE"`` on provider failure or
    on an empty model response.
  * ``REFINER_SYSTEM_PROMPT`` is the same text the legacy module
    used (the re-export round-trip preserves it).
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.learning.prompt_refiner import (
    REFINER_SYSTEM_PROMPT,
    llm_refine_cluster,
)


def test_legacy_reexport_matches_new_constant():
    """refinement.py re-exports the constant under the historical
    name ``_REFINER_SYSTEM`` for backwards compatibility with any
    code or test that imported it from the old path."""
    from cyrenza.learning.refinement import _REFINER_SYSTEM
    assert _REFINER_SYSTEM is REFINER_SYSTEM_PROMPT


def test_legacy_reexport_function_matches_new_function():
    from cyrenza.learning.refinement import _llm_refine
    assert _llm_refine is llm_refine_cluster


@pytest.mark.asyncio
async def test_refine_returns_no_override_on_provider_failure():
    """A provider exception during the stream call must surface as
    the ``NO OVERRIDE`` sentinel — never an exception that would
    halt the tenant sweep."""

    class _BoomProvider:
        async def stream(self, **kwargs):
            raise RuntimeError("provider down")
            yield  # pragma: no cover — generator marker

    class _Model:
        # 2026-07: prompt_refiner now runs get_model() through
        # live_equivalent_model() (registry.py) before the provider call, and
        # that mapper reads .model_id on the fall-through path
        # (_DEAD_PROVIDER_REDIRECT.get(model.model_id)). The mock must carry a
        # model_id or it AttributeErrors before the provider is ever exercised.
        model_id = "gpt-5.4-mini"
        provider = "anthropic"

    with patch(
        "cyrenza.llm.registry.get_model", new=lambda *_a, **_kw: _Model()
    ), patch(
        "cyrenza.llm.providers.get_provider", new=lambda *_a, **_kw: _BoomProvider()
    ):
        out = await llm_refine_cluster(["sample one", "sample two"], edit_type="addition")
    assert out == "NO OVERRIDE"


@pytest.mark.asyncio
async def test_refine_returns_no_override_on_empty_text():
    """An empty (or whitespace-only) model response must coerce to
    the sentinel — an empty directive isn't an actionable override."""

    class _EmptyProvider:
        async def stream(self, **kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(delta_type="text_delta", text="   ")

    class _Model:
        # See sibling test: live_equivalent_model() reads .model_id.
        model_id = "gpt-5.4-mini"
        provider = "anthropic"

    with patch(
        "cyrenza.llm.registry.get_model", new=lambda *_a, **_kw: _Model()
    ), patch(
        "cyrenza.llm.providers.get_provider", new=lambda *_a, **_kw: _EmptyProvider()
    ):
        out = await llm_refine_cluster(["x"], edit_type="addition")
    assert out == "NO OVERRIDE"


# ---------------------------------------------------------------------------
# 2026-06-12 — unattended loop close: auto-promotion of strong candidates.
# Pre-fix the loop dead-ended at status='candidate' (loader reads only
# 'live'; promotion required a human polling the admin queue).
# ---------------------------------------------------------------------------


async def _seed_override(
    db_session, *, tenant="t1", status="candidate", confidence=0.5,
    cluster="cl-1", count=8,
):
    import uuid as _uuid

    from cyrenza.models import TenantPromptOverrideRow

    row = TenantPromptOverrideRow(
        id=str(_uuid.uuid4()),
        tenant_id=tenant,
        agent_id_pattern="commercial_real_estate:*",
        pattern="edits tightened DSCR language",
        override_text="State the binding sizing constraint explicitly.",
        confidence=confidence,
        status=status,
        supporting_edit_count=count,
        source_cluster_id=cluster,
    )
    db_session.add(row)
    await db_session.commit()
    return row


@pytest.mark.asyncio
async def test_strong_candidate_auto_promotes(db_session):
    from cyrenza.learning.refinement import auto_promote_strong_candidates

    row = await _seed_override(db_session, confidence=0.85, cluster="cl-strong")
    n = await auto_promote_strong_candidates("t1", db_session)
    assert n == 1
    await db_session.refresh(row)
    assert row.status == "live"
    assert row.approved_by == "auto:refinement"
    assert row.approved_at is not None


@pytest.mark.asyncio
async def test_weak_candidate_stays_queued_for_humans(db_session):
    from cyrenza.learning.refinement import auto_promote_strong_candidates

    row = await _seed_override(db_session, confidence=0.55, cluster="cl-weak")
    n = await auto_promote_strong_candidates("t1", db_session)
    assert n == 0
    await db_session.refresh(row)
    assert row.status == "candidate"
    assert row.approved_by is None


@pytest.mark.asyncio
async def test_admin_decisions_are_never_overridden(db_session):
    from cyrenza.learning.refinement import auto_promote_strong_candidates

    rejected = await _seed_override(
        db_session, status="rejected", confidence=0.95, cluster="cl-rej",
    )
    archived = await _seed_override(
        db_session, status="archived", confidence=0.95, cluster="cl-arc",
    )
    n = await auto_promote_strong_candidates("t1", db_session)
    assert n == 0
    await db_session.refresh(rejected)
    await db_session.refresh(archived)
    assert rejected.status == "rejected"
    assert archived.status == "archived"


@pytest.mark.asyncio
async def test_tenant_scoping_is_respected(db_session):
    from cyrenza.learning.refinement import auto_promote_strong_candidates

    other = await _seed_override(
        db_session, tenant="t2", confidence=0.95, cluster="cl-other",
    )
    n = await auto_promote_strong_candidates("t1", db_session)
    assert n == 0
    await db_session.refresh(other)
    assert other.status == "candidate"


@pytest.mark.asyncio
async def test_kill_switch_disables_auto_promotion(db_session, monkeypatch):
    from cyrenza.config import get_settings
    from cyrenza.learning.refinement import auto_promote_strong_candidates

    row = await _seed_override(db_session, confidence=0.95, cluster="cl-kill")
    settings = get_settings()
    monkeypatch.setattr(settings, "learning_auto_promote", False)
    n = await auto_promote_strong_candidates("t1", db_session)
    assert n == 0
    await db_session.refresh(row)
    assert row.status == "candidate"
