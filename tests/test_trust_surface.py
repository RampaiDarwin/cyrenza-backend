"""The customer trust surface exposes sources and results, not tool telemetry."""

from __future__ import annotations

import pytest

from cyrenza.app import create_app
from tests.conftest import auth_headers


def test_private_conversation_diagnostics_are_absent_from_openapi() -> None:
    paths = create_app().openapi()["paths"]
    assert not any("tool-calls" in path for path in paths)
    assert not any("tool-results" in path for path in paths)
    assert "/v1/conversations/{conversation_id}/citations" not in paths


@pytest.mark.asyncio
@pytest.mark.parametrize("suffix", ["tool-calls", "citations"])
async def test_removed_private_diagnostics_return_not_found(
    test_client,
    suffix: str,
) -> None:
    response = await test_client.get(
        f"/v1/conversations/any-conversation/{suffix}",
        headers=auth_headers(),
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_removed_raw_tool_result_returns_not_found(test_client) -> None:
    response = await test_client.get(
        "/v1/conversations/any-conversation/messages/any-message/"
        "tool-results/any-tool",
        headers=auth_headers(),
    )
    assert response.status_code == 404
