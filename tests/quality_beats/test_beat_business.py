"""Business operations quality beat (Tranche 7)."""

from __future__ import annotations

import pytest

from tests.quality_beats.conftest import assert_beat_quality


BUSINESS_VOCAB = [
    "KPI", "OKR", "process", "escalation", "stakeholder",
    "RACI", "risk register", "service level",
]


@pytest.mark.quality_beats
async def test_beat_business_process_redesign(run_beat):
    prompt = (
        "Redesign the employee onboarding process for a 500-person "
        "company growing 40% YoY. Currently takes 4 weeks from offer "
        "acceptance to productive contribution. Target: 7 days. Cover "
        "the end-to-end journey (IT, HR, manager enablement, training), "
        "KPIs, RACI, the risk register, and a phased rollout plan with "
        "success criteria per phase. Cite relevant HR benchmarks."
    )
    result = await run_beat(prompt)
    assert_beat_quality(result, required_vocab=BUSINESS_VOCAB)
