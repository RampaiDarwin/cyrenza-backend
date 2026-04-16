"""
End-to-end tests for the Workflows API.

Workflows are saved, parameterized procedures users can re-run. Slice 1+2
covers save-from-conversation, the four knowledge slots in the spec, and
the run path. This file tests Slice 1 (save-from-conversation) directly;
the run + list + detail + patch + history endpoints are added in Commit D.

Tests use the in-memory `test_client` fixture from conftest.py which seeds
a test tenant + user + workspace + JWT auth.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from tests.conftest import auth_headers


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _seed_conversation_with_messages(
    test_client,
    *,
    conversation_id: str = "conv-test-001",
    user_message: str = "Review this NDA for unusual termination clauses",
    assistant_message: str = "## NDA Review\n\nThe termination clause in section 8.2 is unusual...",
    agent_id: str = "test-analyst",
    user_attachments: dict | None = None,
    add_execution_plan: bool = False,
    workspace_id: str = "test-ws-001",
    tenant_id: str = "test-tenant-456",
    user_id: str = "test-user-123",
):
    """Seed a conversation directly into the test DB so save-from-conversation
    has something to read. Mirrors what the chat pipeline would persist."""
    from cyrenza.models import (
        ConversationRow,
        MessageRow,
        ExecutionPlanRow,
    )
    # Reach into the test_client's app state to get the session factory.
    # The test_client fixture overrides get_session via dependency_overrides
    # AND patches the module-level db.get_session, so we use the latter.
    from cyrenza import db as _db_module

    async for session in _db_module.get_session():
        conv = ConversationRow(
            id=conversation_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            user_id=user_id,
            agent_id=agent_id,
            title=user_message[:200],
            message_count=2,
            total_tokens=500,
        )
        session.add(conv)
        await session.flush()

        user_msg = MessageRow(
            id=f"{conversation_id}-msg-user",
            conversation_id=conversation_id,
            tenant_id=tenant_id,
            role="user",
            content=user_message,
            sequence=0,
            attachments=user_attachments or {},
        )
        session.add(user_msg)

        asst_msg = MessageRow(
            id=f"{conversation_id}-msg-asst",
            conversation_id=conversation_id,
            tenant_id=tenant_id,
            role="assistant",
            content=assistant_message,
            agent_id=agent_id,
            model="claude-sonnet-4-6",
            sequence=1,
            token_count=300,
        )
        session.add(asst_msg)

        if add_execution_plan:
            plan = ExecutionPlanRow(
                id=f"{conversation_id}-exec",
                tenant_id=tenant_id,
                conversation_id=conversation_id,
                agent_id=agent_id,
                request_text=user_message,
                complexity_score=0.65,
                phases_json=[
                    {
                        "phase_id": "p0_gather",
                        "phase_type": "gather",
                        "description": "Read the NDA",
                        "tools_needed": ["vault_fetch"],
                        "success_criteria": "NDA loaded",
                        "depends_on": [],
                    },
                    {
                        "phase_id": "p1_analyze",
                        "phase_type": "analyze",
                        "description": "Apply 9-dim risk framework",
                        "tools_needed": [],
                        "success_criteria": "All dimensions scored",
                        "depends_on": ["p0_gather"],
                    },
                ],
                status="completed",
            )
            session.add(plan)

        await session.commit()
        return user_msg.id, asst_msg.id


# ---------------------------------------------------------------------------
# Tests — POST /v1/workflows/save-from-conversation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestSaveFromConversation:
    """Slice 1 — the only authoring path for Slice 1+2."""

    async def test_save_from_conversation_basic(self, test_client):
        """Happy path: a successful conversation becomes a workflow with revision 1."""
        await _seed_conversation_with_messages(test_client)

        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={
                "conversation_id": "conv-test-001",
                "name": "NDA Review",
                "description": "Standard NDA review using the firm's framework",
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()

        assert body["name"] == "NDA Review"
        assert body["description"] == "Standard NDA review using the firm's framework"
        assert body["status"] == "active"
        assert body["workspace_id"] == "test-ws-001"
        assert body["source_conversation_id"] == "conv-test-001"
        assert body["current_revision_id"] is not None

        rev = body["current_revision"]
        assert rev["revision_number"] == 1
        assert rev["change_note"] == "Saved from conversation"

        spec = rev["spec"]
        assert spec["agent_id"] == "test-analyst"
        assert spec["intent"] == "Review this NDA for unusual termination clauses"
        assert spec["model_override"] == "claude-sonnet-4-6"

        # First golden example auto-populated from the conversation
        assert len(spec["golden_examples"]) == 1
        assert spec["golden_examples"][0]["input"] == "Review this NDA for unusual termination clauses"
        assert "## NDA Review" in spec["golden_examples"][0]["output"]

        # Other knowledge slots start empty
        assert spec["reference_document_ids"] == []
        assert spec["house_rules"] == ""
        assert spec["output_template_id"] is None

        # No orchestration plan was attached → execution_phases is None
        assert spec["execution_phases"] is None

    async def test_save_includes_execution_phases_if_orchestration_ran(self, test_client):
        """If the source conversation used orchestration, the frozen phases land in the spec."""
        await _seed_conversation_with_messages(
            test_client,
            conversation_id="conv-orch-001",
            add_execution_plan=True,
        )

        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={
                "conversation_id": "conv-orch-001",
                "name": "Orchestrated NDA Review",
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 201, resp.text
        spec = resp.json()["current_revision"]["spec"]

        assert spec["execution_phases"] is not None
        assert len(spec["execution_phases"]) == 2
        assert spec["execution_phases"][0]["phase_id"] == "p0_gather"
        assert spec["execution_phases"][1]["phase_id"] == "p1_analyze"
        assert spec["complexity_score"] == 0.65

    async def test_save_extracts_vault_attachments_into_input_shape(self, test_client):
        """Vault file IDs from the source user message land in input_shape."""
        await _seed_conversation_with_messages(
            test_client,
            conversation_id="conv-with-files",
            user_attachments={
                "vault_file_ids": ["file-nda-001", "file-nda-002"],
                "vault_folder_ids": ["folder-pending-contracts"],
                "inline_files": [
                    {"filename": "extra.pdf", "content_type": "application/pdf"},
                ],
            },
        )

        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={
                "conversation_id": "conv-with-files",
                "name": "NDA Review With Files",
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 201
        input_shape = resp.json()["current_revision"]["spec"]["input_shape"]

        assert input_shape["vault_file_ids"] == ["file-nda-001", "file-nda-002"]
        assert input_shape["vault_folder_ids"] == ["folder-pending-contracts"]
        assert len(input_shape["inline_files_meta"]) == 1
        assert input_shape["inline_files_meta"][0]["filename"] == "extra.pdf"

    async def test_save_auto_populates_first_golden_example(self, test_client):
        """The first golden example always equals the (user, assistant) pair from source."""
        await _seed_conversation_with_messages(
            test_client,
            conversation_id="conv-golden",
            user_message="Specific user prompt",
            assistant_message="Specific assistant output",
        )

        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={"conversation_id": "conv-golden", "name": "Golden Test"},
            headers=auth_headers(),
        )
        assert resp.status_code == 201
        examples = resp.json()["current_revision"]["spec"]["golden_examples"]
        assert len(examples) == 1
        assert examples[0]["input"] == "Specific user prompt"
        assert examples[0]["output"] == "Specific assistant output"

    async def test_save_creates_revision_1(self, test_client):
        """The first revision must be revision_number=1, not 0."""
        await _seed_conversation_with_messages(test_client, conversation_id="conv-rev1")
        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={"conversation_id": "conv-rev1", "name": "Rev Test"},
            headers=auth_headers(),
        )
        assert resp.status_code == 201
        assert resp.json()["current_revision"]["revision_number"] == 1

    async def test_save_rejects_other_tenant_conversation(self, test_client):
        """A user can't save from a conversation in a different tenant.
        Returns 404 (don't leak existence)."""
        await _seed_conversation_with_messages(
            test_client,
            conversation_id="conv-other",
            tenant_id="other-tenant",
        )
        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={"conversation_id": "conv-other", "name": "Stolen Workflow"},
            headers=auth_headers(),  # default test-tenant-456
        )
        assert resp.status_code == 404

    async def test_save_rejects_nonexistent_conversation(self, test_client):
        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={"conversation_id": "conv-does-not-exist", "name": "Ghost"},
            headers=auth_headers(),
        )
        assert resp.status_code == 404

    async def test_save_rejects_conversation_with_only_user_message(self, test_client):
        """A conversation with no assistant turn can't become a workflow."""
        from cyrenza.models import ConversationRow, MessageRow
        from cyrenza import db as _db_module

        async for session in _db_module.get_session():
            conv = ConversationRow(
                id="conv-no-asst",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                agent_id="test-analyst",
                title="Half conversation",
            )
            session.add(conv)
            session.add(MessageRow(
                id="conv-no-asst-msg-user",
                conversation_id="conv-no-asst",
                tenant_id="test-tenant-456",
                role="user",
                content="Hello",
                sequence=0,
            ))
            await session.commit()
            break

        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={"conversation_id": "conv-no-asst", "name": "Bad"},
            headers=auth_headers(),
        )
        assert resp.status_code == 422
        assert "no completed assistant turn" in resp.json()["detail"].lower()

    async def test_save_target_message_id_picks_specific_turn(self, test_client):
        """If message_id is provided, save uses that specific assistant message."""
        # Seed a conversation with two assistant turns
        from cyrenza.models import ConversationRow, MessageRow
        from cyrenza import db as _db_module

        async for session in _db_module.get_session():
            conv = ConversationRow(
                id="conv-multi",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                agent_id="test-analyst",
                title="Multi-turn",
            )
            session.add(conv)
            for i, (role, content) in enumerate([
                ("user", "First question"),
                ("assistant", "First answer"),
                ("user", "Second question"),
                ("assistant", "Second answer"),
            ]):
                session.add(MessageRow(
                    id=f"conv-multi-msg-{i}",
                    conversation_id="conv-multi",
                    tenant_id="test-tenant-456",
                    role=role,
                    content=content,
                    sequence=i,
                    agent_id="test-analyst" if role == "assistant" else None,
                ))
            await session.commit()
            break

        # Save targeting the FIRST assistant message
        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={
                "conversation_id": "conv-multi",
                "message_id": "conv-multi-msg-1",
                "name": "First Turn Workflow",
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 201
        spec = resp.json()["current_revision"]["spec"]
        assert spec["intent"] == "First question"
        assert spec["golden_examples"][0]["output"] == "First answer"

    async def test_save_rejects_user_message_as_target(self, test_client):
        """target_message_id pointing at a user message is rejected."""
        await _seed_conversation_with_messages(
            test_client, conversation_id="conv-bad-target",
        )
        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={
                "conversation_id": "conv-bad-target",
                "message_id": "conv-bad-target-msg-user",  # the user message id
                "name": "Bad Target",
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 422
        assert "not an assistant" in resp.json()["detail"].lower()

    async def test_save_persists_workflow_and_revision_to_db(self, test_client):
        """After save, querying the DB shows both the workflow and its revision 1."""
        await _seed_conversation_with_messages(
            test_client, conversation_id="conv-persist",
        )
        resp = await test_client.post(
            "/v1/workflows/save-from-conversation",
            json={"conversation_id": "conv-persist", "name": "Persisted"},
            headers=auth_headers(),
        )
        assert resp.status_code == 201
        wf_id = resp.json()["workflow_id"]
        rev_id = resp.json()["current_revision_id"]

        from cyrenza.models import WorkflowRow, WorkflowRevisionRow
        from cyrenza import db as _db_module
        from sqlalchemy import select

        async for session in _db_module.get_session():
            wf = await session.get(WorkflowRow, wf_id)
            assert wf is not None
            assert wf.tenant_id == "test-tenant-456"
            assert wf.workspace_id == "test-ws-001"
            assert wf.created_by == "test-user-123"
            assert wf.current_revision_id == rev_id
            assert wf.run_count == 0
            assert wf.last_run_at is None

            rev = await session.get(WorkflowRevisionRow, rev_id)
            assert rev is not None
            assert rev.workflow_id == wf_id
            assert rev.revision_number == 1
            assert rev.spec["agent_id"] == "test-analyst"
            assert len(rev.spec["golden_examples"]) == 1
            break


# ---------------------------------------------------------------------------
# Helpers — create a workflow via save endpoint then return its id
# ---------------------------------------------------------------------------


async def _save_simple_workflow(
    test_client, *, conversation_id: str = "conv-helper", name: str = "Helper",
) -> str:
    """Convenience helper used by the list/detail/patch/run tests."""
    await _seed_conversation_with_messages(
        test_client, conversation_id=conversation_id,
    )
    resp = await test_client.post(
        "/v1/workflows/save-from-conversation",
        json={"conversation_id": conversation_id, "name": name},
        headers=auth_headers(),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["workflow_id"]


# ---------------------------------------------------------------------------
# Tests — GET /v1/workflows (list)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestListWorkflows:

    async def test_list_returns_active_workflows(self, test_client):
        wf1 = await _save_simple_workflow(
            test_client, conversation_id="conv-l1", name="Workflow A",
        )
        wf2 = await _save_simple_workflow(
            test_client, conversation_id="conv-l2", name="Workflow B",
        )
        resp = await test_client.get("/v1/workflows", headers=auth_headers())
        assert resp.status_code == 200
        ids = {w["workflow_id"] for w in resp.json()["workflows"]}
        assert wf1 in ids
        assert wf2 in ids

    async def test_list_filters_by_workspace(self, test_client):
        await _save_simple_workflow(
            test_client, conversation_id="conv-ws", name="Test WS",
        )
        # Query a non-existent workspace -> empty
        resp = await test_client.get(
            "/v1/workflows?workspace_id=other-ws",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["workflows"] == []

    async def test_list_excludes_archived_by_default(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-arch", name="To Archive",
        )
        # Archive
        del_resp = await test_client.delete(
            f"/v1/workflows/{wf}", headers=auth_headers(),
        )
        assert del_resp.status_code == 204
        # List default (active only)
        resp = await test_client.get("/v1/workflows", headers=auth_headers())
        ids = {w["workflow_id"] for w in resp.json()["workflows"]}
        assert wf not in ids
        # List with status=archived shows it
        resp2 = await test_client.get(
            "/v1/workflows?status=archived", headers=auth_headers(),
        )
        ids2 = {w["workflow_id"] for w in resp2.json()["workflows"]}
        assert wf in ids2

    async def test_list_tenant_isolated(self, test_client):
        await _save_simple_workflow(
            test_client, conversation_id="conv-iso", name="Mine",
        )
        resp = await test_client.get(
            "/v1/workflows",
            headers=auth_headers(tenant_id="some-other-tenant"),
        )
        assert resp.status_code == 200
        assert resp.json()["workflows"] == []


# ---------------------------------------------------------------------------
# Tests — GET /v1/workflows/{id} (detail)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestWorkflowDetail:

    async def test_detail_returns_current_revision_spec(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-detail", name="Detail Test",
        )
        resp = await test_client.get(
            f"/v1/workflows/{wf}", headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["workflow_id"] == wf
        assert body["name"] == "Detail Test"
        assert body["current_revision"]["revision_number"] == 1
        assert body["current_revision"]["spec"]["agent_id"] == "test-analyst"
        assert body["recent_runs"] == []  # no runs yet

    async def test_detail_404_for_other_tenant(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-iso2", name="Mine",
        )
        resp = await test_client.get(
            f"/v1/workflows/{wf}",
            headers=auth_headers(tenant_id="other-tenant"),
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — PATCH /v1/workflows/{id}
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestPatchWorkflow:

    async def test_patch_metadata_does_not_create_new_revision(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-meta", name="Old Name",
        )
        resp = await test_client.patch(
            f"/v1/workflows/{wf}",
            json={"name": "New Name", "description": "New desc"},
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "New Name"
        # Still revision 1
        assert resp.json()["current_revision"]["revision_number"] == 1

    async def test_patch_spec_creates_new_revision(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-spec-edit", name="Spec Edit",
        )
        resp = await test_client.patch(
            f"/v1/workflows/{wf}",
            json={
                "spec_updates": {
                    "house_rules": "Always be brief.",
                },
                "change_note": "Added house rule",
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["current_revision"]["revision_number"] == 2
        assert body["current_revision"]["spec"]["house_rules"] == "Always be brief."
        assert body["current_revision"]["change_note"] == "Added house rule"

    async def test_patch_intent_creates_new_revision(self, test_client):
        """Editing the default prompt (intent) creates a new revision."""
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-intent-edit", name="Intent Edit",
        )
        resp = await test_client.patch(
            f"/v1/workflows/{wf}",
            json={
                "spec_updates": {"intent": "Analyze this lease agreement instead"},
                "change_note": "Changed default prompt",
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["current_revision"]["revision_number"] == 2
        assert body["current_revision"]["spec"]["intent"] == "Analyze this lease agreement instead"

    async def test_patch_model_override(self, test_client):
        """Patching model_override updates the pinned model in the spec."""
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-model-edit", name="Model Edit",
        )
        resp = await test_client.patch(
            f"/v1/workflows/{wf}",
            json={
                "spec_updates": {"model_override": "claude-opus-4-6"},
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["current_revision"]["spec"]["model_override"] == "claude-opus-4-6"
        assert resp.json()["current_revision"]["revision_number"] == 2

    async def test_patch_add_golden_example(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-golden-add", name="Golden",
        )
        resp = await test_client.patch(
            f"/v1/workflows/{wf}",
            json={
                "spec_updates": {
                    "golden_examples_add": [
                        {"input": "extra question", "output": "extra answer"},
                    ],
                },
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        examples = resp.json()["current_revision"]["spec"]["golden_examples"]
        assert len(examples) == 2  # original + added
        assert examples[1]["input"] == "extra question"

    async def test_patch_remove_golden_example_by_index(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-golden-rm", name="Remove",
        )
        # Add one, then remove the original
        await test_client.patch(
            f"/v1/workflows/{wf}",
            json={
                "spec_updates": {
                    "golden_examples_add": [
                        {"input": "second", "output": "second-out"},
                    ],
                },
            },
            headers=auth_headers(),
        )
        # Now remove index 0
        resp = await test_client.patch(
            f"/v1/workflows/{wf}",
            json={
                "spec_updates": {
                    "golden_examples_remove_indices": [0],
                },
            },
            headers=auth_headers(),
        )
        examples = resp.json()["current_revision"]["spec"]["golden_examples"]
        assert len(examples) == 1
        assert examples[0]["input"] == "second"

    async def test_patch_rejects_template_from_other_tenant(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-bad-tpl", name="Bad Template",
        )
        # Seed a template belonging to a DIFFERENT tenant
        from cyrenza.models import ArtifactTemplateRow
        from cyrenza import db as _db_module

        async for session in _db_module.get_session():
            session.add(ArtifactTemplateRow(
                id="tpl-cross-tenant",
                tenant_id="other-tenant",
                name="Stolen",
                format="docx",
                template_config={"header_text": "ACME"},
                created_by="other-user",
            ))
            await session.commit()
            break

        resp = await test_client.patch(
            f"/v1/workflows/{wf}",
            json={
                "spec_updates": {"output_template_id": "tpl-cross-tenant"},
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 422
        assert "not found in this tenant" in resp.json()["detail"].lower()

    async def test_patch_rejects_reference_doc_from_other_tenant(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-bad-ref", name="Bad Ref",
        )
        resp = await test_client.patch(
            f"/v1/workflows/{wf}",
            json={
                "spec_updates": {
                    "reference_document_ids": ["nonexistent-file"],
                },
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Tests — DELETE /v1/workflows/{id}
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestArchiveWorkflow:

    async def test_archive_sets_status(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-arch1", name="To Archive",
        )
        resp = await test_client.delete(
            f"/v1/workflows/{wf}", headers=auth_headers(),
        )
        assert resp.status_code == 204

        # Verify in DB
        from cyrenza.models import WorkflowRow
        from cyrenza import db as _db_module
        async for session in _db_module.get_session():
            row = await session.get(WorkflowRow, wf)
            assert row.status == "archived"
            break

    async def test_archive_404_for_other_tenant(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-arch-iso", name="Iso",
        )
        resp = await test_client.delete(
            f"/v1/workflows/{wf}",
            headers=auth_headers(tenant_id="other-tenant"),
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — POST /v1/workflows/{id}/run
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestRunWorkflow:
    """End-to-end run tests. We mock run_pipeline_sync so we don't make
    real LLM calls, but verify the synthetic ChatRequest is constructed
    correctly and the WorkflowRunRow is updated with the right fields."""

    async def test_run_archived_workflow_rejected(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-arch-run", name="Archived",
        )
        await test_client.delete(f"/v1/workflows/{wf}", headers=auth_headers())
        resp = await test_client.post(
            f"/v1/workflows/{wf}/run",
            json={},
            headers=auth_headers(),
        )
        assert resp.status_code == 409
        assert "archived" in resp.json()["detail"].lower()

    async def test_run_missing_agent_returns_424(self, test_client):
        """If the workflow's pinned agent isn't in the registry, return 424."""
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-no-agent", name="No Agent",
        )
        # Mutate the spec to point at a non-existent agent
        from cyrenza.models import WorkflowRevisionRow, WorkflowRow
        from cyrenza import db as _db_module
        async for session in _db_module.get_session():
            wf_row = await session.get(WorkflowRow, wf)
            rev = await session.get(
                WorkflowRevisionRow, wf_row.current_revision_id,
            )
            spec = dict(rev.spec)
            spec["agent_id"] = "nonexistent-agent-id"
            rev.spec = spec
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(rev, "spec")
            await session.commit()
            break

        resp = await test_client.post(
            f"/v1/workflows/{wf}/run",
            json={},
            headers=auth_headers(),
        )
        assert resp.status_code == 424
        assert "unavailable" in resp.json()["detail"].lower()

    async def test_run_creates_workflow_run_row(self, test_client):
        """A successful run mocks run_pipeline_sync and verifies the
        WorkflowRunRow is created with the right linkage."""
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-run", name="Real Run",
        )

        # Mock the pipeline so we don't hit a real LLM
        from cyrenza.models import ChatResponse, UsageInfo
        from cyrenza.pipeline import stream as stream_mod
        from unittest.mock import AsyncMock

        async def _fake_pipeline_sync(request, auth, registry, db, redis):
            return ChatResponse(
                conversation_id="conv-run-result",
                message_id="msg-run-result",
                agent_id=request.agent_id,
                content="Mocked response from workflow run",
                usage=UsageInfo(input_tokens=100, output_tokens=200, total_tokens=300),
            )

        # Patch on the router module since that's where it's imported
        with patch(
            "cyrenza.routers.workflows.run_pipeline_sync",
            new=AsyncMock(side_effect=_fake_pipeline_sync),
        ):
            resp = await test_client.post(
                f"/v1/workflows/{wf}/run",
                json={"vault_file_ids": ["new-file-1"]},
                headers=auth_headers(),
            )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "completed"
        assert body["conversation_id"] == "conv-run-result"
        assert body["output_message_id"] == "msg-run-result"
        assert body["total_tokens"] == 300
        # cost_usd isn't carried on UsageInfo today; the run row defaults
        # to 0.0 and the billing path is the source of truth for cost.
        assert body["cost_usd"] == 0.0

        # Verify the WorkflowRunRow was persisted
        from cyrenza.models import WorkflowRunRow, WorkflowRow
        from cyrenza import db as _db_module
        async for session in _db_module.get_session():
            run = await session.get(WorkflowRunRow, body["run_id"])
            assert run is not None
            assert run.workflow_id == wf
            assert run.status == "completed"
            assert run.input_params["vault_file_ids"] == ["new-file-1"]

            # Workflow run_count should have incremented
            wf_row = await session.get(WorkflowRow, wf)
            assert wf_row.run_count == 1
            assert wf_row.last_run_at is not None
            break

    async def test_run_failed_pipeline_records_error(self, test_client):
        """If the pipeline raises, the run row reflects status=failed + error."""
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-fail-run", name="Fail Run",
        )

        from unittest.mock import AsyncMock

        async def _failing_pipeline(request, auth, registry, db, redis):
            raise RuntimeError("simulated LLM failure")

        with patch(
            "cyrenza.routers.workflows.run_pipeline_sync",
            new=AsyncMock(side_effect=_failing_pipeline),
        ):
            resp = await test_client.post(
                f"/v1/workflows/{wf}/run",
                json={},
                headers=auth_headers(),
            )
        assert resp.status_code == 200  # endpoint succeeded, run row reflects failure
        body = resp.json()
        assert body["status"] == "failed"
        assert "simulated" in (body["error"] or "")

    async def test_run_tenant_isolation(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-iso-run", name="Iso Run",
        )
        resp = await test_client.post(
            f"/v1/workflows/{wf}/run",
            json={},
            headers=auth_headers(tenant_id="other-tenant"),
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — GET /v1/workflows/{id}/runs (history)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestRunHistory:

    async def test_list_runs_empty_initially(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-runs-empty", name="Empty",
        )
        resp = await test_client.get(
            f"/v1/workflows/{wf}/runs", headers=auth_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["runs"] == []

    async def test_get_run_404_for_other_tenant(self, test_client):
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-run-iso2", name="Iso",
        )
        # Even fetching with wrong tenant should 404
        resp = await test_client.get(
            f"/v1/workflows/{wf}/runs/some-run-id",
            headers=auth_headers(tenant_id="other"),
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — POST /v1/workflows/{id}/runs/{run_id}/edits (output edit capture)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestOutputEditCapture:
    """Slice 4 data pipeline — record edits to workflow run outputs."""

    async def _create_run_with_output(self, test_client):
        """Helper: save a workflow, mock-run it, seed the output message,
        return (wf_id, run_id, msg_id)."""
        wf = await _save_simple_workflow(
            test_client, conversation_id="conv-edit-src", name="Edit Test",
        )
        from cyrenza.models import (
            ChatResponse, UsageInfo, ConversationRow, MessageRow,
        )
        from cyrenza import db as _db_module
        from unittest.mock import AsyncMock

        # Seed the conversation + message that the mock pipeline "creates"
        async for session in _db_module.get_session():
            session.add(ConversationRow(
                id="conv-edit-result",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                agent_id="test-analyst",
                title="Workflow run result",
            ))
            session.add(MessageRow(
                id="msg-edit-result",
                conversation_id="conv-edit-result",
                tenant_id="test-tenant-456",
                role="assistant",
                content="Original analysis output",
                sequence=0,
            ))
            await session.commit()
            break

        async def _fake(request, auth, registry, db, redis):
            return ChatResponse(
                conversation_id="conv-edit-result",
                message_id="msg-edit-result",
                agent_id=request.agent_id,
                content="Original analysis output",
                usage=UsageInfo(input_tokens=50, output_tokens=100, total_tokens=150),
            )

        with patch(
            "cyrenza.routers.workflows.run_pipeline_sync",
            new=AsyncMock(side_effect=_fake),
        ):
            resp = await test_client.post(
                f"/v1/workflows/{wf}/run",
                json={},
                headers=auth_headers(),
            )
        assert resp.status_code == 200
        body = resp.json()
        return wf, body["run_id"], "msg-edit-result"

    async def test_edit_records_diff_summary(self, test_client):
        wf, run_id, msg_id = await self._create_run_with_output(test_client)

        resp = await test_client.post(
            f"/v1/workflows/{wf}/runs/{run_id}/edits",
            json={
                "message_id": msg_id,
                "edited_content": "Revised analysis with more detail and corrections applied",
            },
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["edit_id"] is not None
        assert body["original_length"] == len("Original analysis output")
        assert body["edited_length"] == len("Revised analysis with more detail and corrections applied")
        assert body["diff_summary"]["net_change"] > 0

    async def test_edit_updates_message_content(self, test_client):
        wf, run_id, msg_id = await self._create_run_with_output(test_client)

        await test_client.post(
            f"/v1/workflows/{wf}/runs/{run_id}/edits",
            json={
                "message_id": msg_id,
                "edited_content": "The updated content",
            },
            headers=auth_headers(),
        )

        from cyrenza.models import MessageRow
        from cyrenza import db as _db_module
        async for session in _db_module.get_session():
            msg = await session.get(MessageRow, msg_id)
            assert msg.content == "The updated content"
            break

    async def test_edit_tenant_isolation(self, test_client):
        wf, run_id, msg_id = await self._create_run_with_output(test_client)

        resp = await test_client.post(
            f"/v1/workflows/{wf}/runs/{run_id}/edits",
            json={"message_id": msg_id, "edited_content": "hacked"},
            headers=auth_headers(tenant_id="other-tenant"),
        )
        assert resp.status_code == 404

    async def test_edit_rejects_wrong_conversation_message(self, test_client):
        """A message from a different conversation is rejected."""
        wf, run_id, _ = await self._create_run_with_output(test_client)

        # Seed a message in a DIFFERENT conversation
        from cyrenza.models import MessageRow
        from cyrenza import db as _db_module
        async for session in _db_module.get_session():
            session.add(MessageRow(
                id="msg-other-conv",
                conversation_id="conv-edit-src",  # the source conv, not the run conv
                tenant_id="test-tenant-456",
                role="assistant",
                content="Wrong conversation",
                sequence=0,
            ))
            await session.commit()
            break

        resp = await test_client.post(
            f"/v1/workflows/{wf}/runs/{run_id}/edits",
            json={"message_id": "msg-other-conv", "edited_content": "nope"},
            headers=auth_headers(),
        )
        assert resp.status_code == 422
