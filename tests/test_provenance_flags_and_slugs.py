"""Coverage-measurement fixes (2026-06-10), found live during the Phase 2b
frontier proof: the gate reported 17-20% provenance coverage on a memo
carrying 63 well-formed citations because (1) slug-id WEB/FACT markers
failed the hex-only grammar — neither stripping nor crediting, their
digits leaking as "uncited claims"; (2) [ESTIMATE]/[ASSUMPTION] flags —
which the gate's own error message promises count — credited nothing and
leaked their digits; (3) ZAR amounts ("R185,000,000") mangled into
fragment claims. The more a document cited, the worse it scored.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.provenance import (
    FACT_RE,
    FLAG_RE,
    WEB_RE,
    numeric_claims,
    provenance_coverage,
)


class TestSlugMarkerGrammar:
    def test_web_slug_and_hex_both_match(self):
        assert WEB_RE.search("[WEB:rode-q1-2026:rode.co.za:2026-03-15]")
        assert WEB_RE.search("[WEB:3f1c3b95dec2:reuters.com:2026-04-17]")

    def test_fact_slug_and_hex_both_match(self):
        assert FACT_RE.search("[FACT:sa-cpi-2026:statssa.gov.za:aggregate]")
        assert FACT_RE.search("[FACT:a1b2c3d4e5f6:google.com:knowledge_graph]")

    def test_slug_web_marker_digits_do_not_leak_as_claims(self):
        text = "the benchmark holds [WEB:rode-q1-2026:rode.co.za:2026-03-15]."
        assert numeric_claims(text) == []

    def test_slug_web_marker_credits_coverage(self):
        text = (
            "cap rate of 8.5% "
            "[WEB:rode-q1-2026:rode.co.za:2026-03-15] per Rode."
        )
        assert provenance_coverage(text) == 1.0


class TestUncertaintyFlags:
    def test_flag_shapes_recognised(self):
        for s in ("[ESTIMATE]", "[UNVERIFIED]",
                  "[ASSUMPTION: 5-year hold, R12m capex]", "[ASSUMPTION]"):
            assert FLAG_RE.search(s), s

    def test_assumption_digits_do_not_leak_as_claims(self):
        text = "capex plan [ASSUMPTION: 5-year hold, R12m capex] proceeds."
        assert numeric_claims(text) == []

    def test_flagged_claim_counts_as_covered(self):
        text = "the price implies a 50-100 bps discount [ESTIMATE]. Done."
        assert provenance_coverage(text) == 1.0

    def test_bare_claim_still_uncovered(self):
        text = "the discount is 50-100 bps versus replacement cost. Done."
        assert provenance_coverage(text) == 0.0


class TestCurrencyPrefixedClaims:
    def test_zar_thousands_amount_extracts_whole(self):
        claims = numeric_claims("a purchase price of R185,000,000 was agreed.")
        assert claims == ["R185,000,000"]

    def test_zar_suffixed_amount_extracts_whole(self):
        assert numeric_claims("a R12m capital programme.") == ["R12m"]

    def test_zar_claim_coverable_by_marker(self):
        text = "price of R185,000,000 [PROV:om-001:broker-om:0] agreed."
        assert provenance_coverage(text) == 1.0
