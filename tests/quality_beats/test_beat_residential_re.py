"""Residential real estate quality beat (Tranche 7)."""

from __future__ import annotations

import pytest

from tests.quality_beats.conftest import assert_beat_quality


RES_RE_VOCAB = [
    "CMA", "comparable", "adjusted price", "sqm", "listing price",
    "levy", "transfer duty", "agent commission",
]


@pytest.mark.quality_beats
async def test_beat_residential_re_sea_point_cma(run_beat):
    prompt = (
        "Produce a comparative market analysis (CMA) for a 3-bedroom, "
        "95sqm apartment in Sea Point, Cape Town — 8th floor, partial "
        "sea view, built 2012, two bathrooms, one parking bay, levies "
        "R4,200/month. Use 6 recent comparable sales, apply per-metre "
        "and feature adjustments, and recommend a listing price range "
        "with supporting reasoning. Cite each comp."
    )
    result = await run_beat(prompt)
    assert_beat_quality(result, required_vocab=RES_RE_VOCAB)
