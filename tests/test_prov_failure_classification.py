"""classify_prov_failures — the trust posture for unresolvable citations.

A fabricated FIRM-prior citation (false claim of prior firm work) stays
``major`` and blocks delivery. An unresolvable/fabricated PROV chunk-id
degrades to a ``warning`` — the figure ships, the bad citation is recorded
as unverified for review, but one mis-copied chunk id never blocks an
otherwise-sound document (verbatim-uuid copying is imperfect on Bedrock).
"""
from dataclasses import dataclass

from cyrenza.tools._artifact_prov_resolution import classify_prov_failures
from cyrenza.tools.artifact_synthesis.provenance import (
    PROV_REASON_CHUNK_NOT_FOUND,
    PROV_REASON_FIRM_ARTIFACT_NOT_FOUND,
    PROV_REASON_SOURCE_MISMATCH,
)


@dataclass
class _Fail:
    reason: str
    marker_id: str = "m1"
    detail: str = "detail"


def test_prov_chunk_failure_is_warning_not_blocking():
    issues, firm_failed = classify_prov_failures([_Fail(PROV_REASON_CHUNK_NOT_FOUND)])
    assert firm_failed is False
    assert len(issues) == 1
    assert issues[0]["severity"] == "warning"
    assert issues[0]["code"] == "prov_chunk_not_found"
    assert "evidence limitation" in issues[0]["suggested_fix"]


def test_source_mismatch_also_warns():
    issues, firm_failed = classify_prov_failures([_Fail(PROV_REASON_SOURCE_MISMATCH)])
    assert firm_failed is False
    assert issues[0]["severity"] == "warning"


def test_firm_fabrication_stays_major_and_blocks():
    issues, firm_failed = classify_prov_failures(
        [_Fail(PROV_REASON_FIRM_ARTIFACT_NOT_FOUND)]
    )
    assert firm_failed is True
    assert issues[0]["severity"] == "major"
    assert "Firm Intelligence" in issues[0]["suggested_fix"]


def test_mixed_firm_blocks_while_prov_warns():
    issues, firm_failed = classify_prov_failures(
        [
            _Fail(PROV_REASON_CHUNK_NOT_FOUND, "mc"),
            _Fail(PROV_REASON_FIRM_ARTIFACT_NOT_FOUND, "mf"),
        ]
    )
    assert firm_failed is True  # any firm fabrication blocks the artifact
    sev = {i["location"]: i["severity"] for i in issues}
    assert sev["marker mc"] == "warning"
    assert sev["marker mf"] == "major"


def test_three_chunk_fabrications_do_not_block():
    # The exact bake failure mode: Sonnet 4.6 fabricated 3 chunk ids on an
    # otherwise-sound memo. Pre-fix these were 3x major -> review_status=failed;
    # now they are 3 warnings and the memo ships flagged.
    issues, firm_failed = classify_prov_failures(
        [_Fail(PROV_REASON_CHUNK_NOT_FOUND, f"m{i}") for i in range(3)]
    )
    assert firm_failed is False
    assert len(issues) == 3
    assert all(i["severity"] == "warning" for i in issues)


def test_empty_failures():
    issues, firm_failed = classify_prov_failures([])
    assert issues == [] and firm_failed is False
