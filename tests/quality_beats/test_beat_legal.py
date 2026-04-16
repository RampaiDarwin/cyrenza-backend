"""Legal quality beat (Tranche 7).

Prompt: "Walk me through SOX 404 testing for a cloud vendor."
Asserts depth, SOX vocabulary, citation density.
"""

from __future__ import annotations

import pytest

from tests.quality_beats.conftest import assert_beat_quality


LEGAL_VOCAB = [
    "SOX", "internal controls", "ITGC", "SOC 2", "materiality",
    "walkthrough", "control design", "management assertion",
]


@pytest.mark.quality_beats
async def test_beat_legal_sox_404_analysis(run_beat):
    prompt = (
        "Walk me through SOX 404 internal-controls testing for a "
        "cloud-based SaaS vendor. Cover scoping, significant accounts, "
        "key controls (ITGC + business-process), walkthroughs, sample "
        "sizes, and the reliance approach. Cite the relevant AICPA/PCAOB "
        "standards inline."
    )
    result = await run_beat(prompt)
    assert_beat_quality(result, required_vocab=LEGAL_VOCAB)
