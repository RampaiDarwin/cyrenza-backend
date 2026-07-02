"""Phase G7 Phase 1 — catalog quality lint.

Static integrity checks every shipped catalog YAML must pass on every
PR. Catches the kind of drift that test_workflow_catalog_schema.py
won't — Pydantic-valid but substantively thin / inconsistent / wrong.

Specifically guards against:

  * **Procedure or house-rules thinness.** Pydantic validates the field
    is a string; this lint checks it carries enough substance to
    actually shape the agent's behaviour. A 20-character procedure
    block is technically valid but useless — and would silently
    degrade outputs.
  * **Agent-registry drift.** Catalog YAMLs pin an ``agent_id``. If
    that agent gets renamed or removed in the registry, the catalog
    procedure crashes with HTTP 424 at run time. Catching it at PR
    time prevents the demo-floor failure mode.
  * **Required-input ID collisions** within a single workflow. The run
    endpoint maps inputs by id; duplicate ids produce silent shadowing.
  * **YAML filename consistency** with the workflow_id slug tail. Helps
    auditors find a workflow on disk quickly.
  * **Procedure should reference real tools.** If the procedure tells
    the agent to call ``firm_knowledge_check``, that tool needs to
    exist in the registry. Catches typos like ``firm_knwledge_check``
    that pass schema validation but produce a NoSuchToolError at run
    time.

The Phase 2 follow-on (weekly cron, regenerate sample outputs against
the latest model, diff for drift) needs real LLM and is outside this
test's scope. This is the cheap PR-time half of the gate.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from cyrenza.workflows.catalog_loader import (
    _iter_catalog_yamls,
    _load_yaml_into_spec,
)

# Lint thresholds — calibrated against the G3 starter library so the
# bar reflects what "partner-grade" looks like in practice. Raise these
# numbers in lockstep with content quality improvements; never lower
# them silently.
MIN_DESCRIPTION_CHARS = 200
MIN_PROCEDURE_CHARS = 300
MIN_HOUSE_RULES_CHARS = 100
MIN_INTENT_CHARS = 50

# Tool names referenced in procedures must resolve to real registered
# tools. Hard-coded mirror of the registry to avoid pulling the full
# tool registry into a unit test (would require mocking + LLM config).
# Update this list when new tools land.
KNOWN_TOOL_NAMES = frozenset({
    "web_search",
    "web_fetch",
    "calculator",
    "vault_fetch_file",
    "vault_fetch_chunks",
    "vault_fetch_folder",
    "vault_search",
    "vault_analyze_folder",
    "vault_analyze_corpus",
    "vault_corpus_cluster_details",
    "vault_entity_search",
    "firm_knowledge_check",
    "capiq_query",
    "westlaw_query",
    "costar_query",
    "create_artifact",
    "document_extract",
    "delegate_agent",
    "delegate_to_agent",  # alias used in some agent YAMLs
    "artifact_preview",
    "artifact_integrity",
    "chart_generator",
    "pptx_builder",
    "remember",
    "create_watcher",
    "tool_audit",
    "batch_process",
})


def _all_catalog_files() -> list[Path]:
    return sorted(_iter_catalog_yamls())


def _all_known_agent_ids() -> set[str]:
    """Walk agents/definitions/**/*.yaml and collect every ``agent_id``.

    Avoids importing AgentRegistry (which loads embeddings + contracts);
    a string-level scan is enough for lint purposes.
    """
    import yaml as _yaml
    defs_root = (
        Path(__file__).resolve().parent.parent
        / "cyrenza" / "agents" / "definitions"
    )
    ids: set[str] = set()
    for path in defs_root.rglob("*.yaml"):
        if path.parts[-2].startswith("_"):  # _system, _archetype_references, etc.
            # System reviewers + reference specs ARE valid agent_ids if
            # explicitly named; include them.
            pass
        try:
            raw = _yaml.safe_load(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("agent_id"):
                ids.add(raw["agent_id"])
        except Exception:  # rationale: lint must not crash on a pre-existing bad YAML
            continue
    return ids


KNOWN_AGENT_IDS = _all_known_agent_ids()


@pytest.fixture(scope="module")
def catalog_files() -> list[Path]:
    files = _all_catalog_files()
    if not files:
        pytest.skip("No catalog YAMLs shipped — lint has nothing to check")
    return files


# ---------------------------------------------------------------------------
# Substance thresholds
# ---------------------------------------------------------------------------


def test_catalog_descriptions_are_substantive(catalog_files):
    """Every catalog procedure's description must be substantial enough
    to drive an FE card subtitle and give the user real signal about
    what they'll get. Short descriptions → unrun procedures."""
    thin = []
    for path in catalog_files:
        _wid, _name, spec = _load_yaml_into_spec(path)
        if len(spec.catalog.description) < MIN_DESCRIPTION_CHARS:
            thin.append((path, len(spec.catalog.description)))
    assert not thin, (
        f"Thin descriptions (< {MIN_DESCRIPTION_CHARS} chars): "
        + ", ".join(f"{p.name} [{n} chars]" for p, n in thin)
    )


def test_catalog_procedures_are_substantive(catalog_files):
    """The procedure block is the single biggest quality lever — it's
    what specialises a broad agent into a Harvey-style narrow one. A
    thin procedure means the agent falls back on its generic prompt."""
    thin = []
    for path in catalog_files:
        _wid, _name, spec = _load_yaml_into_spec(path)
        if len(spec.procedure) < MIN_PROCEDURE_CHARS:
            thin.append((path, len(spec.procedure)))
    assert not thin, (
        f"Thin procedure blocks (< {MIN_PROCEDURE_CHARS} chars): "
        + ", ".join(f"{p.name} [{n} chars]" for p, n in thin)
    )


def test_catalog_house_rules_are_substantive(catalog_files):
    """House rules are the firm-style guardrails. Empty or thin house
    rules let the model produce technically-correct but firm-non-
    standard output. Catalog procedures without house rules are unsafe
    to ship to a paying customer."""
    thin = []
    for path in catalog_files:
        _wid, _name, spec = _load_yaml_into_spec(path)
        if len(spec.house_rules) < MIN_HOUSE_RULES_CHARS:
            thin.append((path, len(spec.house_rules)))
    assert not thin, (
        f"Thin house rules (< {MIN_HOUSE_RULES_CHARS} chars): "
        + ", ".join(f"{p.name} [{n} chars]" for p, n in thin)
    )


def test_catalog_intents_are_substantive(catalog_files):
    """Spec.intent is the canonical message the pipeline sees if no
    user override. Must convey the deliverable in one or two sentences."""
    thin = []
    for path in catalog_files:
        _wid, _name, spec = _load_yaml_into_spec(path)
        if len(spec.intent) < MIN_INTENT_CHARS:
            thin.append((path, len(spec.intent)))
    assert not thin, (
        f"Thin intent (< {MIN_INTENT_CHARS} chars): "
        + ", ".join(f"{p.name} [{n} chars]" for p, n in thin)
    )


# ---------------------------------------------------------------------------
# Internal consistency
# ---------------------------------------------------------------------------


def test_catalog_required_input_ids_are_unique_per_workflow(catalog_files):
    """Run endpoint maps inputs by id — duplicate ids cause silent
    shadowing of the second by the first. The 422 validator can't see
    the duplicate at run time because the request dict already collapses."""
    violations = []
    for path in catalog_files:
        _wid, _name, spec = _load_yaml_into_spec(path)
        ids = [ri.id for ri in spec.catalog.required_inputs]
        dups = [i for i, n in Counter(ids).items() if n > 1]
        if dups:
            violations.append((path, dups))
    assert not violations, (
        "Duplicate required_input ids: "
        + "; ".join(f"{p.name} → {dups}" for p, dups in violations)
    )


def test_catalog_filename_matches_workflow_id_tail(catalog_files):
    """The slug tail of ``workflow_id`` must match the filename stem.
    Helps auditors locate a workflow on disk fast — search by
    workflow_id tail, find the file."""
    bad = []
    for path in catalog_files:
        wid, _name, _spec = _load_yaml_into_spec(path)
        # Tail = last segment after final dot
        tail_slug = wid.rsplit(".", 1)[-1].replace("-", "_")
        if path.stem != tail_slug:
            bad.append((path, wid, tail_slug))
    assert not bad, (
        "Filename ↔ workflow_id mismatch (filename stem must match "
        "workflow_id slug tail with dashes->underscores): "
        + "; ".join(
            f"{p.name} (id={w}, expected stem={t})"
            for p, w, t in bad
        )
    )


# ---------------------------------------------------------------------------
# Cross-component resolution
# ---------------------------------------------------------------------------


def test_catalog_pinned_agent_resolves_in_registry(catalog_files):
    """Catalog YAMLs pin a backing agent_id. If the agent isn't in
    the registry, ``run_catalog_procedure`` returns 424 at runtime.
    Catch it at PR time."""
    if not KNOWN_AGENT_IDS:
        pytest.skip("Could not enumerate agent ids; lint cannot run")

    unresolved = []
    for path in catalog_files:
        _wid, _name, spec = _load_yaml_into_spec(path)
        if spec.agent_id not in KNOWN_AGENT_IDS:
            unresolved.append((path, spec.agent_id))
    assert not unresolved, (
        "Catalog procedures pin agent_ids not present in the registry "
        f"(loaded {len(KNOWN_AGENT_IDS)} agents): "
        + "; ".join(
            f"{p.name} → {a!r}" for p, a in unresolved
        )
    )


def test_catalog_procedures_reference_only_real_tools(catalog_files):
    """If a procedure block tells the agent to call
    ``firm_knwledge_check`` (typo), the agent will at runtime emit
    a tool-use against a tool that doesn't exist and the loop will
    error. Walk procedure text for tool-name-shaped tokens and assert
    each resolves to a real tool."""
    import re

    # Tool names are snake_case identifiers. Our heuristic: find every
    # snake_case token of length >=8 in the procedure text and check
    # against KNOWN_TOOL_NAMES IF the token looks tool-shaped (contains
    # an underscore, all lowercase, alphanumeric+underscore). Avoids
    # false positives on prose words like "due_diligence" — those don't
    # look like tool calls in practice.
    tool_token_re = re.compile(r"\b([a-z][a-z0-9_]{6,40})\b")
    # Stop-list: common prose snake_case that's not a tool. Keep tight.
    PROSE_ALLOW = {  # noqa: N806 — deliberate in-function constant table
        "due_diligence", "data_room", "data_rooms",
        "purchase_price", "purchase_sale", "joint_instructions",
        "stock_purchase", "asset_purchase", "stockholder",
        "audit_committee", "audit_team", "credit_agreement",
        "credit_committee", "audit_deficiency",
        "credit_memo", "investment_memo", "investment_committee",
        "rent_roll", "rent_rolls", "operating_financials",
        "fairness_opinion", "fairness_opinions", "fairness_committee",
        "fixed_charge", "interest_coverage", "free_cash",
        "free_cash_flow", "leverage_ratio",
        "case_theory", "deposition_transcript",
        "documentary_evidence", "interview_summaries",
        "final_working_capital", "target_working_capital",
        "working_capital", "working_group",
        "term_sheet", "term_sheets", "definitive_agreement",
        "company_filings", "earnings_release", "prior_period",
        "prior_consensus", "house_rules", "house_position",
        "house_positions", "playbook_position", "playbook_positions",
        "non_solicitation", "non_solicit", "blue_pencil",
        "underlying_lease", "ass_assumption", "assignment_assumption",
        "covenant_breach", "covenant_breaches", "near_breach",
        "near_breaches", "covenant_compliance",
        "exclusivity_period", "due_diligence_period",
        "deposit_forfeiture", "title_objections", "title_cure",
        "risk_factors", "registration_statement",
        "pricing_supplement", "pricing_supplements",
        "underwriting_agreement", "issuer_side", "indemnification_carve",
        "carve_outs", "termination_rights", "lock_up", "lockup_scope",
        "expense_reimbursement", "force_majeure", "fairness_opinion_memo",
        "fairness_opinion_committee",
        "auto_detect", "auto_detect_query", "context_value",
        "context_overlay", "vault_file", "vault_folder", "vault_files",
        "vault_folders",
        "loan_application", "loan_application_package",
        "letter_of_intent", "submarket_comp", "comp_set",
        "asset_class", "rent_roll_summary",
        "noi_summary", "stabilised_noi",
        "audit_support", "audit_deficiency_response",
        "compare_financials", "prior_year",
        "diligence_report", "summarize_target",
        "initiation_of_coverage", "quarterly_earnings",
        "draft_markup", "draft_responses",
        "draft_credit", "draft_investment",
        "draft_disclosure", "draft_workplace", "draft_witness",
        "draft_pretrial", "draft_pricing", "draft_letter",
        "draft_rent", "compute_noi", "draft_financing",
        "draft_assignment", "draft_loan", "draft_audit",
        "draft_initiation", "draft_fairness", "draft_non",
        "draft_responses_to",
        # citation-marker tokens — appear inside procedure prose like
        # "cite via [FIRM:artifact_id:topic]" — not tool calls.
        "artifact_id", "chunk_id", "source_id", "url_hash",
        "fact_id", "consultation_id", "matter_id", "topic_id",
        "summarize_acquisition", "summarize_offering",
        "summarize_quarterly", "compare_working", "compare_registration",
        "compare_separation", "compare_financials_against",
        "identify_issues", "identify_covenant",
        "narrative_explanation",
    }

    violations = []
    for path in catalog_files:
        _wid, _name, spec = _load_yaml_into_spec(path)
        # Search for tool-name patterns. Tools are referenced bare in
        # procedure prose, e.g. "Use document_extract on the contract".
        # We look for occurrences of tokens that match real tool names
        # AND for tokens that LOOK like tool names but aren't.
        suspicious: set[str] = set()
        for match in tool_token_re.finditer(spec.procedure):
            tok = match.group(1)
            if "_" not in tok:
                continue
            if tok in KNOWN_TOOL_NAMES:
                continue
            if tok in PROSE_ALLOW:
                continue
            # Require the token to also LOOK like a tool reference —
            # heuristic: starts with a verb-shaped prefix common to
            # tools (vault_, web_, document_, firm_, capiq_, costar_,
            # westlaw_, rag_, create_, delegate_, artifact_, batch_).
            tool_prefix_hints = (
                "vault_", "web_", "document_", "firm_",
                "capiq_", "costar_", "westlaw_", "rag_",
                "create_artifact", "delegate_", "artifact_",
                "batch_", "fetch_", "search_",
            )
            if any(tok.startswith(p) for p in tool_prefix_hints):
                suspicious.add(tok)
        if suspicious:
            violations.append((path, suspicious))
    assert not violations, (
        "Procedure blocks reference tool-shaped tokens that aren't in "
        "KNOWN_TOOL_NAMES (likely typos or missing-tool refs):\n  "
        + "\n  ".join(
            f"{p.name} → {sorted(toks)}" for p, toks in violations
        )
    )


# ---------------------------------------------------------------------------
# Coverage shape — the "we have variety" CI gate
# ---------------------------------------------------------------------------


def test_catalog_minimum_coverage(catalog_files):
    """Demo-floor: at least 5 procedures spanning at least 3 deliverable
    types. 2026-06-15 (CRE refocus): the catalog is now intentionally a
    SINGLE vertical — commercial_real_estate — so the old "span ≥2
    verticals" floor was retired; the other 7 verticals live under
    catalog/_archived reversibly. The procedure-count and
    deliverable-type floors stay so the CRE gallery is still substantive.
    """
    if len(catalog_files) < 5:
        pytest.fail(
            f"Catalog has only {len(catalog_files)} procedures; floor is 5"
        )
    verticals = set()
    deliverables = set()
    for path in catalog_files:
        _wid, _name, spec = _load_yaml_into_spec(path)
        verticals.add(spec.catalog.vertical)
        deliverables.add(spec.catalog.deliverable_type)
    assert verticals == {"commercial_real_estate"}, (
        f"Catalog should be CRE-only post-refocus (currently {sorted(verticals)}); "
        "shelved verticals belong under catalog/_archived"
    )
    assert len(deliverables) >= 3, (
        f"Catalog must span ≥3 deliverable types "
        f"(currently {sorted(deliverables)})"
    )
