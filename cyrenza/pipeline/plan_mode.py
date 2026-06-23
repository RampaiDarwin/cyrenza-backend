"""Phase G — Plan Mode resolver, phase detector, and tool clamp.

Plan Mode is an *auto-detected conversation arc* — not a per-turn toggle.
The agent enters the arc when the system predicts the turn warrants
deliberate planning (intent classifier predicts artifact synthesis, OR the
workflow's deliverable_type is heavy, OR the agent / workflow opted in via
``plan_mode_policy: "always"``). The arc spans multiple turns:

  - PLANNING phase  — clarify, propose plan, await user approval/amend.
  - EXECUTING phase — follow the approved plan, halt at each CHECKPOINT.

The phase is derived from conversation history each turn — there is no
``plan_mode_active`` column on any table. The plan lives in the assistant
message stream; the user's approval lives in the user message stream;
this module reads both.

Design constraints
------------------
- No DB writes, no schema changes. State is conversation history.
- One-pass-per-turn preserved. The agent halts at CHECKPOINT markers
  by ending its turn; the next user reply resumes execution.
- Fail-soft: every detection function returns conservative defaults
  rather than raising. A misdetected phase shouldn't break the stream.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

# Read-only tools available during the PLANNING phase. Write / delegation
# tools are clamped out of the toolkit at the executor before the LLM
# request goes out, so the model can't accidentally start synthesizing
# while it's supposed to be planning.
PLAN_MODE_READ_TOOLS: frozenset[str] = frozenset({
    # Vault reads
    "vault_fetch_file",
    "vault_fetch_chunks",
    "vault_fetch_folder",
    "vault_search",
    "vault_analyze_folder",
    "vault_analyze_corpus",
    "vault_corpus_cluster_details",
    "vault_entity_search",
    # RAG + retrieval — vault_search carries semantic recall +
    # filename/metadata matching. firm_knowledge_check remains.
    "firm_knowledge_check",
    # Web
    "web_search",
    "web_fetch_url",
    # Document handling
    "document_extract",
    # Domain-native data providers (read-only by definition)
    "capiq_query",
    "westlaw_query",
    "costar_query",
    # Computation
    "calculator",
})

# Workflow deliverable_type values that warrant plan-mode by default
# under the "auto" policy. Light deliverables (extraction, issue_list,
# impact_assessment) don't trigger planning automatically.
HEAVY_DELIVERABLES: frozenset[str] = frozenset({
    "memo",
    "markup_document",
    "draft_agreement",
    "application_filing",
    "comparative_analysis",
})

# Phase C (2026-05-15) approval matcher rewrite.
#
# Pre-Phase-C: anchored regex ``^pattern$`` plus a hard
# ``len(text) > 80 → False`` gate. That rejected real approvals every
# user types in practice:
#   * "go ahead and start with the LBO model"  (>80 chars)
#   * "perfect, run it"                        (extra word before "run it")
#   * "proceed with steps 1-3"                 (>80 chars)
#   * "ok start"                               (extra word, no anchor)
#
# Phase C: word-boundary substring match in replies up to 200 chars,
# guarded by a negation regex so "don't proceed" / "not yet, stop"
# don't false-positive. Anything beyond 200 chars or carrying mixed
# signals punts to :func:`classify_user_reply_llm` (Haiku-tier, ~$0.001
# per call) for ambiguous cases — the LLM fallback is opt-in so the
# fast deterministic path stays sync.
_APPROVAL_PATTERN = re.compile(
    r"\b(?:"
    r"proceed"
    r"|continue"
    r"|go\s+ahead"
    r"|run\s+(?:it|the\s+plan)"
    r"|execute"
    r"|approved?"
    r"|looks?\s+good"
    r"|sounds?\s+good"
    r"|lgtm"
    r"|yes\s*,?\s*(?:please|proceed|go|run\s+it|do\s+it|continue)?"
    r"|confirmed?"
    r"|(?:please\s+)?ship\s+it"
    r"|let['’]?s\s+(?:go|do\s+it|start|run\s+it|proceed)"
    r"|start\s+(?:with|on)?"
    r"|begin"
    r"|do\s+it"
    r")\b",
    re.IGNORECASE,
)

# Standalone ``ok`` / ``okay`` only — these false-positive too easily
# inside longer prose ("ok, but wait — actually, redo the plan"). We
# match them only when they're effectively the whole reply.
_STANDALONE_OK_PATTERN = re.compile(
    r"^\s*(?:ok(?:ay)?|k|yep|yeah|sure|fine)"
    r"[\s\.\!,]*"
    r"(?:start|begin|go|run\s+it|do\s+it|proceed|continue)?"
    r"[\s\.\!]*$",
    re.IGNORECASE,
)

# Negation indicators that flip an apparent approval into a rejection.
# Catches "don't proceed", "not going to run it", "stop, abort",
# "wait — actually re-do the plan", "hold off on running it".
_NEGATION_PATTERN = re.compile(
    r"\b(?:"
    r"do\s+not|don['’]?t|doesn['’]?t|didn['’]?t"
    r"|stop|wait|hold|pause|cancel|abort|nope|nah"
    r"|never|skip|except|instead|rather"
    r"|hold\s+off|hold\s+on"
    r"|not\s+(?:yet|going|ready|sure|quite|exactly)"
    r")\b",
    re.IGNORECASE,
)

# Amendment / replan phrases — when the user types one of these the
# agent must re-enter PLANNING phase to revise the plan, even when a
# prior approval exists. Without this signal, mid-execution amendments
# silently fall through and the agent executes the stale plan.
_REPLAN_PATTERN = re.compile(
    r"\b(?:"
    r"re[\-\s]?plan"
    r"|redo\s+(?:the\s+)?plan"
    r"|change\s+(?:the\s+)?plan"
    r"|start\s+over"
    r"|let['’]?s\s+(?:replan|re-plan|redo|change|start\s+over)"
    r"|different\s+(?:shape|approach|plan|angle)"
    r"|actually,?\s+(?:wait|let|i|we|hold|stop|stop\s+wait)"
    r"|wait,?\s+(?:i|we|actually|let)"
    r"|on\s+second\s+thought"
    r"|scratch\s+that"
    r"|never\s+mind"
    r")\b",
    re.IGNORECASE,
)

# Amendment phrases — the user wants the plan executed AFTER specific
# changes rather than approving as-is. Catches "proceed but also
# rewrite step 2", "ok, also add Y", "approved if you swap X", and
# similar conditional-approval forms. Without this guard the broadened
# approval matcher would accept the embedded "proceed" / "ok" /
# "approved" substring even though the user asked for revisions.
_AMENDMENT_PATTERN = re.compile(
    r"\b(?:"
    r"but\s+(?:also|first|wait|let|i|we|make|add|drop|swap|rewrite|change)"
    r"|also\s+(?:add|include|rewrite|change|modify|drop|swap|cover|wait)"
    r"|rewrite|modify|tweak|adjust"
    r"|drop\s+step|add\s+step|remove\s+step|skip\s+step|swap\s+step"
    r"|instead\s+of|except\s+(?:for|that)|without\s+(?:the|step)"
    r"|before\s+(?:you|that|we|step)"
    r"|after\s+(?:you|adding|removing|adjusting)"
    r"|if\s+you\s+(?:can|also|first)"
    r"|make\s+sure\s+(?:to|that|you)"
    r")\b",
    re.IGNORECASE,
)

# Hard abort — the user wants to bail out entirely, not replan. Caller
# upstream decides what abort means (end the arc, end the turn, etc.).
_ABORT_PATTERN = re.compile(
    r"\b(?:"
    r"abort"
    r"|cancel\s+(?:that|this|the\s+plan|everything)"
    r"|forget\s+(?:it|that|this|the\s+plan)"
    r"|drop\s+it"
    r"|stop\s+(?:now|completely|everything)"
    r"|nevermind\s+all\s+of\s+this"
    r")\b",
    re.IGNORECASE,
)

# Maximum reply length we accept for deterministic fast-path matching.
# Beyond this, callers should hand off to ``classify_user_reply_llm``
# rather than trust regex on long mixed-signal prose.
_FAST_PATH_MAX_CHARS = 200

# Lines that mark the structured plan / checkpoint anchors in assistant
# output. The detector finds these in past assistant messages.
# Tolerant by design: the planning prompt shows the plan inside a fenced
# markdown block, so models drift the heading (### , **bold**, a trailing
# colon, fence indentation, "PROPOSED PLAN — Rev 2"). The pre-2026-05-19
# anchored form ``^##\s+PROPOSED\s+PLAN\s*$`` failed to match any of those,
# so ``derive_plan_phase`` found no plan and re-entered PLANNING even after
# the user typed "Proceed" — the agent re-planned instead of executing.
# Match a heading-shaped line: ≤3 leading spaces, optional 1–6 hashes and
# bold markers, then "PROPOSED PLAN" on a word boundary (trailing colon /
# revision text allowed).
_PLAN_HEADING = re.compile(
    r"^\s{0,3}(?:#{1,6}\s*)?\*{0,3}\s*PROPOSED\s+PLAN\b",
    re.MULTILINE | re.IGNORECASE,
)
_CHECKPOINT_HEADING = re.compile(
    r"^##\s+CHECKPOINT\b", re.MULTILINE | re.IGNORECASE,
)


def is_user_approval(message: str) -> bool:
    """Return True if the user message reads as approval to execute the plan.

    Phase C (2026-05-15) — broadened from the pre-Phase-C anchored
    regex + 80-char gate. Now substring-matches approval phrases in
    replies up to 200 chars, guarded by a negation check so
    ``don't proceed`` / ``not yet, stop`` don't false-positive.
    Replan / abort phrases short-circuit to False so they stay in
    PLANNING phase rather than approving by accident.

    Beyond 200 chars (very long replies) the fast path returns
    ``False`` and callers may invoke :func:`classify_user_reply_llm`
    for the LLM-tier ambiguity check.
    """
    if not message:
        return False
    text = message.strip()
    if not text:
        return False
    if len(text) > _FAST_PATH_MAX_CHARS:
        return False
    # Replan / abort / amendment intent overrides any approval phrase
    # the user also happened to type — "proceed but also rewrite step
    # 2" reads as an amendment even though it starts with "proceed";
    # "let's replan, the plan looks good" reads as a replan even though
    # it contains "looks good".
    if _REPLAN_PATTERN.search(text) or _ABORT_PATTERN.search(text):
        return False
    if _AMENDMENT_PATTERN.search(text):
        return False
    if _NEGATION_PATTERN.search(text):
        return False
    if _APPROVAL_PATTERN.search(text):
        return True
    # ``ok`` / ``okay`` / ``yep`` only count as approval when they're
    # effectively the entire reply — anchored match.
    if _STANDALONE_OK_PATTERN.match(text):
        return True
    return False


def is_user_replan_request(message: str) -> bool:
    """Phase C (2026-05-15) — return True if the user message asks to
    revise the existing plan rather than execute it.

    Triggers re-entry into PLANNING phase even when a prior approval
    exists in conversation history. Without this signal, mid-execution
    amendments silently fall through and the agent executes the stale
    plan, ignoring the user's correction.

    Phrase set covers ``replan`` / ``redo the plan`` / ``change the
    plan`` / ``start over`` / ``let's replan`` / ``different shape`` /
    ``actually, wait`` / ``on second thought`` / ``scratch that`` /
    ``never mind``.
    """
    if not message:
        return False
    text = message.strip()
    if not text:
        return False
    if len(text) > _FAST_PATH_MAX_CHARS:
        return False
    return bool(_REPLAN_PATTERN.search(text))


def is_user_abort_request(message: str) -> bool:
    """Phase C (2026-05-15) — return True if the user wants to bail
    out of the plan entirely (distinct from a replan)."""
    if not message:
        return False
    text = message.strip()
    if not text:
        return False
    if len(text) > _FAST_PATH_MAX_CHARS:
        return False
    return bool(_ABORT_PATTERN.search(text))


async def classify_user_reply_llm(
    message: str,
    *,
    plan_excerpt: str = "",
    model_router=None,
) -> dict[str, bool]:
    """Phase C (2026-05-15) — LLM-tier fallback classifier for long /
    ambiguous user replies that the fast deterministic path can't
    resolve. Returns ``{"approval": bool, "replan": bool, "abort": bool}``.

    Haiku-tier call (~$0.001) — the cost is bounded because we only
    reach here when ``len(text) > 200`` chars AND the structural plan
    arc is active. Callers that don't want to pay the latency may
    skip this and treat unresolved replies as PLANNING by default,
    which is the conservative legacy behaviour.

    ``model_router`` is the LLM dispatcher — passed in so the helper
    stays test-friendly. When ``None`` the classifier falls back to
    the deterministic heuristics and returns the best-effort verdict.
    """
    fast_path = {
        "approval": is_user_approval(message),
        "replan": is_user_replan_request(message),
        "abort": is_user_abort_request(message),
    }
    if model_router is None:
        return fast_path
    text = (message or "").strip()
    if not text:
        return {"approval": False, "replan": False, "abort": False}
    prompt = (
        "Classify the user's reply to a Cyrenza specialist's proposed "
        "plan. Return ONLY a JSON object with three boolean keys:\n"
        "  approval  — user wants the plan executed as-is\n"
        "  replan    — user wants the plan revised before execution\n"
        "  abort     — user wants to stop the planning arc entirely\n"
        "\n"
        "At most one should be true. If the reply is purely a "
        "clarifying question or context, return all three as false.\n"
        "\n"
        f"Proposed plan excerpt (may be empty):\n{plan_excerpt[:1500]}\n"
        f"\nUser reply:\n{text[:1500]}\n"
        "\nJSON:"
    )
    try:
        verdict = await model_router.classify(prompt)
    # rationale: classifier best-effort; fall back to fast-path heuristics on any LLM failure
    except Exception:
        return fast_path
    if not isinstance(verdict, dict):
        return fast_path
    return {
        "approval": bool(verdict.get("approval", False)),
        "replan": bool(verdict.get("replan", False)),
        "abort": bool(verdict.get("abort", False)),
    }


def resolve_plan_mode(
    *,
    request_skip_planning: bool,
    user_pref_skip_planning: bool,
    workflow_policy: str | None,
    agent_policy: str,
    intent_artifact_expected: bool,
    workflow_deliverable_type: str | None,
    attached_file_count: int = 0,
    message_length_chars: int = 0,
    routing_confidence_below_high: bool = False,
) -> bool:
    """Decide whether plan mode is active for this turn.

    Precedence (top wins):
      1. User opt-out wins outright (request flag OR user preference).
      2. Workflow policy "always" / "never" overrides agent policy.
      3. Agent policy "always" / "never".
      4. "auto" — complexity-gated trigger (Phase C, 2026-05-15).

    The Phase C ``auto`` rule is the audit's primary fix for "Plan
    Mode fires on too many simple turns": an artifact-shaped intent
    alone is not enough; we ALSO require at least one complexity
    signal (≥2 attached vault files, message ≥200 chars, or routing
    confidence below the high-confidence tier). A casual "compare
    options A and B" turn on an ``auto`` agent now skips planning
    even though the intent classifier predicts an artifact.

    Pre-Phase-C any artifact-expected turn entered planning,
    training users to skip-plan by default and defeating the guard
    for the deliverables that genuinely needed it.
    """
    if request_skip_planning or user_pref_skip_planning:
        return False

    policy = (workflow_policy or "").strip().lower() or agent_policy.strip().lower()
    if policy == "always":
        return True
    if policy == "never":
        return False

    # "auto" — artifact signal + complexity gate must both fire.
    artifact_signal = (
        intent_artifact_expected
        or (
            workflow_deliverable_type
            and workflow_deliverable_type in HEAVY_DELIVERABLES
        )
    )
    if not artifact_signal:
        return False

    # Complexity gate — at least one signal of misframing risk.
    # Thresholds tuned so a one-line "draft a quick one-pager" goes
    # straight to execution while a multi-document, multi-paragraph
    # ambiguous request still hits planning.
    if attached_file_count >= 2:
        return True
    # 2026-05-19 — message-length threshold raised 200 → 400 chars.
    # The pre-2026-05-19 200-char floor pulled almost every
    # "summarise this attached file" turn into PLANNING because users
    # routinely write a 1-2 sentence framing (~200 chars) before
    # attaching a file. That trained users to read the proposed plan
    # as "the agent is refusing to do the work". 400 chars lets the
    # quick framing pass straight to execution while still catching
    # the long, multi-paragraph briefs that genuinely warrant a plan.
    if message_length_chars >= 400:
        return True
    # 2026-06-07 (product audit) — routing confidence is NO LONGER a
    # planning trigger. Low routing confidence is the ROUTER's problem to
    # solve (pick the right specialist); it is not a reason to make the user
    # approve a plan. Firing PLANNING on a clear, short request just because
    # the embedding score was middling was pure friction — a brilliant
    # colleague handed a Form 10-K just does the work. The 10-K in the
    # baseline diagnosis auto-planned for exactly this reason (it routed at
    # 0.438 "low"). ``routing_confidence_below_high`` is kept in the
    # signature for caller compatibility but is intentionally unused.
    _ = routing_confidence_below_high
    return False


def _extract_text(content: Any) -> str:
    """Flatten an Anthropic content-block list (or plain str) into text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            b.get("text", "") for b in content
            if isinstance(b, dict) and b.get("type") == "text"
        )
    return ""


def derive_plan_phase(
    *,
    plan_mode_active: bool,
    conversation_messages: Iterable[dict[str, Any]],
    current_user_message: str,
) -> str:
    """Return one of "off" | "planning" | "executing".

    Once a plan has been approved within this conversation arc, the
    agent stays in ``executing`` for ALL subsequent turns of the arc —
    CHECKPOINTs are mid-execution pauses, NOT triggers to re-enter
    planning. A new PLANNING phase only fires when:

      * no plan has been proposed yet for this arc, OR
      * the latest user message reads as a replan request (Phase C
        addition, 2026-05-15) — even with a prior approval in
        history, "let's replan" / "actually, wait" / "scratch that"
        re-enters PLANNING so the agent revises the plan rather than
        executing the stale one.

    Decision tree:

      1. Walk history to find the most-recent ``## PROPOSED PLAN`` in
         an assistant message.
      2. If no plan ever proposed → ``planning`` (arc just started).
      3. If the latest user message is a replan request → ``planning``
         regardless of prior approval (Phase C).
      4. If a plan exists, walk FORWARD from that plan looking for an
         approval message in any subsequent user turn (or the current
         user message itself). If found → ``executing``. If not →
         ``planning`` (still awaiting approval).

    Why this shape: the prior implementation re-entered planning on
    every turn that ended with ``## CHECKPOINT`` because it treated
    checkpoint markers and plan markers identically. That forced
    users to "approve" the plan over and over for the same arc —
    7 proceed-clicks for one Aurora MSA + 2 riders. Plan mode is
    meant to be one clarify-and-confirm at the start of an arc;
    CHECKPOINTs handle in-flight decisions without re-planning. The
    Phase C replan signal closes the corollary gap: amendments
    couldn't re-trigger planning, so users had to abandon the
    conversation and start over to change direction.

    ``conversation_messages`` is the message list passed to the LLM —
    a list of dicts with ``role`` and ``content`` keys, in chronological
    order. Both old and new content shapes are tolerated.
    """
    if not plan_mode_active:
        return "off"

    msgs = list(conversation_messages or ())

    # Step 1 — locate the most-recent PROPOSED PLAN in assistant history.
    most_recent_plan_idx: int | None = None
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        if _PLAN_HEADING.search(_extract_text(m.get("content"))):
            most_recent_plan_idx = i
            break

    # Step 2 — no plan ever proposed for this arc.
    if most_recent_plan_idx is None:
        # 2026-06-10 (live smoke, P0): deadlock-proof fallback. Some
        # models write a perfectly good planning turn but skip the
        # literal "## PROPOSED PLAN" heading — the old rule then kept
        # the arc in PLANNING forever ("Proceed." could never reach
        # EXECUTING because step 4 anchors on the heading). When plan
        # mode is active, the user replies with an approval, and a
        # substantive assistant turn already exists in the arc, treat
        # that turn as the de-facto plan: the user approved what the
        # assistant proposed, whatever heading it carried.
        has_prior_assistant = any(
            isinstance(m, dict)
            and m.get("role") == "assistant"
            and _extract_text(m.get("content")).strip()
            for m in msgs
        )
        if (
            has_prior_assistant
            and not is_user_replan_request(current_user_message)
            and is_user_approval(current_user_message)
        ):
            return "executing"
        return "planning"

    # Step 3 (Phase C) — the latest user message is a replan request.
    # Overrides any prior approval so amendments re-enter planning.
    if is_user_replan_request(current_user_message):
        return "planning"

    # Step 4 — has the user approved this plan, either in a past turn
    # or in the current message?
    for j in range(most_recent_plan_idx + 1, len(msgs)):
        m = msgs[j]
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        if is_user_approval(_extract_text(m.get("content"))):
            return "executing"

    if is_user_approval(current_user_message):
        return "executing"

    # Plan exists, no approval yet — still in planning.
    return "planning"


def clamp_tools_for_phase(
    tool_defs: list[dict[str, Any]] | None,
    phase: str,
) -> list[dict[str, Any]]:
    """Return a filtered tool definition list for the given phase.

    During the PLANNING phase only read-only tools are made available to
    the model. During EXECUTING the full toolkit is restored. OFF returns
    the input unchanged.
    """
    if not tool_defs:
        return []
    if phase != "planning":
        return list(tool_defs)
    out: list[dict[str, Any]] = []
    for tool in tool_defs:
        name = tool.get("name") or tool.get("tool_id") or ""
        if name in PLAN_MODE_READ_TOOLS:
            out.append(tool)
    return out


def has_pending_checkpoint(assistant_text: str) -> bool:
    """Return True if the assistant's final visible text ends at a
    `## CHECKPOINT` marker — indicating the agent has halted mid-execution
    and is waiting on the user. Picked up by the turn finalizer to set
    `awaiting_checkpoint_confirmation` on the SSE message_delta.
    """
    if not assistant_text:
        return False
    return bool(_CHECKPOINT_HEADING.search(assistant_text))
