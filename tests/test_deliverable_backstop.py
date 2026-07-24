"""Deterministic deliverable backstop ("complete the slice").

When a weak/free-tier model ships prose instead of calling create_artifact even
after the forced round, the backstop renders that prose into the owed deliverable
so the turn produces a document. These tests lock the decision + the never-raises
contract without any LLM/DB (CreateArtifactTool is mocked).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from cyrenza.pipeline import _deliverable_backstop as B  # noqa: N812 — conventional short alias in this test

_AGENT = SimpleNamespace(name="Cy CRE Credit Memo Agent", industry="commercial_real_estate", system_prompt="sp", agent_id="cre-credit-memo")
_AUTH = SimpleNamespace(tenant_id="t-1", user_id="u-1")
_REQ = SimpleNamespace(workspace_id="ws-1")
_CONV = SimpleNamespace(id="conv-1")
_MEMO = "## Credit Memo\n" + ("EBITDA leverage covenant recommendation analysis. " * 20)  # > 400 chars


def _kwargs(**over):
    base = dict(
        accumulated_text=_MEMO, artifact_type="credit_memo", agent=_AGENT, auth=_AUTH,
        request=_REQ, db=None, redis=None, conv=_CONV, message_id="m-1", registry=None,
    )
    base.update(over)
    return base


class _FakeTool:
    def __init__(self, *, data=None, is_error=False, raises=False):
        self._data, self._is_error, self._raises = data, is_error, raises

    async def execute(self, args, ctx):
        if self._raises:
            raise RuntimeError("render blew up")
        # the helper passes render-only content (no findings) + a docx format
        assert args.get("content") and "format" in args
        return SimpleNamespace(data=self._data, is_error=self._is_error)


def _patch_tool(monkeypatch, **fake):
    monkeypatch.setattr(
        "cyrenza.tools.create_artifact.CreateArtifactTool",
        lambda: _FakeTool(**fake),
    )


@pytest.mark.asyncio
async def test_skips_thin_text():
    out = await B.render_owed_deliverable(**_kwargs(accumulated_text="too short"))
    assert out is None  # below _MIN_DELIVERABLE_CHARS


@pytest.mark.asyncio
async def test_skips_when_no_conversation():
    out = await B.render_owed_deliverable(**_kwargs(conv=SimpleNamespace(id=None)))
    assert out is None


@pytest.mark.asyncio
async def test_renders_and_reports_ok(monkeypatch):
    _patch_tool(monkeypatch, data={"artifact_id": "art-1", "format": "docx", "title": "Credit Memo"})
    out = await B.render_owed_deliverable(**_kwargs())
    assert out == {"ok": True, "artifact_id": "art-1", "format": "docx", "title": "Credit Memo"}


@pytest.mark.asyncio
async def test_never_raises_on_render_failure(monkeypatch):
    _patch_tool(monkeypatch, raises=True)
    out = await B.render_owed_deliverable(**_kwargs())
    assert out == {"ok": False}  # surfaced as a soft failure, not an exception


@pytest.mark.asyncio
async def test_error_result_reported_not_ok(monkeypatch):
    _patch_tool(monkeypatch, data=None, is_error=True)
    out = await B.render_owed_deliverable(**_kwargs())
    assert out == {"ok": False}


def test_derive_title_prefers_heading():
    assert B._derive_title("# Harbour Logistics Credit Memo\n\nbody", _AGENT) == "Harbour Logistics Credit Memo"
    assert B._derive_title("x", _AGENT) == "CRE Credit Memo Agent"  # falls back to de-prefixed agent name
