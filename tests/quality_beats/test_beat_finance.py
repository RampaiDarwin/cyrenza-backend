"""Finance quality beat (Tranche 7)."""

from __future__ import annotations

import pytest

from tests.quality_beats.conftest import assert_beat_quality


FINANCE_VOCAB = [
    "DCF", "WACC", "terminal value", "sensitivity", "EBITDA",
    "working capital", "free cash flow", "comparable",
]


@pytest.mark.quality_beats
async def test_beat_finance_dcf_valuation(run_beat):
    prompt = (
        "Build a DCF valuation for a mid-market SaaS business with $30m "
        "ARR, 25% YoY growth, 80% gross margin, and 70% net revenue "
        "retention. Walk me through WACC derivation, 5-year projection "
        "assumptions, terminal value approach (both Gordon growth and "
        "exit multiple), and sensitivity around discount rate + "
        "terminal growth. Cite the key assumptions."
    )
    result = await run_beat(prompt)
    assert_beat_quality(result, required_vocab=FINANCE_VOCAB)
