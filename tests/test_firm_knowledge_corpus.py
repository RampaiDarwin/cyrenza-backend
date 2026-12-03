"""Automatic artifact-corpus administration cannot return as Firm Intelligence."""
import pytest

from cyrenza.app import create_app
from tests.conftest import auth_headers


def test_legacy_corpus_routes_are_physically_absent():
    paths={getattr(route,"path","") for route in create_app().routes}
    assert "/v1/admin/firm-knowledge/settings" not in paths
    assert "/v1/admin/firm-knowledge/corpus" not in paths


@pytest.mark.asyncio
async def test_old_auto_publication_controls_are_unavailable(test_client):
    for method,path in (("get","settings"),("patch","settings"),("get","corpus")):
        response=await getattr(test_client,method)(f"/v1/admin/firm-knowledge/{path}",headers=auth_headers())
        assert response.status_code==404
