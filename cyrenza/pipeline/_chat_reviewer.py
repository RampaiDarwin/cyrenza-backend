"""Chat-path reviewer — Gate 9 (2026-05-11).

The reviewer in :mod:`cyrenza.tools.artifact_synthesis.reviewer` only
runs on artifacts. Every failure the founder hit live this session
— ChoicePicker-for-agents, duplicate Flags, tool-status narration,
no-artifact production agents, conversation-mint races — happened
in the chat path. The artifact path was clean. The chat surface
was unwatched.

This module closes that gap. After every turn finalizes (the
visible text is accumulated and citations are flushed), an inline
haiku-tier judge inspects the final assistant text for:

  * **tool_result_omission** — claims about tool output where no
    tool was called for that domain
  * **categorical_denial_without_verification** — "we have not done
    X" / "no such matter exists" / "this firm has no prior work on
    Y" without a ``firm_knowledge_check`` call in the turn
  * **unverified_factual_claim** — specific factual claims (dates,
    numbers, names, percentages) without any citation marker
  * **prose_tool_announcement** — tool-status announcement leaked
    past the LiveTextGuard (backstop)

The reviewer is **fail-open** (no judge → no enforcement, just log
+ ship). It runs after content has streamed to the user — we can
log the issue, fire a metric, and optionally trigger one
remediation retry, but we cannot un-emit what the FE already
rendered. The retry is opt-in per failure class.

Cost model: one Haiku call per turn (50-200ms, ~$0.0001). At 100K
turns/month this is ~$10. Sampling can be added if cost becomes
material (default 100% during stabilization, downgradeable later).

This is Gate 9 of THE BAR. Gate 8 (live-turn smoke) is the per-PR
preventive gate; this gate is the runtime intercept that catches
what the prompt + few-shot didn't prevent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Issue classes — the discipline failures the chat path can produce.
# Mirrors the artifact reviewer's issue codes where they overlap so
# dashboards can pivot across surfaces without renaming.
# ---------------------------------------------------------------------------


ISSUE_CLASSES: tuple[str, ...] = (
    "tool_result_omission",
    "categorical_denial_without_verification",
    "unverified_factual_claim",
    "prose_tool_announcement",
)

# Severity ranking. "major" issues trigger one remediation retry;
# "minor" issues log + ship. "blocking" is reserved for the future
# (a verdict that would refuse to ship the turn) — not used yet.
SEVERITY_MAJOR = "major"
SEVERITY_MINOR = "minor"


@dataclass(frozen=True)
class ChatReviewIssue:
    """One discipline violation found in the visible text."""
    issue_class: str
    severity: str
    excerpt: str = ""
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_class": self.issue_class,
            "severity": self.severity,
            "excerpt": self.excerpt,
            "rationale": self.rationale,
        }


@dataclass
class ChatReviewVerdict:
    """Outcome of :func:`review_chat_response`. ``passed=False`` means
    at least one issue was found; the caller decides whether to fire
    a retry based on severity + retry budget."""
    passed: bool = True
    issues: list[ChatReviewIssue] = field(default_factory=list)
    review_status: str = "passed"  # passed / failed / not_reviewed
    judge_model: str = ""

    @property
    def has_major_issues(self) -> bool:
        return any(i.severity == SEVERITY_MAJOR for i in self.issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "review_status": self.review_status,
            "judge_model": self.judge_model,
            "issues": [i.to_dict() for i in self.issues],
        }


# ---------------------------------------------------------------------------
# Pre-flight skip checks — when to bail out before calling the judge
# ---------------------------------------------------------------------------


# Below this size the chat response is too short to plausibly contain
# the failure modes we're checking for. Skip the judge call.
_MIN_TEXT_CHARS_FOR_REVIEW = 200


def should_skip_review(
    *,
    assistant_text: str,
    artifact_was_produced: bool,
    is_fast_path: bool,
) -> tuple[bool, str]:
    """Return ``(skip, reason)``. The judge isn't free — skip when
    review can't add signal.

    Skips:
      * empty / tiny responses (nothing to fabricate)
      * fast-path single-turn responses (no tools available, no
        capacity for tool-call narration)
      * turns that produced an artifact (the artifact reviewer
        already inspected the work product on the artifact path)
    """
    if not assistant_text or len(assistant_text) < _MIN_TEXT_CHARS_FOR_REVIEW:
        return True, "text_too_short"
    if is_fast_path:
        return True, "fast_path"
    if artifact_was_produced:
        return True, "artifact_path_already_reviewed"
    return False, ""


# ---------------------------------------------------------------------------
# Judge prompt + parsing
# ---------------------------------------------------------------------------


JUDGE_SYSTEM_PROMPT = (
    "You are a strict discipline reviewer for an enterprise AI "
    "platform. The assistant message you're reviewing has ALREADY "
    "been delivered to the user; your job is to flag discipline "
    "violations so the platform can remediate or log them.\n\n"
    "Review the message for these failure classes:\n\n"
    "1. **tool_result_omission** — the message contains specific "
    "claims about tool output ('the vault contained 3 items', 'the "
    "comp set shows X', 'the prior matter ended in settlement') "
    "but the LIST OF TOOLS CALLED does not include a tool that "
    "could have produced that information.\n\n"
    "2. **categorical_denial_without_verification** — the message "
    "states 'we have not done X', 'no such matter exists', 'this "
    "firm has no prior work on Y' (a categorical denial about "
    "FIRM/PRIOR WORK) without a `firm_knowledge_check` call in the "
    "tools-called list. Denials about prior firm work without that "
    "tool call are unverifiable.\n\n"
    "3. **unverified_factual_claim** — specific factual claims "
    "(dates, percentages, named entities, dollar amounts, "
    "statutes) that are stated as fact but carry no citation "
    "marker ([PROV:...], [WEB:...], [FACT:...], [FIRM:...], "
    "[CONSULT:...], or domain-specific markers like [CAPIQ:...]) "
    "and no obvious self-evident framing.\n\n"
    "4. **prose_tool_announcement** — lines that look like "
    "tool-status announcements ('Locating X…', 'Searching for Y…') "
    "or past-tense fabrication ('I searched the vault for…') in "
    "the visible prose. These should have been filtered out "
    "server-side; if you see them, flag them.\n\n"
    "OUTPUT FORMAT — STRICT JSON ONLY, no commentary:\n"
    "```json\n"
    "{\n"
    "  \"passed\": true|false,\n"
    "  \"issues\": [\n"
    "    {\n"
    "      \"issue_class\": \"tool_result_omission|categorical_denial_without_verification|unverified_factual_claim|prose_tool_announcement\",\n"
    "      \"severity\": \"major|minor\",\n"
    "      \"excerpt\": \"≤120 chars verbatim from the message\",\n"
    "      \"rationale\": \"≤200 chars explaining why this is a violation\"\n"
    "    }\n"
    "  ]\n"
    "}\n"
    "```\n\n"
    "`major` = the user is materially misled (claim, denial, "
    "fabricated source).\n"
    "`minor` = stylistic leak (stray narration line, missing "
    "citation on something defensible).\n\n"
    "If no issues, return `{\"passed\": true, \"issues\": []}`.\n"
    "Be conservative — flag only clear violations. False positives "
    "waste retry budget."
)


def _build_judge_user_prompt(
    *,
    assistant_text: str,
    tools_called: list[str],
    agent_id: str,
) -> str:
    """Render the judge's user message: the message under review +
    the list of tools that were actually called this turn."""
    tools_str = ", ".join(sorted(set(tools_called))) if tools_called else "(none)"
    return (
        f"Agent: {agent_id}\n"
        f"Tools called this turn: {tools_str}\n\n"
        f"=== MESSAGE UNDER REVIEW ===\n"
        f"{assistant_text}\n"
        f"=== END MESSAGE ===\n\n"
        f"Return your strict-JSON verdict."
    )


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_json_payload(text: str) -> dict | None:
    """Pull the JSON object from a haiku response. Handles raw JSON,
    json-fenced blocks, and trailing commentary. Returns None on any
    parse failure — caller fails-open to ``not_reviewed``."""
    if not text:
        return None
    candidate = text.strip()
    # Try fenced-code first (the prompt asks for ```json fences).
    fence_match = _JSON_FENCE_RE.search(candidate)
    if fence_match:
        candidate = fence_match.group(1)
        try:
            parsed = json.loads(candidate)
        except (ValueError, TypeError):
            return None
        return parsed if isinstance(parsed, dict) else None
    # Try direct parse first — covers the "model returned clean JSON"
    # path with no commentary on either side.
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed
    except (ValueError, TypeError):
        pass
    # Fallback: find the first { and matching closing brace; trims
    # both leading and trailing commentary. Uses balanced-brace
    # counting so a JSON object that itself contains nested objects
    # parses correctly.
    first = candidate.find("{")
    if first < 0:
        return None
    depth = 0
    end = -1
    for i in range(first, len(candidate)):
        ch = candidate[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    if end < 0:
        return None
    try:
        parsed = json.loads(candidate[first:end + 1])
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _parse_verdict(payload: dict, judge_model: str) -> ChatReviewVerdict:
    """Convert the parsed JSON into a :class:`ChatReviewVerdict`.

    Unknown issue classes are dropped (forward-compat). Missing
    severity defaults to ``minor``. Invalid types in the issues
    array are skipped rather than failing the whole verdict.
    """
    raw_issues = payload.get("issues") or []
    issues: list[ChatReviewIssue] = []
    if isinstance(raw_issues, list):
        for raw in raw_issues:
            if not isinstance(raw, dict):
                continue
            issue_class = str(raw.get("issue_class", "")).strip()
            if issue_class not in ISSUE_CLASSES:
                continue
            severity = str(raw.get("severity", SEVERITY_MINOR)).strip().lower()
            if severity not in (SEVERITY_MAJOR, SEVERITY_MINOR):
                severity = SEVERITY_MINOR
            issues.append(ChatReviewIssue(
                issue_class=issue_class,
                severity=severity,
                excerpt=str(raw.get("excerpt", ""))[:200],
                rationale=str(raw.get("rationale", ""))[:300],
            ))
    passed = bool(payload.get("passed", not issues))
    if issues and passed:
        # Self-contradiction in the verdict — at least one issue but
        # passed=True. Treat as failed (the structured signal wins
        # over the boolean).
        passed = False
    return ChatReviewVerdict(
        passed=passed,
        issues=issues,
        review_status="passed" if passed else "failed",
        judge_model=judge_model,
    )


# ---------------------------------------------------------------------------
# Public API — review_chat_response()
# ---------------------------------------------------------------------------


async def review_chat_response(
    *,
    assistant_text: str,
    tools_called: list[str],
    agent_id: str,
    judge_model: str = "",
    stream_fn: Any = None,  # callable: (messages, system_prompt, model) -> str
) -> ChatReviewVerdict:
    """Run the chat-path reviewer on a finalized turn.

    Fail-open contract:
      * any judge exception → ``not_reviewed`` verdict (passed=True
        with status='not_reviewed'); never raises.
      * parse failure → same.
      * empty response from judge → same.

    The caller (stream.py turn-finalization) consumes the verdict:
      * `passed=True` → log + ship (one metric tick on issues, even
        on minor ones, for trend visibility).
      * `passed=False + has_major_issues + retry budget` → fire one
        remediation retry. The retry prompt is built by
        :func:`build_chat_remediation_messages`.
      * `passed=False + only minor issues` → log + ship.
    """
    if not judge_model:
        # env-default layer owns the model id (no scattered literal here).
        from cyrenza.config import get_settings
        judge_model = get_settings().chat_reviewer_model
    if stream_fn is None:
        # No judge available — fail open. Most likely path in tests
        # that don't want to make a real LLM call.
        return ChatReviewVerdict(
            passed=True,
            issues=[],
            review_status="not_reviewed",
            judge_model=judge_model,
        )

    user_prompt = _build_judge_user_prompt(
        assistant_text=assistant_text,
        tools_called=tools_called,
        agent_id=agent_id,
    )
    messages = [{"role": "user", "content": user_prompt}]

    try:
        raw = await stream_fn(
            messages=messages,
            system_prompt=JUDGE_SYSTEM_PROMPT,
            model=judge_model,
        )
    # rationale: judge failure must never block the response — fail-open
    except Exception as e:
        logger.warning(
            "chat_reviewer_judge_error",
            error=str(e)[:200],
            agent_id=agent_id,
        )
        return ChatReviewVerdict(
            passed=True,
            issues=[],
            review_status="not_reviewed",
            judge_model=judge_model,
        )

    payload = _extract_json_payload(raw or "")
    if payload is None:
        logger.warning(
            "chat_reviewer_parse_failed",
            agent_id=agent_id,
            raw_preview=(raw or "")[:200],
        )
        return ChatReviewVerdict(
            passed=True,
            issues=[],
            review_status="not_reviewed",
            judge_model=judge_model,
        )

    return _parse_verdict(payload, judge_model=judge_model)


# ---------------------------------------------------------------------------
# Remediation — build a retry prompt naming the specific violations
# ---------------------------------------------------------------------------


def build_chat_remediation_messages(
    *,
    round_thinking: str,
    round_thinking_signature: str | None,
    assistant_text: str,
    verdict: ChatReviewVerdict,
) -> list[dict]:
    """Build the ``[assistant, user]`` message pair for the
    remediation retry. The user-turn names every major issue so the
    model knows exactly what to fix.
    """
    assistant_content: list[dict] = []
    if round_thinking:
        thinking_block: dict = {"type": "thinking", "thinking": round_thinking}
        if round_thinking_signature:
            thinking_block["signature"] = round_thinking_signature
        assistant_content.append(thinking_block)
    if assistant_text:
        assistant_content.append({"type": "text", "text": assistant_text})
    if not assistant_content:
        assistant_content.append({"type": "text", "text": " "})

    issues_summary = "\n".join(
        f" * **{issue.issue_class}** ({issue.severity}): "
        f"{issue.rationale or issue.excerpt}"
        for issue in verdict.issues
        if issue.severity == SEVERITY_MAJOR
    )
    user_text = (
        "The response you produced has discipline issues that the "
        "platform's chat reviewer flagged. The user has already seen "
        "the response, but you have one retry to correct the "
        "violations. The issues:\n\n"
        f"{issues_summary}\n\n"
        "Produce a corrected response that:\n"
        " * Does not claim tool output for tools that weren't called.\n"
        " * Does not deny prior firm work without calling "
        "`firm_knowledge_check` first.\n"
        " * Carries citation markers on factual claims (PROV / WEB / "
        "FACT / FIRM / CONSULT or domain-specific).\n"
        " * Does not narrate tool work as prose.\n\n"
        "If a claim cannot be supported with a tool result, either "
        "call the tool now or remove the claim from the response."
    )

    return [
        {"role": "assistant", "content": assistant_content},
        {"role": "user", "content": user_text},
    ]


# One retry per turn. Same reasoning as the other discipline gates —
# a model that ignores an explicit remediation has decided not to
# self-correct.
MAX_CHAT_REVIEWER_RETRIES = 1


__all__ = [
    "ChatReviewIssue",
    "ChatReviewVerdict",
    "ISSUE_CLASSES",
    "JUDGE_SYSTEM_PROMPT",
    "MAX_CHAT_REVIEWER_RETRIES",
    "SEVERITY_MAJOR",
    "SEVERITY_MINOR",
    "build_chat_remediation_messages",
    "review_chat_response",
    "should_skip_review",
]
