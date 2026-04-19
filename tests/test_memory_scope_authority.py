"""PR2.B2 — non-admin users cannot store tenant-scoped corrections.

The Haiku correction-detector classifies a user message and returns a
``CorrectionDetection`` carrying ``scope ∈ {conversation, workspace,
tenant}``. ``scope='tenant'`` writes a firm-wide override that
influences every other user's prompts. Pre-fix, any user could phrase
a correction such that the classifier returned ``tenant`` and have it
applied. The fix caps non-admin / non-owner callers to ``workspace``
and ticks ``cyrenza_memory_scope_downgraded_total``.

Three regressions:
  * Non-admin user, classifier scope='tenant' → stored at workspace,
    metric ticked.
  * Admin user, classifier scope='tenant' → stored at tenant.
  * Non-admin user, classifier scope='conversation' → stored at
    conversation (no downgrade).
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import patch

import pytest


@dataclass
class _Detection:
    """Minimal CorrectionDetection-shaped object for store_correction."""
    is_correction: bool
    correct_fact: str
    confidence: float
    scope: str

    def summarised(self) -> str:
        return self.correct_fact


@pytest.mark.asyncio
async def test_non_admin_tenant_scope_is_downgraded_to_workspace():
    from cyrenza.memory.store import store_correction

    captured: dict[str, str] = {}

    async def _spy_store_memory(**kwargs):
        captured["scope"] = kwargs.get("scope", "")
        return "memory-id-stub"

    metric_calls: list[dict] = []

    def _spy_metric(*, from_scope, to_scope, reason):
        metric_calls.append({"from": from_scope, "to": to_scope, "reason": reason})

    detection = _Detection(
        is_correction=True, correct_fact="Default model is gpt-5.4",
        confidence=0.95, scope="tenant",
    )
    with patch("cyrenza.memory.store.store_memory", new=_spy_store_memory), \
         patch("cyrenza.observability.metrics.record_memory_scope_downgraded",
               new=_spy_metric):
        memory_id = await store_correction(
            detection=detection,
            tenant_id="t1", user_id="u1", workspace_id="w1",
            conversation_id=None, agent_id=None, user_role="member",
        )

    assert memory_id == "memory-id-stub"
    assert captured["scope"] == "workspace", \
        "non-admin tenant-scope corrections must be downgraded"
    assert len(metric_calls) == 1
    assert metric_calls[0]["from"] == "tenant"
    assert metric_calls[0]["to"] == "workspace"


@pytest.mark.asyncio
async def test_admin_tenant_scope_is_preserved():
    from cyrenza.memory.store import store_correction

    captured: dict[str, str] = {}

    async def _spy_store_memory(**kwargs):
        captured["scope"] = kwargs.get("scope", "")
        return "memory-id-admin"

    metric_calls: list[dict] = []

    def _spy_metric(*, from_scope, to_scope, reason):
        metric_calls.append({"from": from_scope, "to": to_scope, "reason": reason})

    detection = _Detection(
        is_correction=True, correct_fact="House style: no em-dashes",
        confidence=0.95, scope="tenant",
    )
    with patch("cyrenza.memory.store.store_memory", new=_spy_store_memory), \
         patch("cyrenza.observability.metrics.record_memory_scope_downgraded",
               new=_spy_metric):
        await store_correction(
            detection=detection,
            tenant_id="t1", user_id="admin-1", workspace_id="w1",
            conversation_id=None, agent_id=None, user_role="admin",
        )

    assert captured["scope"] == "tenant", \
        "admin tenant-scope corrections must be preserved"
    assert len(metric_calls) == 0, "no downgrade metric for admins"


@pytest.mark.asyncio
async def test_non_admin_lower_scopes_pass_through():
    from cyrenza.memory.store import store_correction

    captured: dict[str, str] = {}

    async def _spy_store_memory(**kwargs):
        captured["scope"] = kwargs.get("scope", "")
        return "memory-id-conv"

    metric_calls: list[dict] = []

    def _spy_metric(*, from_scope, to_scope, reason):
        metric_calls.append({"from": from_scope, "to": to_scope, "reason": reason})

    detection = _Detection(
        is_correction=True, correct_fact="In this thread, prefer DOCX",
        confidence=0.95, scope="conversation",
    )
    with patch("cyrenza.memory.store.store_memory", new=_spy_store_memory), \
         patch("cyrenza.observability.metrics.record_memory_scope_downgraded",
               new=_spy_metric):
        await store_correction(
            detection=detection,
            tenant_id="t1", user_id="u1", workspace_id="w1",
            conversation_id="c1", agent_id=None, user_role="member",
        )

    assert captured["scope"] == "conversation"
    assert len(metric_calls) == 0
