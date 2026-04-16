"""Consulting quality beat (Tranche 7)."""

from __future__ import annotations

import pytest

from tests.quality_beats.conftest import assert_beat_quality


CONSULTING_VOCAB = [
    "hypothesis", "MECE", "synthesise", "recommendation",
    "SWOT", "value driver", "working backwards", "stakeholder",
]


@pytest.mark.quality_beats
async def test_beat_consulting_market_entry(run_beat):
    prompt = (
        "Advise a European retail bank on entering the South African "
        "market. Structure a hypothesis-driven entry strategy: market "
        "sizing, MECE segmentation, competitive landscape, regulatory "
        "friction, and a 3-year phased execution plan. Cite each key "
        "data point and flag assumptions."
    )
    result = await run_beat(prompt)
    assert_beat_quality(result, required_vocab=CONSULTING_VOCAB)
