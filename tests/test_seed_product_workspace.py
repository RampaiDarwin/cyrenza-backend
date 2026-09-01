"""Development population must never adopt unrelated user data by name."""

import httpx
import pytest

from scripts.seed_product_workspace import (
    SHOWCASE_MARKER,
    SHOWCASE_NAME,
    WalkError,
    _workspace,
)


@pytest.mark.parametrize("settings", [None, {}, {"_development_seed": "someone_else"}])
def test_seed_refuses_a_workspace_name_collision(settings):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(
            200,
            json=[{"workspace_id": "user-workspace", "name": SHOWCASE_NAME, "settings": settings}],
        )

    with httpx.Client(transport=httpx.MockTransport(handle), base_url="http://localhost") as client:
        with pytest.raises(WalkError, match="not seed-owned"):
            _workspace(client)

    assert len(requests) == 1
    assert requests[0].method == "GET"


def test_seed_reuses_only_its_marked_workspace_without_mutation():
    requests = []
    workspace = {
        "workspace_id": "seed-workspace",
        "name": SHOWCASE_NAME,
        "settings": {"_development_seed": SHOWCASE_MARKER},
    }

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json=[workspace])

    with httpx.Client(transport=httpx.MockTransport(handle), base_url="http://localhost") as client:
        assert _workspace(client) == workspace

    assert len(requests) == 1
    assert requests[0].method == "GET"
