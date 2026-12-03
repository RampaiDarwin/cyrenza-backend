"""Mounted native HTTP contracts over real services and controlled host I/O.

No Office client, live provider, production account or provider-attested write
is involved. Only Graph and document parsing/indexing are controlled.
"""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from cyrenza.assistant import native
from cyrenza.models import NativeEditRow, TabularCellRevisionRow, TabularCellRow
from tests.conftest import auth_headers
from tests.test_native_context_security import native_correction_case, native_security_case  # noqa: F401

pytestmark = pytest.mark.asyncio
_BASE = "/v1/assistant/native/contexts"


async def test_native_http_binding_capture_plan_begin_and_readback(test_client, native_security_case):  # noqa: F811
    case = native_security_case
    actor = case.actor_ref
    bound = await test_client.post(_BASE, headers=auth_headers(), json={**actor, "host": "word"})
    assert bound.status_code == 200, bound.text
    context = bound.json()
    assert context["state"] == "empty" and context["revision"] == 0
    assert context["capture_authority"] == "authenticated_client_snapshot"
    prefix = f"{_BASE}/{context['id']}"
    before = native.NativeText(text="Original native target.")
    captured = await test_client.post(prefix + "/captures", headers=auth_headers(), json={
        **actor, "expected_revision": 0, "external_version": "native-v1",
        "content": before.model_dump(mode="json")})
    assert captured.status_code == 200, captured.text
    assert captured.json()["state"] == "processing" and captured.json()["revision"] == 0
    await case.ingest_all()
    resolved = await test_client.post(prefix + "/resolve", headers=auth_headers(), json=actor)
    assert resolved.status_code == 200, resolved.text
    current = native.NativeContextOut.model_validate(resolved.json())
    assert current.state == "ready" and current.revision == 1
    reference = await case.artifact(current)
    planned = await test_client.post(prefix + "/edits", headers=auth_headers(), json={
        **actor, "expected_revision": current.revision, "idempotency_key": "http-native-plan",
        "result": reference.model_dump(mode="json")})
    assert planned.status_code == 200, planned.text
    plan = planned.json()
    assert plan["state"] == "planned" and plan["operation"] is None
    assert plan["verification"] == "not_observed"
    edit_path = prefix + f"/edits/{plan['id']}"
    begin_payload = {**actor, "expected_revision": current.revision, "external_version": "native-v1",
        "content": before.model_dump(mode="json")}
    begun = await test_client.post(edit_path + "/begin", headers=auth_headers(), json=begin_payload)
    assert begun.status_code == 200, begun.text
    operation = begun.json()["operation"]
    assert begun.json()["state"] == "applying" and operation["scope"] == "bound_target_only"
    assert operation["kind"] == "replace_target_text" and operation["strings_are_literal"] is True
    assert "script" not in operation and "credentials" not in begun.text
    repeated = await test_client.post(edit_path + "/begin", headers=auth_headers(), json=begin_payload)
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["state"] == "uncertain" and repeated.json()["operation"] is None
    observation = {**actor, "expected_revision": current.revision, "external_version": "native-v2",
        "content": operation["after"]}
    waiting = await test_client.post(edit_path + "/readback", headers=auth_headers(), json=observation)
    assert waiting.status_code == 200, waiting.text
    assert waiting.json()["state"] == "uncertain" and waiting.json()["verification"] == "not_observed"
    await case.ingest_all()
    observed = await test_client.post(edit_path + "/readback", headers=auth_headers(), json=observation)
    assert observed.status_code == 200, observed.text
    assert observed.json()["state"] == "applied" and observed.json()["verification"] == "client_readback_matched"
    latest = await test_client.post(prefix + "/resolve", headers=auth_headers(), json=actor)
    assert latest.status_code == 200, latest.text
    assert latest.json()["revision"] == current.revision + 1
    assert latest.json()["result"] == reference.model_dump(mode="json")
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(NativeEditRow)) == 1
    assert not case.state.posts and case.model.count() == 0


async def test_native_http_correction_uses_explicit_current_capture(test_client, native_correction_case):  # noqa: F811
    environment = native_correction_case
    case, context = environment.case, environment.context
    prefix = f"{_BASE}/{context.id}"
    changed = environment.applied.model_copy(deep=True)
    changed.values[1][1] = 115000
    captured = await test_client.post(prefix + "/captures", headers=auth_headers(), json={
        **case.actor_ref, "expected_revision": context.revision, "external_version": "http-correction-v1",
        "content": changed.model_dump(mode="json")})
    assert captured.status_code == 200, captured.text
    assert captured.json()["state"] == "processing"
    await case.ingest_all()
    current = await test_client.post(prefix + "/resolve", headers=auth_headers(), json=case.actor_ref)
    assert current.status_code == 200, current.text
    assert current.json()["state"] == "ready"
    correction = {**case.actor_ref, "expected_revision": current.json()["revision"],
        "applied_edit_id": environment.edit.id, "reason": "Apply the professional's corrected actual expense."}
    response = await test_client.post(prefix + "/corrections", headers=auth_headers(), json=correction)
    assert response.status_code == 200, response.text
    assert response.json()["basis"] == "professional_input"
    assert response.json()["changed_cell_ids"] == ["cell-actual"]
    assert response.json()["capture_file_id"] == current.json()["capture_file_id"]
    repeated = await test_client.post(prefix + "/corrections", headers=auth_headers(), json=correction)
    assert repeated.status_code == 200, repeated.text
    assert repeated.json() == response.json()
    async with case.factory() as db:
        assert (await db.get(TabularCellRow, "cell-actual")).value == 115000
        assert (await db.get(TabularCellRow, "cell-actual")).revision_number == 1
        assert await db.scalar(select(func.count()).select_from(TabularCellRevisionRow)) == 1
    assert not case.state.posts and case.model.count() == 0


async def test_native_http_requires_application_authentication(test_client):
    response = await test_client.post(_BASE, json={"connector_id": "mail-connection", "host": "word",
        "object_id": "some-document", "target_id": "some-section"})
    assert response.status_code == 401


@pytest.mark.parametrize("operation", ["bind", "capture", "plan", "begin", "readback", "correction"])
async def test_native_http_rejects_script_fields_before_host_io(test_client, native_security_case, operation):  # noqa: F811
    case = native_security_case
    actor = case.actor_ref
    path, body = _BASE, {**actor, "host": "word"}
    if operation != "bind":
        context = await case.bind()
        path = f"{_BASE}/{context.id}"
        if operation == "capture":
            path += "/captures"
            body = {**actor, "expected_revision": 0, "external_version": "v1",
                "content": {"kind": "text", "text": "Observed text."}}
        elif operation == "plan":
            path += "/edits"
            body = {**actor, "expected_revision": 1, "idempotency_key": "no-scripts",
                "result": {"kind": "artifact", "id": "not-opened"}}
        elif operation == "begin":
            path += "/edits/not-opened/begin"
            body = {**actor, "expected_revision": 1, "external_version": "v1",
                "content": {"kind": "text", "text": "Observed text."}}
        elif operation == "readback":
            path += "/edits/not-opened/readback"
            body = {**actor, "expected_revision": 1, "external_version": "v1",
                "content": {"kind": "text", "text": "Observed text."}}
        else:
            path += "/corrections"
            body = {**actor, "expected_revision": 1, "applied_edit_id": "not-opened",
                "reason": "Explicit professional input."}
    calls = len(case.state.gets)
    response = await test_client.post(path, headers=auth_headers(), json={**body, "script": "Office.run(evil)"})
    assert response.status_code == 422, response.text
    assert len(case.state.gets) == calls and not case.state.posts and case.model.count() == 0
