"""Public APIs expose product capabilities, not implementation catalogs."""

from __future__ import annotations


def test_agent_and_model_catalogs_are_not_public():
    from cyrenza.app import create_app

    paths = create_app().openapi()["paths"]

    assert "/v1/agents" not in paths
    assert "/v1/agents/{agent_id}" not in paths
    assert "/v1/models" not in paths
