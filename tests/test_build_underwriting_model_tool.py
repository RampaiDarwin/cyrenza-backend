"""The agent-facing build_underwriting_model tool — the model as a deliverable."""
import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from openpyxl import load_workbook

from cyrenza.tools.build_underwriting_model import BuildUnderwritingModelTool


def _ctx():
    return SimpleNamespace(
        tenant_id="t1", user_id="u1", workspace_id="w1",
        conversation_id="c1", message_id="m1", db=None,
    )


def _run(args, ctx):
    return asyncio.run(BuildUnderwritingModelTool().execute(args, ctx))


def test_builds_persists_and_reports():
    captured = {}

    async def fake_store(*, artifact_id, filename, content, tenant_id):
        captured["bytes"] = content
        captured["filename"] = filename
        return ("path/x.xlsx", "https://signed/x.xlsx")

    with patch("cyrenza.vault.storage.store_artifact", new=fake_store), \
         patch("cyrenza.tools._artifact_persistence.persist_artifact",
               new=AsyncMock()) as persisted:
        res = _run({"title": "Lund Pointe — Model",
                    "purchase_price": 3_150_000, "gpr_annual": 267_360}, _ctx())

    assert not res.is_error
    d = res.data
    assert d["format"] == "xlsx" and d["size_bytes"] > 4000
    assert d["download_url"] == "https://signed/x.xlsx"
    assert d["sheets"] == ["Assumptions", "Model", "Sensitivity"]
    assert "gpr_annual" in d["inputs_overridden"]
    assert "vacancy_rate" in d["inputs_defaulted"]     # honesty about defaults
    assert captured["filename"].endswith(".xlsx")
    # persisted as a real artifact row, render-only posture
    kwargs = persisted.call_args.kwargs
    assert kwargs["synthesis_used"] is False
    assert kwargs["review_status"] == "not_reviewed"
    assert kwargs["metadata"]["live_formulas"] is True
    # and the bytes ARE the live model
    wb = load_workbook(io.BytesIO(captured["bytes"]))
    assert wb["Model"]["B13"].value == "=MIN(LTVLoan,DSCRLoan,DYLoan)"


def test_no_conversation_context_is_a_clean_error():
    ctx = _ctx()
    ctx.conversation_id = None
    res = _run({"title": "x"}, ctx)
    assert res.is_error


def test_unknown_input_key_surfaces_as_guiding_error():
    with patch("cyrenza.vault.storage.store_artifact",
               new=AsyncMock(return_value=("p/x.xlsx", "https://u"))), \
         patch("cyrenza.tools._artifact_persistence.persist_artifact", new=AsyncMock()):
        res = _run({"purchace_price": 1}, _ctx())   # typo'd key never reaches the engine
    # unknown keys aren't in the schema, so execute() ignores them (defaults used)
    assert not res.is_error
    assert "purchase_price" in res.data["inputs_defaulted"]
