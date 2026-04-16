"""Commercial real estate quality beat (Tranche 7)."""

from __future__ import annotations

import pytest

from tests.quality_beats.conftest import assert_beat_quality


CRE_VOCAB = [
    "cap rate", "NOI", "IRR", "DSCR", "LTV",
    "absorption", "sublease", "stacking plan",
    "TI/LC",
]


@pytest.mark.quality_beats
async def test_beat_cre_acquisition_underwriting(run_beat):
    prompt = (
        "Underwrite the acquisition of a 220,000 sqft Class A office in "
        "Austin, 87% leased, WALT 4.2 years, asking $340/sqft. Cover "
        "cap rate assumptions, NOI build, TI/LC allowances, lease-up "
        "assumptions for the vacant 13%, IRR target sensitivity, and "
        "debt structure (LTV, DSCR, rate). Cite Austin office market "
        "fundamentals."
    )
    result = await run_beat(prompt)
    assert_beat_quality(result, required_vocab=CRE_VOCAB)
