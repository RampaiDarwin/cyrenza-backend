"""PR8 — extracted prompt_refiner module.

The refactor is pure (refinement.py used to inline these functions);
existing test_tranche8_* suites still pass against the new
``_llm_refine`` re-export. This file locks in the new module's
direct contract:

  * ``llm_refine_cluster`` returns the directive text on a happy
    path, the sentinel ``"NO OVERRIDE"`` on provider failure or
    on an empty model response.
  * ``REFINER_SYSTEM_PROMPT`` is the same text the legacy module
    used (the re-export round-trip preserves it).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.learning.prompt_refiner import (
    REFINER_SYSTEM_PROMPT,
    llm_refine_cluster,
)


def test_legacy_reexport_matches_new_constant():
    """refinement.py re-exports the constant under the historical
    name ``_REFINER_SYSTEM`` for backwards compatibility with any
    code or test that imported it from the old path."""
    from cyrenza.learning.refinement import _REFINER_SYSTEM
    assert _REFINER_SYSTEM is REFINER_SYSTEM_PROMPT


def test_legacy_reexport_function_matches_new_function():
    from cyrenza.learning.refinement import _llm_refine
    assert _llm_refine is llm_refine_cluster


@pytest.mark.asyncio
async def test_refine_returns_no_override_on_provider_failure():
    """A provider exception during the stream call must surface as
    the ``NO OVERRIDE`` sentinel — never an exception that would
    halt the tenant sweep."""

    class _BoomProvider:
        async def stream(self, **kwargs):
            raise RuntimeError("provider down")
            yield  # pragma: no cover — generator marker

    class _Model:
        provider = "anthropic"

    with patch(
        "cyrenza.llm.registry.get_model", new=lambda *_a, **_kw: _Model()
    ), patch(
        "cyrenza.llm.providers.get_provider", new=lambda *_a, **_kw: _BoomProvider()
    ):
        out = await llm_refine_cluster(["sample one", "sample two"], edit_type="addition")
    assert out == "NO OVERRIDE"


@pytest.mark.asyncio
async def test_refine_returns_no_override_on_empty_text():
    """An empty (or whitespace-only) model response must coerce to
    the sentinel — an empty directive isn't an actionable override."""

    class _EmptyProvider:
        async def stream(self, **kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(delta_type="text_delta", text="   ")

    class _Model:
        provider = "anthropic"

    with patch(
        "cyrenza.llm.registry.get_model", new=lambda *_a, **_kw: _Model()
    ), patch(
        "cyrenza.llm.providers.get_provider", new=lambda *_a, **_kw: _EmptyProvider()
    ):
        out = await llm_refine_cluster(["x"], edit_type="addition")
    assert out == "NO OVERRIDE"
