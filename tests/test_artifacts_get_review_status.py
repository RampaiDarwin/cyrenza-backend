"""R6 — expose ``review_status`` on the artifact GET contract.

Before R6 ``ArtifactRow.review_status`` / ``reviewed_at`` /
``review_issues`` existed on the model but were not returned by the
API. The frontend could not distinguish ``passed``, ``failed``, and
``not_reviewed`` (the fail-open sentinel), so artifacts shipped with
an outage-masked review were indistinguishable from clean ones.

This file asserts the additive contract: the three keys appear on the
GET response with well-typed values for each of the three review
states.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from tests.conftest import auth_headers


async def _insert_artifact(
    test_client, *, artifact_id: str, review_status: str,
    reviewed_at: datetime | None = None,
    review_issues: list | None = None,
) -> None:
    """Seed a minimal ArtifactRow in the test DB owned by the test
    tenant so the GET endpoint can read it back."""
    from cyrenza.app import create_app  # noqa: F401 — fixture already booted app
    from cyrenza.models import ArtifactRow

    # The test_client fixture installs a dependency override that
    # yields a session bound to the in-memory SQLite engine. We reuse
    # that session factory by pulling it out of the override.
    app = test_client._transport.app
    get_session_override = None
    for dep, override in app.dependency_overrides.items():
        if dep.__name__ == "get_session":
            get_session_override = override
            break
    assert get_session_override is not None, "test_client did not wire get_session override"

    async for session in get_session_override():
        row = ArtifactRow(
            id=artifact_id,
            tenant_id="test-tenant-456",
            conversation_id="conv-r6",
            message_id="msg-r6",
            title="Test artifact",
            format="docx",
            storage_path=f"artifacts/{artifact_id}.docx",
            download_url=f"/v1/artifacts/{artifact_id}/download",
            size_bytes=1024,
            review_status=review_status,
            reviewed_at=reviewed_at,
            review_issues=review_issues,
        )
        session.add(row)
        await session.commit()
        break


@pytest.mark.asyncio
async def test_passed_review_returns_all_three_keys(test_client):
    await _insert_artifact(
        test_client,
        artifact_id="art-r6-passed",
        review_status="passed",
        reviewed_at=datetime(2026, 4, 18, 12, 0, tzinfo=timezone.utc),
        review_issues=[],
    )

    resp = await test_client.get(
        "/v1/artifacts/art-r6-passed",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["review_status"] == "passed"
    assert body["reviewed_at"] is not None
    assert body["review_issues"] == []


@pytest.mark.asyncio
async def test_failed_review_returns_issue_list(test_client):
    issues = [
        {
            "severity": "blocking",
            "location": "Section 2",
            "description": "Uncited claim about FY23 revenue.",
            "suggested_fix": "Add PROV marker.",
            "code": "missing_citation",
        },
    ]
    await _insert_artifact(
        test_client,
        artifact_id="art-r6-failed",
        review_status="failed",
        reviewed_at=datetime(2026, 4, 18, 12, 0, tzinfo=timezone.utc),
        review_issues=issues,
    )

    resp = await test_client.get(
        "/v1/artifacts/art-r6-failed",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["review_status"] == "failed"
    assert isinstance(body["review_issues"], list)
    assert body["review_issues"][0]["severity"] == "blocking"


@pytest.mark.asyncio
async def test_not_reviewed_sentinel_returns_empty_issues(test_client):
    """Fail-open sentinel: reviewer couldn't run (outage / missing YAML /
    contradictory verdict). ``reviewed_at`` may be NULL; ``review_issues``
    should render as ``[]`` so FE code never crashes on ``null.map(...)``.
    """
    await _insert_artifact(
        test_client,
        artifact_id="art-r6-not-reviewed",
        review_status="not_reviewed",
        reviewed_at=None,
        review_issues=None,
    )

    resp = await test_client.get(
        "/v1/artifacts/art-r6-not-reviewed",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["review_status"] == "not_reviewed"
    assert body["reviewed_at"] is None
    assert body["review_issues"] == []
