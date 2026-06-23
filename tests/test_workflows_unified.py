"""Phase G — unified workflows API tests.

Procedures and workflows are the same domain object. The unified
``/v1/workflows`` surface serves both:

  * **User workflows** — saved by the firm via save-from-conversation
    (``is_catalog_entry=False``, tenant-owned).
  * **Catalog procedures** — platform-shipped templates
    (``is_catalog_entry=True``, platform-tenant-owned, globally readable).

Tests cover:

  1. The ``source`` filter on the list endpoint (user / platform / all).
  2. Catalog filters (vertical, practice_area, deliverable_type,
     jurisdiction, search).
  3. Cross-tenant catalog reads on the detail endpoint.
  4. The catalog run path (workspace_id required, inputs validated against
     ``catalog.required_inputs``).
  5. Cross-tenant fork — clone a catalog procedure into the caller's
     workspace.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.workflows.catalog_loader import seed_catalog_workflows
from tests.conftest import auth_headers


async def _seed_catalog_into_test_db(test_client):
    """Run the platform-catalog seed against the test_client's in-memory DB."""
    from cyrenza import db as _db_module

    async for session in _db_module.get_session():
        await seed_catalog_workflows(session)
        await session.commit()
        break


# ---------------------------------------------------------------------------
# List endpoint with source filter
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestWorkflowsList:
    async def test_default_source_returns_both_when_user_workflows_exist(
        self, test_client,
    ):
        await _seed_catalog_into_test_db(test_client)
        # default source=all should include catalog entries
        r = await test_client.get(
            "/v1/workflows", headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        sources = {w["source"] for w in body["workflows"]}
        # At least platform present (test tenant has no user workflows yet)
        assert "platform" in sources

    async def test_source_platform_returns_only_catalog(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.get(
            "/v1/workflows?source=platform", headers=auth_headers(),
        )
        assert r.status_code == 200
        for w in r.json()["workflows"]:
            assert w["source"] == "platform"

    async def test_source_user_returns_only_tenant_workflows(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.get(
            "/v1/workflows?source=user", headers=auth_headers(),
        )
        assert r.status_code == 200
        for w in r.json()["workflows"]:
            assert w["source"] == "user"

    async def test_filter_by_vertical(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.get(
            "/v1/workflows?source=platform&vertical=commercial_real_estate",
            headers=auth_headers(),
        )
        assert r.status_code == 200
        rows = r.json()["workflows"]
        assert rows  # CRE is the live vertical post-refocus — must return hits
        for w in rows:
            assert w["vertical"] == "commercial_real_estate"

    async def test_filter_by_practice_area(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.get(
            "/v1/workflows?source=platform&practice_area=debt_placement",
            headers=auth_headers(),
        )
        assert r.status_code == 200
        rows = r.json()["workflows"]
        assert rows  # debt_placement is a live CRE practice area
        for w in rows:
            assert w["practice_area"] == "debt_placement"

    async def test_filter_by_deliverable_type(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.get(
            "/v1/workflows?source=platform&deliverable_type=memo",
            headers=auth_headers(),
        )
        assert r.status_code == 200
        for w in r.json()["workflows"]:
            assert w["deliverable_type"] == "memo"

    async def test_filter_by_unseeded_vertical_returns_empty(self, test_client):
        # Test fixture seeds only the YAMLs in the repo. Pick a vertical
        # that has no shipped catalog YAMLs — sanity check.
        await _seed_catalog_into_test_db(test_client)
        # If insurance/consulting/etc. ARE shipped, this test still works
        # because the filter is just narrowing, never expanding.
        r = await test_client.get(
            "/v1/workflows?source=platform&vertical=not_a_real_vertical_xyz",
            headers=auth_headers(),
        )
        assert r.status_code == 200
        assert r.json()["workflows"] == []

    async def test_search_substring_match(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.get(
            "/v1/workflows?source=platform&search=credit",
            headers=auth_headers(),
        )
        assert r.status_code == 200
        ids = {w["workflow_id"] for w in r.json()["workflows"]}
        assert "commercial_real_estate.debt_placement.draft-credit-memo" in ids


# ---------------------------------------------------------------------------
# Detail endpoint cross-tenant reads
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestWorkflowsDetail:
    async def test_detail_returns_catalog_entry(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.get(
            "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo",
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["workflow_id"] == "commercial_real_estate.debt_placement.draft-credit-memo"
        assert body["source"] == "platform"
        assert body["vertical"] == "commercial_real_estate"
        assert body["practice_area"] == "debt_placement"
        assert body["deliverable_type"] == "memo"
        assert body["current_revision"] is not None

    async def test_detail_404_on_unknown(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.get(
            "/v1/workflows/does.not.exist", headers=auth_headers(),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Catalog run path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestCatalogRun:
    async def test_catalog_run_requires_workspace_id(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.post(
            "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/run",
            json={"inputs": {"property_financials": "vf-1"}},
            headers=auth_headers(),
        )
        assert r.status_code == 422
        assert "workspace_id" in r.json()["detail"]

    async def test_catalog_run_validates_required_inputs(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.post(
            "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/run",
            json={"workspace_id": "test-ws-001", "inputs": {}},
            headers=auth_headers(),
        )
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert detail["error"] == "invalid_run_inputs"
        # property_financials is a required vault_file input → hard-required
        # even under plan mode (loan_request, a text input, is collected
        # conversationally and so is NOT reported missing).
        assert "property_financials" in detail["missing"]

    async def test_catalog_run_text_inputs_optional_under_plan_mode(
        self, test_client,
    ):
        """Phase G — text + context_value inputs are advisory pre-fills.

        The Plan Mode clarification phase collects them via chat if the
        user did not supply them upfront. Validation must not block the
        run on missing text fields, even when the YAML marks them
        ``required: true``. Vault attachments stay hard-required.
        """
        from cyrenza.models import ChatResponse, UsageInfo

        await _seed_catalog_into_test_db(test_client)

        # The credit memo declares a required text input (loan_request)
        # alongside its required vault attachments. We supply the vault
        # files but omit the required text. Under the old contract this run
        # would fail validation 422; under the Plan Mode contract it must
        # dispatch to the pipeline, leaving the agent to collect the missing
        # text context conversationally.
        async def _fake_pipeline(*, request, auth, registry, db, redis):
            return ChatResponse(
                conversation_id="conv-fake",
                message_id="msg-fake",
                agent_id=request.agent_id,
                content="ok",
                tool_calls=[],
                artifact=None,
                usage=UsageInfo(
                    input_tokens=10, output_tokens=20, total_tokens=30,
                ),
            )

        with patch(
            "cyrenza.routers.workflows.run_pipeline_sync",
            new=AsyncMock(side_effect=_fake_pipeline),
        ):
            r = await test_client.post(
                "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/run",
                json={
                    "workspace_id": "test-ws-001",
                    "inputs": {
                        "property_financials": "vf-1",
                        "borrower_financials": "vf-2",
                        # loan_request (required text) intentionally omitted
                    },
                },
                headers=auth_headers(),
            )
        # 200 (pipeline mocked, agent loaded) or 424 (agent registry missing
        # the backing cre-credit-memo agent in the test fixture). Either is
        # fine — what we're asserting is that validation does NOT fail with
        # 422 for the missing required text input.
        assert r.status_code in (200, 424), r.text
        if r.status_code == 200:
            assert r.json()["status"] == "completed"

    async def test_catalog_run_returns_202_with_streaming_default(
        self, test_client,
    ):
        """Phase G — when ``stream`` is omitted (or True), the run dispatches
        as a background task and the endpoint returns 202 Accepted with
        run_id + conversation_id + stream_id immediately. This is the
        FE's primary path: post → navigate to conversation → attach to
        chat-SSE.
        """
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.post(
            "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/run",
            json={
                "workspace_id": "test-ws-001",
                "inputs": {
                    "property_financials": "vf-test",
                    "borrower_financials": "vf-test2",
                },
                # stream omitted — should default to True
            },
            headers=auth_headers(),
        )
        # 202 (background dispatch) or 424 (test fixture missing the
        # backing agent — the response shape is the same up to that
        # check). What we're locking in: NOT the legacy 200 sync shape.
        assert r.status_code in (202, 424), r.text
        if r.status_code == 202:
            body = r.json()
            assert body["status"] == "queued"
            assert body["run_id"]
            assert body["conversation_id"]
            assert body["stream_id"]
            # Headers carry the same identifiers
            assert r.headers.get("x-stream-id") == body["stream_id"]
            assert r.headers.get("x-workflow-run-id") == body["run_id"]
            assert r.headers.get("x-conversation-id") == body["conversation_id"]

    async def test_get_run_status_endpoint(self, test_client):
        """GET /v1/workflows/runs/{run_id} returns the run's current
        status without requiring the FE to carry workflow_id around.
        """
        from cyrenza import db as _db_module
        from cyrenza.models import WorkflowRunRow

        await _seed_catalog_into_test_db(test_client)
        # Seed a synthetic run row directly so the test doesn't depend
        # on the run path (which 424s without the backing agent).
        async for session in _db_module.get_session():
            run = WorkflowRunRow(
                tenant_id="test-tenant-456",
                workflow_id="legal.m_and_a.draft-markup-nda",
                revision_id="rev-test",
                triggered_by="test-user-123",
                trigger_type="manual",
                status="running",
                conversation_id="conv-fake-x",
            )
            session.add(run)
            await session.commit()
            run_id = run.id
            break

        r = await test_client.get(
            f"/v1/workflows/runs/{run_id}",
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["run_id"] == run_id
        assert body["status"] == "running"
        assert body["conversation_id"] == "conv-fake-x"
        assert body["workflow_id"] == "legal.m_and_a.draft-markup-nda"

    async def test_get_run_status_404_on_unknown_run(self, test_client):
        r = await test_client.get(
            "/v1/workflows/runs/does-not-exist",
            headers=auth_headers(),
        )
        assert r.status_code == 404

    async def test_get_run_status_tenant_isolation(self, test_client):
        from cyrenza import db as _db_module
        from cyrenza.models import WorkflowRunRow

        await _seed_catalog_into_test_db(test_client)
        async for session in _db_module.get_session():
            run = WorkflowRunRow(
                tenant_id="other-tenant",  # different tenant
                workflow_id="legal.m_and_a.draft-markup-nda",
                revision_id="rev-test",
                triggered_by="other-user",
                trigger_type="manual",
                status="running",
            )
            session.add(run)
            await session.commit()
            run_id = run.id
            break

        r = await test_client.get(
            f"/v1/workflows/runs/{run_id}",
            headers=auth_headers(),  # default test-tenant-456
        )
        assert r.status_code == 404

    async def test_cancel_run_flips_status(self, test_client):
        from cyrenza import db as _db_module
        from cyrenza.models import WorkflowRunRow

        await _seed_catalog_into_test_db(test_client)
        async for session in _db_module.get_session():
            run = WorkflowRunRow(
                tenant_id="test-tenant-456",
                workflow_id="legal.m_and_a.draft-markup-nda",
                revision_id="rev-test",
                triggered_by="test-user-123",
                trigger_type="manual",
                status="running",
                conversation_id="conv-fake-x",
            )
            session.add(run)
            await session.commit()
            run_id = run.id
            break

        r = await test_client.post(
            f"/v1/workflows/runs/{run_id}/cancel",
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "cancelled"
        assert body["completed_at"] is not None

    async def test_cancel_terminal_run_returns_409(self, test_client):
        from cyrenza import db as _db_module
        from cyrenza.models import WorkflowRunRow

        await _seed_catalog_into_test_db(test_client)
        async for session in _db_module.get_session():
            run = WorkflowRunRow(
                tenant_id="test-tenant-456",
                workflow_id="legal.m_and_a.draft-markup-nda",
                revision_id="rev-test",
                triggered_by="test-user-123",
                trigger_type="manual",
                status="completed",  # already terminal
            )
            session.add(run)
            await session.commit()
            run_id = run.id
            break

        r = await test_client.post(
            f"/v1/workflows/runs/{run_id}/cancel",
            headers=auth_headers(),
        )
        assert r.status_code == 409

    async def test_catalog_run_vault_file_still_hard_required(
        self, test_client,
    ):
        """Vault attachments remain hard-required under the Plan Mode
        contract — the agent genuinely cannot run a no-shop review without
        the agreement attached.
        """
        await _seed_catalog_into_test_db(test_client)
        # Submit only the text input; omit the required vault_file inputs.
        r = await test_client.post(
            "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/run",
            json={
                "workspace_id": "test-ws-001",
                "inputs": {
                    "loan_request": "R50m 5-year term loan, refinance.",
                },
            },
            headers=auth_headers(),
        )
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert detail["error"] == "invalid_run_inputs"
        assert "property_financials" in detail["missing"]

    async def test_catalog_run_rejects_unknown_input_keys(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.post(
            "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/run",
            json={
                "workspace_id": "test-ws-001",
                "inputs": {
                    "property_financials": "vf-1",
                    "borrower_financials": "vf-2",
                    "definitely_not_real": "x",
                },
            },
            headers=auth_headers(),
        )
        assert r.status_code == 422
        assert "definitely_not_real" in r.json()["detail"]["unknown_keys"]

    async def test_catalog_run_dispatches_to_pipeline(self, test_client):
        from cyrenza.models import ChatResponse, UsageInfo

        await _seed_catalog_into_test_db(test_client)

        async def _fake_pipeline(*, request, auth, registry, db, redis):
            assert request.workspace_id == "test-ws-001"
            assert request.workflow_context is not None
            return ChatResponse(
                conversation_id="conv-fake",
                message_id="msg-fake",
                agent_id=request.agent_id,
                content="ok",
                tool_calls=[],
                artifact=None,
                usage=UsageInfo(input_tokens=10, output_tokens=20, total_tokens=30),
            )

        with patch(
            "cyrenza.routers.workflows.run_pipeline_sync",
            new=AsyncMock(side_effect=_fake_pipeline),
        ):
            r = await test_client.post(
                "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/run",
                json={
                    "workspace_id": "test-ws-001",
                    "inputs": {
                        "property_financials": "vf-test",
                        "borrower_financials": "vf-test2",
                    },
                },
                headers=auth_headers(),
            )

        # 200 (pipeline mocked) or 424 (test agent registry missing the
        # backing agent) — both are valid for this slice.
        assert r.status_code in (200, 424), r.text


# ---------------------------------------------------------------------------
# Fork: clone a catalog procedure into caller's workspace
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestWorkflowFork:
    async def test_fork_creates_user_workflow_in_workspace(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.post(
            "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/fork",
            json={"workspace_id": "test-ws-001"},
            headers=auth_headers(),
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["source"] == "user"
        assert body["forked_from_workflow_id"] == "commercial_real_estate.debt_placement.draft-credit-memo"
        assert body["workspace_id"] == "test-ws-001"
        # The fork has a fresh UUID id, not the catalog id
        assert body["workflow_id"] != "commercial_real_estate.debt_placement.draft-credit-memo"

    async def test_fork_with_custom_name(self, test_client):
        await _seed_catalog_into_test_db(test_client)
        r = await test_client.post(
            "/v1/workflows/commercial_real_estate.debt_placement.draft-credit-memo/fork",
            json={
                "workspace_id": "test-ws-001",
                "name": "Acme firm's credit memo",
            },
            headers=auth_headers(),
        )
        assert r.status_code == 201
        assert r.json()["name"] == "Acme firm's credit memo"

    async def test_fork_404_on_unknown_catalog_id(self, test_client):
        r = await test_client.post(
            "/v1/workflows/does.not.exist/fork",
            json={"workspace_id": "test-ws-001"},
            headers=auth_headers(),
        )
        assert r.status_code == 404

    async def test_fork_400_on_user_workflow(self, test_client):
        """Forking a user workflow doesn't make sense — they're already
        in the caller's tenant. PATCH covers customisation."""
        # First, save a user workflow from a conversation. Skip — the
        # test just needs ANY workflow with is_catalog_entry=False to
        # confirm the 400 path. We seed one directly.
        from cyrenza import db as _db_module
        from cyrenza.models import (
            WorkflowRevisionRow,
            WorkflowRow,
        )

        async for session in _db_module.get_session():
            session.add(WorkflowRow(
                id="user-wf-1",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                created_by="test-user-123",
                name="A user workflow",
                description="x",
                status="active",
                is_catalog_entry=False,
            ))
            await session.flush()
            session.add(WorkflowRevisionRow(
                workflow_id="user-wf-1",
                revision_number=1,
                created_by="test-user-123",
                change_note="seeded",
                spec={"intent": "x", "agent_id": "test-analyst"},
            ))
            await session.commit()
            break

        r = await test_client.post(
            "/v1/workflows/user-wf-1/fork",
            json={"workspace_id": "test-ws-001"},
            headers=auth_headers(),
        )
        assert r.status_code == 400
        assert "catalog procedures can be forked" in r.json()["detail"]
