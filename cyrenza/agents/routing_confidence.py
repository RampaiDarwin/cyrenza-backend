"""
Confidence model and decision gate for agent routing.

Design stance — READ THIS BEFORE EDITING:

Cosine similarity on OpenAI text-embedding-3-small is NOT a probability.
Typical intra-corpus similarity for related texts clusters in [0.2, 0.5];
near-paraphrases hit 0.6+. Linear rescaling `(x+1)/2` maps these into
[0.6, 0.85] — at which point EVERY query looks "confident" and the
thresholds become meaningless.

We therefore do NOT rescale. The `confidence` field on RouteDecision is
the RAW cosine (or 1.0 for explicit/continuation decisions). Thresholds
are hand-chosen from the audit benchmark against real agent routing
profiles and are config-tunable. The UI-facing label is a tier
("high" / "medium" / "low"), NOT the raw number.

Decision gate uses three thresholds and a RELATIVE margin:

  HIGH   (default 0.65): clearly a good match
  MEDIUM (default 0.45): decent match, may accept without LLM if margin ok
  NOISY  (default 0.30): below this, LLM will not help either way

  relative_margin = (top - second) / top   (required: >= 0.07)

The relative margin catches cases like top=0.76, second=0.758 that an
absolute margin would miss, and the cases top=0.31, second=0.30 where
both are noise and the LLM won't disambiguate.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from collections.abc import Sequence


class GateAction(str, Enum):
    """What the decision gate says to do with the current candidates."""

    ACCEPT_EMBEDDING = "accept_embedding"  # top is strong AND well-separated
    ACCEPT_MEDIUM = "accept_medium"        # top is decent AND well-separated
    LLM_TIGHT = "llm_tight"                # top is strong but tight with second
    LLM_WEAK = "llm_weak"                  # top is medium/weak; LLM may help
    FALLBACK = "fallback"                  # top is too weak for LLM to help


@dataclass(frozen=True)
class GateThresholds:
    """Snapshot of threshold values at decision time.

    We persist this into the audit table so post-hoc analysis can replay
    a decision with historical threshold values even after we've tuned
    them in settings.
    """

    high: float
    medium: float
    noisy: float
    relative_margin: float

    def to_dict(self) -> dict:
        return {
            "high": self.high,
            "medium": self.medium,
            "noisy": self.noisy,
            "relative_margin": self.relative_margin,
        }


@dataclass(frozen=True)
class GateDecision:
    """Output of the decision gate."""

    action: GateAction
    top_score: float
    second_score: float
    relative_margin: float
    reason: str


def classify_confidence_tier(score: float, thresholds: GateThresholds) -> str:
    """Map a raw cosine score to a UI-facing tier label.

    Explicit/continuation decisions should pass 1.0 here and always get
    "high". Workspace default / fallback should pass 0.0 and get "low".
    """
    if score >= thresholds.high:
        return "high"
    if score >= thresholds.medium:
        return "medium"
    return "low"


def compute_relative_margin(top: float, second: float) -> float:
    """Return (top - second) / top, clamped to [0, 1].

    When top is zero (or negative), the margin is zero — no signal to
    distinguish anything. When there's no second candidate (single-agent
    tenant), caller should pass second=0.0 which yields margin=1.0.
    """
    if top <= 0:
        return 0.0
    return max(0.0, min(1.0, (top - second) / top))


def decide_gate(
    scores: Sequence[float],
    thresholds: GateThresholds,
) -> GateDecision:
    """
    Run the decision gate over sorted-descending candidate scores.

    Args:
      scores: candidate scores sorted in descending order (top first).
        Must have at least one element. If only one element, second is
        treated as 0.0 (perfect relative margin).
      thresholds: threshold snapshot to apply.

    Returns:
      GateDecision with action, top/second scores, relative margin, and
      a short human-readable reason string suitable for audit logs and
      the RouteDecision.reason field.
    """
    if not scores:
        return GateDecision(
            action=GateAction.FALLBACK,
            top_score=0.0,
            second_score=0.0,
            relative_margin=0.0,
            reason="no candidates",
        )

    top = float(scores[0])
    second = float(scores[1]) if len(scores) > 1 else 0.0
    margin = compute_relative_margin(top, second)

    # Gate logic — order matters; first matching branch wins.
    if top >= thresholds.high and margin >= thresholds.relative_margin:
        return GateDecision(
            action=GateAction.ACCEPT_EMBEDDING,
            top_score=top,
            second_score=second,
            relative_margin=margin,
            reason=(
                f"high score {top:.3f} with clear margin "
                f"(second={second:.3f}, margin={margin:.3f})"
            ),
        )

    if top >= thresholds.high and margin < thresholds.relative_margin:
        return GateDecision(
            action=GateAction.LLM_TIGHT,
            top_score=top,
            second_score=second,
            relative_margin=margin,
            reason=(
                f"high score {top:.3f} but tight with second "
                f"({second:.3f}, margin={margin:.3f}); LLM tiebreak"
            ),
        )

    if top >= thresholds.medium and margin >= thresholds.relative_margin:
        return GateDecision(
            action=GateAction.ACCEPT_MEDIUM,
            top_score=top,
            second_score=second,
            relative_margin=margin,
            reason=(
                f"medium score {top:.3f} with clear margin "
                f"(second={second:.3f}, margin={margin:.3f})"
            ),
        )

    if top >= thresholds.medium and margin < thresholds.relative_margin:
        return GateDecision(
            action=GateAction.LLM_WEAK,
            top_score=top,
            second_score=second,
            relative_margin=margin,
            reason=(
                f"medium score {top:.3f} tight with second "
                f"({second:.3f}, margin={margin:.3f}); LLM tiebreak"
            ),
        )

    # Below the medium threshold — embedding alone can't disambiguate.
    # ALWAYS escalate to LLM tiebreak. Every prompt has a domain owner;
    # the LLM (with the top candidates' routing_profile + the prompt)
    # is much better at picking the owner than embedding-cosine alone.
    # We never silently fall back to a random agent here — that path was
    # the wrong shape. The only legitimate fallback is the empty-
    # candidates case at the top of this function (embedding service down).
    if top >= thresholds.noisy:
        return GateDecision(
            action=GateAction.LLM_WEAK,
            top_score=top,
            second_score=second,
            relative_margin=margin,
            reason=(
                f"weak score {top:.3f} (margin={margin:.3f}); LLM tiebreak"
            ),
        )

    # top < noisy — embedding signal is weak. Still escalate to LLM
    # tiebreak with a wider candidate window. The LLM can read the
    # prompt's intent + the agents' routing_profile text and pick
    # correctly even when the embedding cosine-similarity is muddied
    # by numerical content (e.g. "Project Triton consideration: $441.7M
    # equity / $487M EV at 9.35x LTM EBITDA" — embedding gets confused
    # by the dollar figures, but the LLM reads "fairness-opinion
    # analysis" in the same prompt and routes correctly).
    return GateDecision(
        action=GateAction.LLM_WEAK,
        top_score=top,
        second_score=second,
        relative_margin=margin,
        reason=(
            f"low signal {top:.3f} < noisy threshold {thresholds.noisy:.3f}; "
            f"LLM tiebreak with widened candidate window"
        ),
    )


def apply_industry_bias(
    score: float,
    is_industry_match: bool,
    boost: float,
    min_base_score: float = 0.50,
) -> float:
    """
    Apply the industry-match bias (additive, gated).

    We only add the boost if the base score is already in the medium
    range (>= min_base_score). This prevents the bias from elevating
    pure noise scores into the "accept" band.

    Returns the new (possibly boosted) score, clamped at 1.0.
    """
    if not is_industry_match:
        return score
    if score < min_base_score:
        return score
    return min(1.0, score + boost)


def apply_attachment_hint_bias(
    score: float,
    is_hint_match: bool,
    boost: float,
    min_base_score: float = 0.40,
) -> float:
    """
    Apply the attachment-industry-hint bias.

    Similar to industry bias but keyed on the inferred industry from
    attached vault files. Uses a lower min_base_score since the
    attachment hint is a stronger signal than workspace industry.
    """
    if not is_hint_match:
        return score
    if score < min_base_score:
        return score
    return min(1.0, score + boost)
