"""Phase G8 — workflow-promotion endpoint + inference tests.

Two layers:

1. **Pure inference helpers** — exercise
   ``cyrenza.workflows.promote_to_catalog`` against synthetic inputs
   so we can validate the procedure-drafting and deliverable-type
   inference logic without booting the app.

2. **Endpoint integration** — drive the admin endpoint via the test
   client (in-memory SQLite + seeded test tenant). Verifies admin
   auth gate, 404 / 422 paths, and the YAML output's structural
   integrity (re-parses through PyYAML; key fields land in the
   right places).
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
import yaml

from cyrenza.workflows.promote_to_catalog import (
    PromotionInputs,
    draft_procedure_from_tool_calls,
    infer_deliverable_type,
    infer_required_inputs_from_attachments,
    infer_vertical,
)
from tests.conftest import auth_headers


# ---------------------------------------------------------------------------
# Pure inference tests (no DB / app)
# ---------------------------------------------------------------------------


class TestProcedureDrafting:
    def test_empty_tool_calls_returns_empty_procedure(self):
        assert draft_procedure_from_tool_calls(None) == ""
        assert draft_procedure_from_tool_calls([]) == ""

    def test_single_tool_call_produces_one_step(self):
        tool_calls = [{"name": "document_extract", "input": {"file_id": "vf-1"}}]
        out = draft_procedure_from_tool_calls(tool_calls)
        assert "1. Run document_extract" in out
        assert "vf-1" in out  # input value made it into the prose

    def test_multiple_tool_calls_renumber_after_dedupe(self):
        tool_calls = [
            {"name": "document_extract", "input": {"file_id": "vf-1"}},
            {"name": "document_extract", "input": {"file_id": "vf-1"}},  # dupe
            {"name": "firm_knowledge_check", "input": {"q": "playbook"}},
            {"name": "create_artifact", "input": {"format": "docx"}},
        ]
        out = draft_procedure_from_tool_calls(tool_calls)
        # Dupe collapsed → 3 numbered steps
        assert "1. Run document_extract" in out
        assert "2. Run firm_knowledge_check" in out
        assert "3. Run create_artifact" in out
        # No "4." since dedupe collapsed the duplicate
        assert "4. Run" not in out

    def test_long_tool_args_get_truncated_in_prose(self):
        long_text = "a" * 200
        tool_calls = [{"name": "vault_search", "input": {"query": long_text}}]
        out = draft_procedure_from_tool_calls(tool_calls)
        assert "…" in out  # truncation marker
        # Original 200-char string should not appear in full
        assert long_text not in out

    def test_malformed_tool_call_ignored(self):
        # Non-dict items, missing name, etc. — must not crash
        tool_calls = [
            "not a dict",
            {"input": {"x": 1}},  # missing name → defaults to unknown_tool
            {"name": "create_artifact", "input": None},
        ]
        out = draft_procedure_from_tool_calls(tool_calls)
        # The non-dict is skipped; the missing-name becomes unknown_tool;
        # the create_artifact lands.
        assert "unknown_tool" in out or "create_artifact" in out


class TestDeliverableTypeInference:
    def test_no_artifact_returns_none(self):
        assert infer_deliverable_type(None) is None

    def test_docx_maps_to_memo(self):
        from unittest.mock import MagicMock
        a = MagicMock(format="docx")
        assert infer_deliverable_type(a) == "memo"

    def test_xlsx_maps_to_extraction(self):
        from unittest.mock import MagicMock
        a = MagicMock(format="xlsx")
        assert infer_deliverable_type(a) == "extraction"

    def test_unknown_format_returns_none(self):
        from unittest.mock import MagicMock
        a = MagicMock(format="weird_format")
        assert infer_deliverable_type(a) is None


class TestVerticalInference:
    def test_known_industry_maps_to_vertical(self):
        assert infer_vertical("legal") == "legal"
        assert infer_vertical("commercial_real_estate") == "commercial_real_estate"

    def test_unknown_industry_returns_none(self):
        assert infer_vertical(None) is None
        assert infer_vertical("not_a_real_vertical") is None


class TestRequiredInputsFromAttachments:
    def test_empty_attachments(self):
        assert infer_required_inputs_from_attachments(None) == []
        assert infer_required_inputs_from_attachments({}) == []

    def test_vault_files_become_required_inputs(self):
        atts = {"vault_file_ids": ["vf-1", "vf-2", "vf-3"]}
        out = infer_required_inputs_from_attachments(atts)
        assert len(out) == 3
        assert all(ri["type"] == "vault_file" for ri in out)
        assert all(ri["required"] for ri in out)
        # Generated ids are sequential
        assert [ri["id"] for ri in out] == [
            "input_file_1", "input_file_2", "input_file_3",
        ]

    def test_vault_folders_become_required_inputs(self):
        atts = {"vault_folder_ids": ["vd-1"]}
        out = infer_required_inputs_from_attachments(atts)
        assert len(out) == 1
        assert out[0]["type"] == "vault_folder"

    def test_inline_files_use_filename_as_label(self):
        atts = {
            "inline_files": [
                {"filename": "contract.pdf", "content_type": "application/pdf"},
            ],
        }
        out = infer_required_inputs_from_attachments(atts)
        assert len(out) == 1
        assert out[0]["label"] == "contract.pdf"


# ---------------------------------------------------------------------------
# Endpoint integration tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestPromoteFromMessageEndpoint:
    async def _seed_test_message(
        self, test_client, *, role: str = "assistant",
        tool_calls: list[dict] | None = None,
        attachments: dict | None = None,
        agent_id: str = "test-analyst",
    ) -> str:
        """Insert a (user, assistant) pair into the test DB and return
        the assistant message id."""
        from cyrenza import db as _db_module
        from cyrenza.models import (
            ConversationRow,
            MessageRow,
        )

        async for session in _db_module.get_session():
            conv_id = "conv-promote-test"
            user_msg_id = "msg-user-1"
            asst_msg_id = "msg-asst-1"

            existing = await session.get(ConversationRow, conv_id)
            if existing is None:
                session.add(ConversationRow(
                    id=conv_id,
                    tenant_id="test-tenant-456",
                    user_id="test-user-123",
                    workspace_id="test-ws-001",
                    title="Promote test conversation",
                    agent_id=agent_id,
                ))
                await session.flush()

            existing_user = await session.get(MessageRow, user_msg_id)
            if existing_user is None:
                session.add(MessageRow(
                    id=user_msg_id,
                    conversation_id=conv_id,
                    tenant_id="test-tenant-456",
                    role="user",
                    content="Review this NDA against our playbook.",
                    sequence=0,
                    attachments=attachments or {},
                ))
                await session.flush()

            existing_asst = await session.get(MessageRow, asst_msg_id)
            if existing_asst is None:
                session.add(MessageRow(
                    id=asst_msg_id,
                    conversation_id=conv_id,
                    tenant_id="test-tenant-456",
                    role=role,
                    content="Here is the markup with annotations and rationale.",
                    sequence=1,
                    agent_id=agent_id,
                    tool_calls=tool_calls,
                    model="claude-sonnet-4-6",
                ))
                await session.flush()

            await session.commit()
            break

        return asst_msg_id

    async def test_promote_returns_yaml(self, test_client):
        msg_id = await self._seed_test_message(
            test_client,
            tool_calls=[
                {"name": "document_extract", "input": {"file_id": "vf-1"}},
                {"name": "firm_knowledge_check", "input": {"q": "nda playbook"}},
                {"name": "create_artifact", "input": {"format": "docx"}},
            ],
            attachments={"vault_file_ids": ["vf-1"]},
        )

        body = {
            "workflow_id": "legal.test.draft-markup-test",
            "name": "Test Promotion Workflow",
            "description": (
                "A test workflow promoted from a chat message. The description "
                "must be at least 200 characters long to satisfy the catalog "
                "quality lint that runs on every PR. This test description has "
                "enough length to pass."
            ),
            "practice_area": "test_practice",
            "deliverable_type": "markup_document",
            "jurisdictions": ["us"],
        }
        r = await test_client.post(
            f"/v1/admin/workflows/promote-from-message/{msg_id}",
            json=body, headers=auth_headers(role="admin"),
        )
        assert r.status_code == 200, r.text
        payload = r.json()
        assert "yaml_text" in payload
        assert "inference" in payload
        assert "suggested_filepath" in payload

        # The YAML must round-trip through PyYAML cleanly.
        candidate = yaml.safe_load(payload["yaml_text"])
        assert candidate["workflow_id"] == "legal.test.draft-markup-test"
        assert candidate["name"] == "Test Promotion Workflow"
        assert candidate["catalog"]["practice_area"] == "test_practice"
        assert candidate["catalog"]["deliverable_type"] == "markup_document"
        # Procedure inferred from tool_calls
        assert "document_extract" in candidate["spec"]["procedure"]
        assert "firm_knowledge_check" in candidate["spec"]["procedure"]
        # Required inputs inferred from vault attachments
        assert len(candidate["catalog"]["required_inputs"]) == 1
        assert candidate["catalog"]["required_inputs"][0]["type"] == "vault_file"

        # Inference summary
        inference = payload["inference"]
        assert inference["agent_id"] == "test-analyst"
        assert inference["procedure_text_chars"] > 0
        assert inference["vault_file_count"] == 1

    async def test_promote_404_on_unknown_message(self, test_client):
        body = {
            "workflow_id": "legal.test.does-not-matter",
            "name": "x",
            "description": "x" * 200,
            "practice_area": "test_practice",
            "deliverable_type": "memo",
        }
        r = await test_client.post(
            "/v1/admin/workflows/promote-from-message/msg-does-not-exist",
            json=body, headers=auth_headers(role="admin"),
        )
        assert r.status_code == 404

    async def test_promote_403_when_not_admin(self, test_client):
        msg_id = await self._seed_test_message(test_client, tool_calls=[])
        body = {
            "workflow_id": "legal.test.again",
            "name": "x",
            "description": "x" * 200,
            "practice_area": "test_practice",
            "deliverable_type": "memo",
        }
        r = await test_client.post(
            f"/v1/admin/workflows/promote-from-message/{msg_id}",
            json=body, headers=auth_headers(role="user"),
        )
        assert r.status_code == 403

    async def test_promote_422_on_thin_description(self, test_client):
        msg_id = await self._seed_test_message(test_client, tool_calls=[])
        body = {
            "workflow_id": "legal.test.thin-desc",
            "name": "x",
            "description": "too short",  # < 200 chars
            "practice_area": "test_practice",
            "deliverable_type": "memo",
        }
        r = await test_client.post(
            f"/v1/admin/workflows/promote-from-message/{msg_id}",
            json=body, headers=auth_headers(role="admin"),
        )
        assert r.status_code == 422

    async def test_promote_422_on_invalid_workflow_id(self, test_client):
        msg_id = await self._seed_test_message(test_client, tool_calls=[])
        body = {
            "workflow_id": "InvalidCapsAndSpaces",  # rejected by pattern
            "name": "x",
            "description": "x" * 200,
            "practice_area": "test_practice",
            "deliverable_type": "memo",
        }
        r = await test_client.post(
            f"/v1/admin/workflows/promote-from-message/{msg_id}",
            json=body, headers=auth_headers(role="admin"),
        )
        assert r.status_code == 422

    async def test_promote_warnings_surface_for_empty_tool_calls(
        self, test_client,
    ):
        msg_id = await self._seed_test_message(
            test_client, tool_calls=None, attachments=None,
        )
        body = {
            "workflow_id": "legal.test.empty-procedure",
            "name": "Empty Procedure Test",
            "description": "x" * 200,
            "practice_area": "test_practice",
            "deliverable_type": "memo",
        }
        r = await test_client.post(
            f"/v1/admin/workflows/promote-from-message/{msg_id}",
            json=body, headers=auth_headers(role="admin"),
        )
        assert r.status_code == 200
        payload = r.json()
        warnings = payload["inference"]["warnings"]
        # Both warnings should fire: empty procedure + no attachments.
        assert any("tool_calls" in w for w in warnings)
        assert any("attachments" in w for w in warnings)
