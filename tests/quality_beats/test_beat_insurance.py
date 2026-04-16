"""Insurance quality beat (Tranche 7)."""

from __future__ import annotations

import pytest

from tests.quality_beats.conftest import assert_beat_quality


INSURANCE_VOCAB = [
    "loss ratio", "combined ratio", "reinsurance",
    "claims frequency", "severity", "reserve",
    "premium", "underwriting",
]


@pytest.mark.quality_beats
async def test_beat_insurance_property_cat_reinsurance(run_beat):
    prompt = (
        "Design a property catastrophe reinsurance programme for a "
        "regional carrier with $800m in TIV exposure across the US "
        "Gulf Coast. Cover attachment, exhaustion, reinstatement, "
        "aggregate protection, and how you'd model combined ratio "
        "impact under a 1-in-100 event. Cite the relevant NAIC / AM "
        "Best parameters."
    )
    result = await run_beat(prompt)
    assert_beat_quality(result, required_vocab=INSURANCE_VOCAB)
