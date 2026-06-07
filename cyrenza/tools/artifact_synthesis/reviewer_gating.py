"""Reviewer gating decision — Product Rethink: construction over correction.

Today the editorial reviewer runs on EVERY artifact. The deterministic
``quality_gate`` already catches the hard failures the reviewer duplicates
(missing sections, empty output, thin provenance), and the reviewer's visible
output was removed from the FE as eval-internal. This module decides whether an
LLM reviewer pass is *worth its cost* for a given artifact:

  - HIGH-STAKES types (filings, legal opinions, valuations, credit decisions —
    anything client / court / regulator-facing where an error is expensive)
    always get the second pass.
  - When the quality gate FLAGGED the synthesis, the reviewer adjudicates.
  - Otherwise — a clean-gate, low-stakes artifact — the reviewer adds latency
    and tokens for a verdict the gate already gave. The decision is to skip.

IMPORTANT — SHADOW ONLY today. ``engine.synthesize_and_review`` computes this
decision and emits a metric comparing it to the *actual* reviewer verdict, but
does NOT branch on it: the reviewer still runs on every artifact. The default
stays "review everything" until the live shadow measurement (the
``would_skip=true`` + ``reviewer_flagged=true`` cell — artifacts the gate would
have skipped but the reviewer actually caught) shows the demotion is safe.
Nothing in this module changes delivery behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from cyrenza.tools.artifact_synthesis.templates import resolve_artifact_type

# Canonical artifact_type ids where a second editorial pass is worth the cost
# regardless of the quality-gate result — high liability if wrong.
# resolve_artifact_type() normalises aliases before the lookup, so e.g.
# "redline memo" -> contract_review is covered.
HIGH_STAKES_ARTIFACT_TYPES: Final[frozenset[str]] = frozenset(
    {
        # SEC filings + securities
        "form_10k",
        "form_10q",
        "form_8k",
        "form_s1",
        "s1_section",
        "periodic_securities_report_memo",
        "ipo_readiness_memo",
        # valuations + fairness
        "valuation",
        "dcf_valuation_memo",
        "sotp_valuation_memo",
        "fairness_opinion",
        "esop_valuation_memo",
        "cre_valuation",
        # credit + capital-allocation decisions
        "credit_memo",
        "credit_analysis",
        "private_credit_memo",
        "investment_memo",
        "cre_investment_memo",
        "lbo_analysis",
        "due_diligence",
        "quality_of_earnings_memo",
        # legal opinions + filings + litigation work product
        "opinion_letter",
        "motion",
        "contract_review",
        "case_memo",
        "demand_letter",
        "hsr_analysis",
        "coverage_opinion_memo",
        "patent_memo",
        "tax_planning_memo",
        # regulated insurance opinions
        "actuarial_report",
        "bad_faith_defense_memo",
        # the bellwether
        "cma",
    }
)


@dataclass(frozen=True)
class ReviewerDecision:
    """Whether the LLM reviewer pass is worth its cost for one artifact."""

    invoke: bool
    # one of: "high_stakes" | "gate_flagged" | "gate_clean_low_stakes"
    reason: str


def reviewer_decision(
    artifact_type: str | None,
    *,
    gate_failed: bool,
) -> ReviewerDecision:
    """Decide whether to run the editorial reviewer for this artifact.

    Pure + deterministic. SHADOW-ONLY today — see the module docstring; the
    caller emits a metric but does not branch on the result.

    :param artifact_type: requested type (alias-tolerant via resolve).
    :param gate_failed: whether the deterministic quality gate flagged the
        synthesis (``SynthesisResult.quality_gate_failed``).
    """
    canonical = resolve_artifact_type(artifact_type or "") or (
        artifact_type or "report"
    )
    if canonical in HIGH_STAKES_ARTIFACT_TYPES:
        return ReviewerDecision(invoke=True, reason="high_stakes")
    if gate_failed:
        return ReviewerDecision(invoke=True, reason="gate_flagged")
    return ReviewerDecision(invoke=False, reason="gate_clean_low_stakes")
