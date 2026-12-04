"""The live provider preflight must track the current LLM runtime surface."""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_provider_preflight_imports_without_removed_routing_modules() -> None:
    from scripts.preflight_providers import main

    assert await main(["not-a-registered-model"]) == 2
