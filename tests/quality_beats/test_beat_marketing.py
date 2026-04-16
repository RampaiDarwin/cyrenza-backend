"""Marketing quality beat (Tranche 7)."""

from __future__ import annotations

import pytest

from tests.quality_beats.conftest import assert_beat_quality


MARKETING_VOCAB = [
    "CAC", "LTV", "funnel", "attribution", "channel mix",
    "positioning", "brand equity", "conversion",
]


@pytest.mark.quality_beats
async def test_beat_marketing_b2b_saas_growth_strategy(run_beat):
    prompt = (
        "Develop a 12-month growth strategy for a B2B SaaS product "
        "targeting mid-market HR teams. Currently at $2m ARR, CAC $8k, "
        "LTV $32k, 14-month sales cycle. Cover channel mix, content "
        "strategy, account-based marketing, events, partnerships, and "
        "a measurable targets framework (leading + lagging). Cite the "
        "industry benchmarks you're using."
    )
    result = await run_beat(prompt)
    assert_beat_quality(result, required_vocab=MARKETING_VOCAB)
