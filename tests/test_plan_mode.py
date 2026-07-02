"""Phase G — Plan Mode tests.

Covers:
  * Resolution precedence (request skip / user pref / workflow / agent / auto)
  * Phase derivation (planning vs executing) from conversation history
  * Tool-list clamp during the planning phase
  * Approval-phrase detector
  * CHECKPOINT detection in assistant output
  * Prompt-block injection (planning + executing)
  * Schema acceptance: AgentSpec.plan_mode_policy + WorkflowSpec.plan_mode_policy
  * YAML coverage: designated agents are flagged "always"
  * YAML coverage: designated catalog procedures are flagged "always"
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cyrenza.agents.spec import AgentSpec
from cyrenza.models import CatalogBlock, ChatRequest, WorkflowSpec
from cyrenza.pipeline.plan_mode import (
    HEAVY_DELIVERABLES,
    PLAN_MODE_READ_TOOLS,
    clamp_tools_for_phase,
    derive_plan_phase,
    has_pending_checkpoint,
    is_user_approval,
    resolve_plan_mode,
)
from cyrenza.pipeline.prompt import build_system_prompt

REPO = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Resolution precedence
# ---------------------------------------------------------------------------


class TestResolvePlanMode:
    def test_request_skip_overrides_everything(self):
        # Even if workflow + agent both say "always", a request-level
        # skip wins outright.
        assert (
            resolve_plan_mode(
                request_skip_planning=True,
                user_pref_skip_planning=False,
                workflow_policy="always",
                agent_policy="always",
                intent_artifact_expected=True,
                workflow_deliverable_type="memo",
            )
            is False
        )

    def test_user_preference_skip(self):
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=True,
                workflow_policy="always",
                agent_policy="always",
                intent_artifact_expected=True,
                workflow_deliverable_type="memo",
            )
            is False
        )

    def test_workflow_always_overrides_agent_never(self):
        # Workflow author can hard-pin plan-mode on regardless of agent.
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy="always",
                agent_policy="never",
                intent_artifact_expected=False,
                workflow_deliverable_type=None,
            )
            is True
        )

    def test_workflow_never_overrides_agent_always(self):
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy="never",
                agent_policy="always",
                intent_artifact_expected=True,
                workflow_deliverable_type="memo",
            )
            is False
        )

    def test_agent_always_when_no_workflow(self):
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy=None,
                agent_policy="always",
                intent_artifact_expected=False,
                workflow_deliverable_type=None,
            )
            is True
        )

    def test_auto_with_heavy_deliverable_triggers_plan_mode(self):
        """Phase C (2026-05-15) — ``auto`` is complexity-aware. A heavy
        deliverable type alone no longer fires planning; it must be
        paired with at least one complexity signal (≥2 attached files,
        ≥200-char message, or routing confidence below the high tier).
        Here we exercise the heavy-deliverable + 2-attached-files path."""
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy=None,
                agent_policy="auto",
                intent_artifact_expected=False,
                workflow_deliverable_type="markup_document",
                attached_file_count=2,
            )
            is True
        )

    def test_auto_with_heavy_deliverable_alone_no_longer_fires(self):
        """Phase C — heavy deliverable WITHOUT any complexity signal
        no longer triggers planning. Pre-Phase-C this returned True;
        Phase C requires both the artifact signal AND a misframing-
        risk signal. 2026-05-19: complexity message-length threshold
        bumped 200 → 400 chars so quick framings ("summarise this")
        skip planning."""
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy=None,
                agent_policy="auto",
                intent_artifact_expected=False,
                workflow_deliverable_type="markup_document",
            )
            is False
        )

    def test_auto_without_signal_stays_off(self):
        # No artifact-expected, no heavy deliverable, "auto" everywhere
        # → plan-mode stays off (cheap chat path preserved).
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy=None,
                agent_policy="auto",
                intent_artifact_expected=False,
                workflow_deliverable_type=None,
            )
            is False
        )

    def test_auto_with_intent_artifact_triggers(self):
        """Phase C — intent signal must be paired with complexity. A
        long message (≥400 chars, post-2026-05-19) is one of the
        three Phase C complexity signals; the 200-char floor produced
        too many false-positive plans on routine "summarise this
        file" prompts."""
        long_message_chars = 450
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy=None,
                agent_policy="auto",
                intent_artifact_expected=True,
                workflow_deliverable_type=None,
                message_length_chars=long_message_chars,
            )
            is True
        )

    def test_auto_with_intent_artifact_alone_no_longer_fires(self):
        """Phase C — intent signal alone is the audit's "Plan Mode
        fires on a quick one-pager" case. Without ANY complexity
        signal, planning stays off."""
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy=None,
                agent_policy="auto",
                intent_artifact_expected=True,
                workflow_deliverable_type=None,
            )
            is False
        )

    def test_auto_low_routing_confidence_is_NOT_a_planning_trigger(self):
        """Product audit (2026-06-07) — low routing confidence ALONE no
        longer triggers planning. Low confidence is the router's problem
        to solve (pick the right specialist), not a reason to make the user
        approve a plan. With an artifact signal but NO complexity signal
        (no files, short message), a low-confidence route goes straight to
        execution — a brilliant colleague handed a clear request just does
        the work."""
        assert (
            resolve_plan_mode(
                request_skip_planning=False,
                user_pref_skip_planning=False,
                workflow_policy=None,
                agent_policy="auto",
                intent_artifact_expected=True,
                workflow_deliverable_type=None,
                routing_confidence_below_high=True,
            )
            is False
        )


# ---------------------------------------------------------------------------
# Approval phrase detection
# ---------------------------------------------------------------------------


class TestIsUserApproval:
    @pytest.mark.parametrize("text", [
        "proceed",
        "Proceed.",
        "go ahead",
        "looks good",
        "approved",
        "yes, proceed",
        "okay",
        "lgtm",
        "run it",
        "ship it",
    ])
    def test_approval_phrases(self, text):
        assert is_user_approval(text) is True

    @pytest.mark.parametrize("text", [
        "actually focus on section 4 instead",
        "wait what about employment classification",
        "proceed but also rewrite step 2 to cover X",
        "no",  # No is not approval — and we treat short refusals separately
        "hmm let me think",
        "",
        "   ",
    ])
    def test_non_approval(self, text):
        # "no" alone is short enough to NOT match the approval pattern;
        # everything else here is amendment/clarification.
        assert is_user_approval(text) is False


# ---------------------------------------------------------------------------
# Phase derivation
# ---------------------------------------------------------------------------


class TestDerivePlanPhase:
    def test_off_when_inactive(self):
        assert (
            derive_plan_phase(
                plan_mode_active=False,
                conversation_messages=[],
                current_user_message="anything",
            )
            == "off"
        )

    def test_planning_when_no_prior_plan(self):
        # Active + no prior plan in history → planning (initial turn).
        assert (
            derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=[
                    {"role": "user", "content": "Draft me a memo on X"},
                ],
                current_user_message="Draft me a memo on X",
            )
            == "planning"
        )

    def test_executing_when_plan_exists_and_user_approves(self):
        history = [
            {"role": "user", "content": "Draft me a memo"},
            {
                "role": "assistant",
                "content": (
                    "## PROPOSED PLAN\n\n"
                    "**Objective:** produce memo X\n\n"
                    "**Steps:**\n1. Read inputs\n2. Synthesize\n\n"
                    "Confirm to proceed."
                ),
            },
        ]
        assert (
            derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=history,
                current_user_message="proceed",
            )
            == "executing"
        )

    @pytest.mark.parametrize(
        "heading",
        [
            "## PROPOSED PLAN",
            "### PROPOSED PLAN",
            "#PROPOSED PLAN",
            "## **PROPOSED PLAN**",
            "**PROPOSED PLAN**",
            "## PROPOSED PLAN:",
            "## PROPOSED PLAN — Rev 2",
            "   ## PROPOSED PLAN",
            "## proposed plan",
        ],
    )
    def test_executing_tolerates_drifted_plan_heading(self, heading):
        """Regression: a model that drifts the heading (bold, ###, a
        trailing colon, fence indentation) must still be detected as a
        proposed plan so the user's "proceed" advances to executing.
        Pre-2026-05-19 the anchored regex missed all of these and the
        agent re-planned instead of executing."""
        history = [
            {"role": "user", "content": "Draft me a memo"},
            {
                "role": "assistant",
                "content": f"{heading}\n\n**Objective:** produce memo X\n",
            },
        ]
        assert (
            derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=history,
                current_user_message="Proceed",
            )
            == "executing"
        )

    def test_planning_when_user_amends_instead_of_approving(self):
        history = [
            {"role": "user", "content": "Draft me a memo"},
            {
                "role": "assistant",
                "content": "## PROPOSED PLAN\n\n**Objective:** ...",
            },
        ]
        assert (
            derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=history,
                current_user_message="actually drop step 3 and add an exhibit list",
            )
            == "planning"
        )

    def test_executing_persists_after_checkpoint_and_user_decision(self):
        """The 2026-05-11 fix: once a plan is approved, the agent stays
        in executing for the rest of the arc — CHECKPOINTs are mid-
        execution pauses, NOT triggers to re-enter planning.

        Repro of the Aurora MSA bug: user typed "proceed" once, agent
        emitted CHECKPOINT, user answered the checkpoint's decision
        question, then on the next turn the OLD logic re-entered
        planning and emitted a fresh PROPOSED PLAN. Users had to keep
        approving the same arc over and over (7 times for one
        deliverable in the Aurora case).
        """
        history = [
            {"role": "user", "content": "Draft an Aurora MSA package."},
            {
                "role": "assistant",
                "content": "## PROPOSED PLAN\n\nProduce a draft Aurora MSA...",
            },
            {"role": "user", "content": "proceed"},
            {
                "role": "assistant",
                "content": "Long execution body...\n\n## CHECKPOINT\n\nShould "
                            "I draft this as seller-protective or balanced?",
            },
        ]
        assert (
            derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=history,
                current_user_message="Draft this as a seller-protective Aurora form",
            )
            == "executing"
        )

    def test_executing_persists_across_multiple_checkpoints(self):
        """Many CHECKPOINTs in one arc — still executing, no replans."""
        history = [
            {"role": "user", "content": "Build the Aurora form package."},
            {"role": "assistant", "content": "## PROPOSED PLAN\nProduce the package..."},
            {"role": "user", "content": "proceed"},
            {"role": "assistant", "content": "Body 1\n\n## CHECKPOINT\n\nDecision 1?"},
            {"role": "user", "content": "Decision response A"},
            {"role": "assistant", "content": "Body 2\n\n## CHECKPOINT\n\nDecision 2?"},
            {"role": "user", "content": "Decision response B"},
            {"role": "assistant", "content": "Body 3\n\n## CHECKPOINT\n\nDecision 3?"},
        ]
        assert (
            derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=history,
                current_user_message="Decision response C — go with option 2",
            )
            == "executing"
        )

    def test_explicit_replan_returns_to_planning(self):
        """If the agent voluntarily emits a FRESH ## PROPOSED PLAN
        mid-arc (deliberate replan), the next turn returns to planning
        until the new plan is approved.
        """
        history = [
            {"role": "user", "content": "Draft a memo."},
            {"role": "assistant", "content": "## PROPOSED PLAN\nDo X..."},
            {"role": "user", "content": "proceed"},
            {"role": "assistant", "content": "Body\n\n## CHECKPOINT\nDecision?"},
            {"role": "user", "content": "Actually, can we change approach"},
            # Agent voluntarily replans:
            {"role": "assistant", "content": "## PROPOSED PLAN\nNew approach..."},
        ]
        # User reply to the NEW plan is not yet an approval
        assert (
            derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=history,
                current_user_message="hmm, can you also include X",
            )
            == "planning"
        )
        # But "proceed" on the new plan moves to executing
        assert (
            derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=history,
                current_user_message="proceed",
            )
            == "executing"
        )


# ---------------------------------------------------------------------------
# Tool clamp
# ---------------------------------------------------------------------------


class TestClampToolsForPhase:
    def _tools(self) -> list[dict]:
        # Mimic Anthropic tool-def shape: name + input_schema.
        # delegate_agent uses the correct registered name delegate_to_agent.
        return [
            {"name": "vault_fetch_file", "input_schema": {}},
            {"name": "vault_search", "input_schema": {}},
            {"name": "create_artifact", "input_schema": {}},
            {"name": "delegate_to_agent", "input_schema": {}},
            {"name": "remember", "input_schema": {}},
            {"name": "web_search", "input_schema": {}},
        ]

    def test_planning_phase_clamps_to_read_only(self):
        out = clamp_tools_for_phase(self._tools(), "planning")
        names = {t["name"] for t in out}
        assert "vault_fetch_file" in names
        assert "vault_search" in names
        assert "web_search" in names
        # Write tools must be gone
        assert "create_artifact" not in names
        assert "delegate_to_agent" not in names
        assert "remember" not in names

    def test_executing_phase_returns_full_toolkit(self):
        out = clamp_tools_for_phase(self._tools(), "executing")
        names = {t["name"] for t in out}
        assert names == {t["name"] for t in self._tools()}

    def test_off_phase_returns_full_toolkit(self):
        out = clamp_tools_for_phase(self._tools(), "off")
        names = {t["name"] for t in out}
        assert names == {t["name"] for t in self._tools()}

    def test_known_read_tools_in_constant(self):
        # Spot-check the canonical set so a future rename surfaces here.
        # web_fetch was renamed to web_fetch_url.
        for must_have in (
            "vault_fetch_file", "vault_search", "web_search",
            "web_fetch_url",
            "firm_knowledge_check", "calculator", "document_extract",
        ):
            assert must_have in PLAN_MODE_READ_TOOLS, (
                f"{must_have} missing from PLAN_MODE_READ_TOOLS"
            )


# ---------------------------------------------------------------------------
# Checkpoint detection
# ---------------------------------------------------------------------------


class TestHasPendingCheckpoint:
    def test_detects_checkpoint_heading(self):
        text = (
            "Here are the comps I gathered:\n\n"
            "- Comp A\n- Comp B\n- Comp C\n\n"
            "## CHECKPOINT — confirm comp set before synthesis"
        )
        assert has_pending_checkpoint(text) is True

    def test_returns_false_without_checkpoint(self):
        text = "Standard response with no checkpoint heading."
        assert has_pending_checkpoint(text) is False

    def test_returns_false_for_empty(self):
        assert has_pending_checkpoint("") is False


# ---------------------------------------------------------------------------
# Prompt block injection
# ---------------------------------------------------------------------------


class TestPromptBlockInjection:
    @pytest.fixture
    def minimal_agent_spec(self) -> dict:
        return {
            "agent_id": "test-agent",
            "name": "Test",
            "industry": "legal",
            "system_prompt": "You are a test agent.",
            "tools": [],
        }

    def test_planning_block_injected(self, minimal_agent_spec):
        prompt = build_system_prompt(
            minimal_agent_spec,
            plan_mode_phase="planning",
        )
        assert "PLAN MODE — PLANNING PHASE" in prompt
        assert "PROPOSED PLAN" in prompt
        assert "## CHECKPOINT" in prompt
        # Phase H.8 — the agent must produce a visible reading of the
        # brief BEFORE the structured plan, so the user sees that
        # the agent has actually understood the request and can
        # course-correct on the framing before committing to the plan.
        assert "PART 1 — VISIBLE READING" in prompt
        assert "PART 2 — STRUCTURED PLAN" in prompt
        # Old "structured block IS the plan" rule must be gone — it
        # was the source of the prompt-→-plan-with-no-context UX bug.
        assert "structured block IS the plan" not in prompt

    def test_executing_block_injected(self, minimal_agent_spec):
        prompt = build_system_prompt(
            minimal_agent_spec,
            plan_mode_phase="executing",
        )
        assert "PLAN MODE — EXECUTION PHASE" in prompt
        # Execution block instructs the agent to STOP at CHECKPOINT lines
        assert "## CHECKPOINT" in prompt
        assert "STOP" in prompt

    def test_no_block_when_off(self, minimal_agent_spec):
        prompt = build_system_prompt(
            minimal_agent_spec,
            plan_mode_phase="off",
        )
        assert "PLAN MODE" not in prompt

    def test_default_is_off(self, minimal_agent_spec):
        # Explicit absence of the kwarg should leave plan-mode blocks out.
        prompt = build_system_prompt(minimal_agent_spec)
        assert "PLAN MODE" not in prompt


# ---------------------------------------------------------------------------
# Schema acceptance
# ---------------------------------------------------------------------------


class TestSchemaAcceptance:
    @pytest.mark.parametrize("policy", ["auto", "always", "never"])
    def test_agent_spec_accepts_valid_policy(self, policy):
        spec = AgentSpec(
            agent_id="test",
            name="Test",
            industry="legal",
            system_prompt="x",
            few_shot_examples=[
                {"user": "u1", "response": "r1"},
                {"user": "u2", "response": "r2"},
            ],
            plan_mode_policy=policy,
        )
        assert spec.plan_mode_policy == policy

    def test_agent_spec_rejects_invalid_policy(self):
        with pytest.raises(Exception):
            AgentSpec(
                agent_id="test",
                name="Test",
                industry="legal",
                system_prompt="x",
                few_shot_examples=[
                    {"user": "u1", "response": "r1"},
                    {"user": "u2", "response": "r2"},
                ],
                plan_mode_policy="invalid",
            )

    def test_agent_spec_default_is_auto(self):
        spec = AgentSpec(
            agent_id="test",
            name="Test",
            industry="legal",
            system_prompt="x",
            few_shot_examples=[
                {"user": "u1", "response": "r1"},
                {"user": "u2", "response": "r2"},
            ],
        )
        assert spec.plan_mode_policy == "auto"

    @pytest.mark.parametrize("policy", ["auto", "always", "never"])
    def test_workflow_spec_accepts_valid_policy(self, policy):
        spec = WorkflowSpec(
            agent_id="test",
            plan_mode_policy=policy,
            catalog=CatalogBlock(
                vertical="legal",
                practice_area="litigation",
                deliverable_type="memo",
                description="x" * 200,
            ),
        )
        assert spec.plan_mode_policy == policy

    def test_workflow_spec_rejects_invalid(self):
        with pytest.raises(Exception):
            WorkflowSpec(
                agent_id="test",
                plan_mode_policy="invalid",
                catalog=CatalogBlock(
                    vertical="legal",
                    practice_area="litigation",
                    deliverable_type="memo",
                    description="x" * 200,
                ),
            )

    def test_chat_request_skip_planning_default_false(self):
        req = ChatRequest(workspace_id="ws-x")
        assert req.skip_planning is False

    def test_chat_request_skip_planning_accepts_true(self):
        req = ChatRequest(workspace_id="ws-x", skip_planning=True)
        assert req.skip_planning is True


# ---------------------------------------------------------------------------
# YAML coverage
# ---------------------------------------------------------------------------


class TestYAMLCoverage:
    # Phase C (2026-05-15) — the 10 agents that retained
    # ``plan_mode_policy: always`` after the keeper-set shrink. The
    # pre-Phase-C list mixed Phase A keepers (some of which moved to
    # ``auto`` in Phase C) with original always-pinned agents; the
    # canonical list is now the EXPECTED_ALWAYS_AGENTS frozenset in
    # ``test_plan_mode_policy_distribution.py``.
    DESIGNATED_AGENTS = (
        # Legal (5)
        "contract-review",
        "legal-hsr-filing",
        "legal-securities-counsel",
        "legal-trial-prep",
        "legal-white-collar",
        # Finance (4)
        "finance-credit-memo",
        "finance-fairness-opinion",
        "finance-pe-deal-execution",
        "finance-s1-section-drafting",
        # CRE (1)
        "cre-investment-memo",
    )

    def test_designated_agents_have_always_policy(self):
        flagged: dict[str, str] = {}
        for path in (REPO / "cyrenza" / "agents" / "definitions").rglob("*.yaml"):
            if path.parent.name.startswith("_"):
                continue
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            agent_id = (doc.get("agent_id") or "").strip()
            if not agent_id:
                continue
            policy = doc.get("plan_mode_policy")
            if policy:
                flagged[agent_id] = policy

        for agent_id in self.DESIGNATED_AGENTS:
            assert flagged.get(agent_id) == "always", (
                f"Expected {agent_id} to have plan_mode_policy: always — "
                f"got {flagged.get(agent_id)!r}"
            )

    def test_summary_judgment_motion_has_always_policy(self):
        # 2026-06 CRE-only pivot: the legal catalog was shelved under
        # catalog/_archived/ (see CLAUDE.md North Star). The deliverable still
        # exists and must retain plan_mode_policy: always so that if legal is
        # earned back the heavy-deliverable planning guard is intact — assert
        # against its current archived location.
        path = (
            REPO / "cyrenza" / "agents" / "catalog" / "_archived" / "legal"
            / "litigation" / "draft_summary_judgment_motion.yaml"
        )
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert (doc.get("spec") or {}).get("plan_mode_policy") == "always"

    def test_no_shop_review_has_always_policy(self):
        # See sibling test: legal catalog shelved to _archived/ in the
        # CRE-only pivot; the always-policy contract on this deliverable
        # is still locked in at its archived path.
        path = (
            REPO / "cyrenza" / "agents" / "catalog" / "_archived" / "legal"
            / "m_and_a" / "draft_no_shop_provision_review.yaml"
        )
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert (doc.get("spec") or {}).get("plan_mode_policy") == "always"

    def test_heavy_deliverables_constant_includes_known_types(self):
        for t in ("memo", "markup_document", "draft_agreement",
                  "application_filing", "comparative_analysis"):
            assert t in HEAVY_DELIVERABLES


class TestHeadinglessPlanFallback:
    """2026-06-10 (live smoke P0): some models write a substantive planning
    turn but skip the literal '## PROPOSED PLAN' heading. The old derivation
    anchored EXECUTING on that heading, so 'Proceed.' re-entered PLANNING
    forever — the arc was hostage to model formatting. Approval after any
    substantive assistant turn in an active arc now executes."""

    def _msgs(self, *pairs):
        return [{"role": r, "content": c} for r, c in pairs]

    def test_approval_after_headingless_assistant_turn_executes(self):
        from cyrenza.pipeline.plan_mode import derive_plan_phase
        phase = derive_plan_phase(
            plan_mode_active=True,
            conversation_messages=self._msgs(
                ("user", "Credit memo for the Atlantic Quarter facility..."),
                ("assistant", "Here is my sizing analysis and approach: DSCR binds at..."),
            ),
            current_user_message="Proceed.",
        )
        assert phase == "executing"

    def test_first_turn_approval_phrasing_still_plans(self):
        # "go ahead and produce X" as the FIRST message of an arc must not
        # skip planning — there is no assistant turn to approve yet.
        from cyrenza.pipeline.plan_mode import derive_plan_phase
        phase = derive_plan_phase(
            plan_mode_active=True,
            conversation_messages=[],
            current_user_message="go ahead and produce the credit memo",
        )
        assert phase == "planning"

    def test_replan_request_beats_headingless_approval(self):
        from cyrenza.pipeline.plan_mode import derive_plan_phase
        phase = derive_plan_phase(
            plan_mode_active=True,
            conversation_messages=self._msgs(
                ("user", "Credit memo please"),
                ("assistant", "My approach: ..."),
            ),
            current_user_message="actually wait, let's replan this",
        )
        assert phase == "planning"

    def test_headinged_plan_still_works_unchanged(self):
        from cyrenza.pipeline.plan_mode import derive_plan_phase
        phase = derive_plan_phase(
            plan_mode_active=True,
            conversation_messages=self._msgs(
                ("user", "Credit memo please"),
                ("assistant", "## PROPOSED PLAN\n\n**Objective:** memo..."),
            ),
            current_user_message="lgtm, run it",
        )
        assert phase == "executing"
