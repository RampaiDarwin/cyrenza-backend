#!/usr/bin/env python3
"""
inject_produces.py — populate the `produces:` field on every active
industry agent YAML.

This is a one-time data-engineering pass to make the agent → artifact
mapping EXPLICIT in the YAML, replacing the runtime heuristic the
Workforce Catalog uses today (which inferred pairings from string
overlap between agent_id/tags and template_spec ids).

How the deriver works
---------------------
For each agent, we score every artifact in the agent's vertical
catalog (plus cross-vertical generics) using a token-overlap model:

  • Tokenise agent_id, agent name, and tags.
  • Tokenise artifact_id and artifact name.
  • Score = |intersection| of meaningful tokens
           + 0.75 if the agent_id appears as a substring of the
             artifact_id (or vice versa)
           + 0.50 if any of the agent's tags appear as a substring
             of the artifact_id.

Top N (default 5) artifacts above a confidence floor are written to
the agent's `produces:` block. Agents that match nothing get an empty
list and a TODO comment for human review.

The script is idempotent: running it again will compute the same set
and (using ruamel.yaml's round-trip mode) write the same diff. After
the initial pass humans should curate the list manually — the CI gate
in tests/test_agent_produces_resolves.py guards against drift.

Usage
-----
    python scripts/website/inject_produces.py            # dry-run report
    python scripts/website/inject_produces.py --write    # write back
    python scripts/website/inject_produces.py --agent X  # one agent only
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML

# Locate the repo root from this script.
REPO = Path(__file__).resolve().parents[2]
AGENT_ROOT = REPO / "cyrenza" / "agents" / "definitions"
CATALOG_ROOT = REPO / "cyrenza" / "tools" / "artifact_synthesis" / "catalog"
TEMPLATE_SPECS = REPO / "cyrenza" / "tools" / "artifact_synthesis" / "template_specs"

VERTICALS = [
    "legal", "finance", "insurance",
    "commercial_real_estate", "residential_real_estate",
    "consulting", "marketing", "business",
]

STOP_TOKENS = {
    "and", "the", "for", "agent", "ops", "specialist",
    "v3", "by", "of", "with", "from", "into", "onto", "across",
}

# Industry tokens that are meaningless WITHIN their own vertical (every
# legal artifact has "legal" in it; that overlap is noise). Used as a
# secondary stop list scoped to the agent's industry.
INDUSTRY_TOKENS = {
    "legal":                   {"legal"},
    "finance":                 {"finance", "financial"},
    "insurance":               {"insurance"},
    "commercial_real_estate":  {"cre", "commercial", "real", "estate"},
    "residential_real_estate": {"residential", "real", "estate", "home"},
    "consulting":              {"consulting"},
    "marketing":               {"marketing"},
    "business":                {"business"},
}

# Curated overrides for agents whose names use different vocabulary
# than their artifacts. The deriver still runs; whatever it produces
# is UNIONED with these. Keys are agent_id, values are produces lists.
MANUAL_OVERRIDES: dict[str, list[str]] = {
    # Finance
    "cost-analysis": ["cost_breakdown_analysis", "consulting_pricing_strategy_memo"],
    "finance-convertibles": ["convertible_securities_memo", "memo"],
    "financial-reporting": ["flash_report", "periodic_securities_report_memo",
                            "fpa_plan"],
    "portfolio-intelligence": ["portfolio_review_memo", "asset_management_report"],
    # Residential
    "residential-client-advisory": ["buyer_counseling_memo",
                                     "relocation_referral_package"],
    "residential-deal-evaluation": ["offer_strategy_memo",
                                     "buyer_counseling_memo"],
    "residential-housing-market": ["farm_area_market_report",
                                    "market_study_memo"],
    "residential-mortgage-research": ["mortgage_pre_approval_review",
                                       "mortgage_scenario_analysis"],
    "residential-transaction-research": ["closing_checklist",
                                          "closing_timeline_memo"],
    # Consulting
    "organizational-planning": ["org_design_document", "org_redesign_memo"],
    "stakeholder-research": ["stakeholder_map", "change_story_narrative"],
    "strategy-development": ["strategic_recommendation",
                             "growth_strategy_memo", "gtm_strategy_memo"],
    "transformation-research": ["transformation_roadmap",
                                 "operating_model_design"],
    # Marketing
    "content-analysis": ["content_strategy", "content_calendar"],
    "growth-intelligence": ["growth_model", "growth_strategy_memo"],
    "media-spend": ["media_plan", "performance_report_marketing"],
    "performance-insights": ["performance_report_marketing", "kpi_scorecard_memo"],
    "positioning-analysis": ["positioning_doc", "messaging_architecture"],
    "segmentation-research": ["customer_segmentation_study", "segmentation_study"],
    "trend-intelligence": ["industry_study", "market_study_memo"],
    # Business
    "business-intelligence": ["kpi_scorecard_memo", "performance_report",
                              "quarterly_business_review"],
    "business-program-portfolio": ["program_portfolio_memo", "project_charter",
                                    "steering_committee_update"],
    "business-research": ["business_case_memo", "memo"],
    "client-support": ["client_proposal", "rfp_response"],
    "compliance-intelligence": ["compliance_memo", "regulatory_compliance_memo"],
    "hr-talent-management": ["talent_review", "compensation_review_memo",
                              "hr_policy"],
    "operations-analysis": ["operational_review", "current_state_assessment"],
    "process-improvement": ["process_documentation",
                             "standard_operating_procedure"],
    "procurement-research": ["procurement_analysis", "rfp_document"],
}


@dataclass
class Artifact:
    aid: str           # template_spec filename stem (= artifact_type)
    name: str          # human label
    industry: str      # which vertical's catalog declares it
    tokens: set[str]   # pre-computed match tokens


# ----- token utilities -------------------------------------------------
def tok(s: str) -> set[str]:
    """Lowercase a string and split into meaningful tokens."""
    return {t for t in re.split(r"[_\-\s]+", s.lower())
            if len(t) >= 3 and t not in STOP_TOKENS}


def loadable_yaml() -> YAML:
    """Round-trip YAML preserving comments, ordering, and styles."""
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096        # don't reflow long lines
    y.indent(mapping=2, sequence=2, offset=0)
    return y


# ----- catalogs --------------------------------------------------------
def load_artifacts() -> tuple[dict[str, list[Artifact]], list[Artifact], set[str]]:
    """
    Returns:
        per_vertical: {vertical -> list[Artifact]} (vertical-specific only)
        cross_vertical: list[Artifact] (the cross-vertical generics)
        valid_ids: set[str] of all real template_spec stems
    """
    valid_ids = {p.stem for p in TEMPLATE_SPECS.glob("*.yaml")}

    yaml_loader = YAML(typ="safe")
    per_vertical: dict[str, list[Artifact]] = {}
    cross_vertical: list[Artifact] = []

    for v in VERTICALS:
        path = CATALOG_ROOT / f"{v}.yaml"
        data = yaml_loader.load(path.read_text())
        rows = data.get("document_types", []) or []
        bundle = []
        for r in rows:
            aid = str(r.get("id", "")).strip()
            name = str(r.get("name", aid)).strip()
            if not aid or aid not in valid_ids:
                # Catalog references a template that doesn't exist —
                # ignore here; the CI gate will surface it elsewhere.
                continue
            bundle.append(Artifact(
                aid=aid, name=name, industry=v,
                tokens=tok(aid) | tok(name),
            ))
        per_vertical[v] = bundle

        # Some catalogs declare cross_vertical_types — collect once.
        cv_rows = data.get("cross_vertical_types", []) or []
        for r in cv_rows:
            aid = str(r.get("id", "")).strip()
            if not aid or aid not in valid_ids:
                continue
            if any(a.aid == aid for a in cross_vertical):
                continue
            name = str(r.get("name", aid)).strip()
            cross_vertical.append(Artifact(
                aid=aid, name=name, industry="_cross",
                tokens=tok(aid) | tok(name),
            ))

    return per_vertical, cross_vertical, valid_ids


# ----- agent loading ---------------------------------------------------
@dataclass
class AgentRecord:
    path: Path
    raw: dict     # round-trip-safe ruamel.yaml CommentedMap
    agent_id: str
    industry: str
    tools: list[str]
    has_create_artifact: bool


def load_agents() -> list[AgentRecord]:
    yaml_rt = loadable_yaml()
    out: list[AgentRecord] = []
    for v in VERTICALS:
        for f in sorted((AGENT_ROOT / v).glob("*.yaml")):
            text = f.read_text()
            try:
                data = yaml_rt.load(text)
            except Exception as e:
                print(f"  ! could not parse {f}: {e}", file=sys.stderr)
                continue
            if not isinstance(data, dict):
                continue
            if data.get("status") and data.get("status") != "active":
                continue

            tools_raw = data.get("tools", []) or []
            tools = []
            for t in tools_raw:
                if isinstance(t, str):
                    tools.append(t)
                elif isinstance(t, dict):
                    tools.append(t.get("tool_id") or t.get("name") or "")
            tools = [t for t in tools if t]

            out.append(AgentRecord(
                path=f, raw=data,
                agent_id=str(data.get("agent_id", f.stem)),
                industry=str(data.get("industry", v)),
                tools=tools,
                has_create_artifact=("create_artifact" in tools),
            ))
    return out


# ----- the deriver -----------------------------------------------------
def score_artifact(agent: AgentRecord, artifact: Artifact) -> float:
    """Score how strongly this agent produces this artifact.

    Industry tokens are stripped from the overlap (a legal agent
    matching a legal artifact on the word "legal" is meaningless
    noise; the overlap has to come from domain words).
    """
    aid = agent.agent_id.lower()
    tags = [str(t).lower() for t in agent.raw.get("tags", []) or []]
    name = str(agent.raw.get("name", "")).lower()

    industry_stops = INDUSTRY_TOKENS.get(agent.industry, set())

    def filtered(tokens: set[str]) -> set[str]:
        return {t for t in tokens if t not in industry_stops}

    agent_tokens = tok(aid) | tok(name)
    for t in tags:
        agent_tokens |= tok(t)
    agent_tokens = filtered(agent_tokens)

    artifact_tokens = filtered(artifact.tokens)

    overlap = agent_tokens & artifact_tokens
    if not overlap:
        return 0.0

    score = float(len(overlap))

    # Bonus: agent_id substring appears in artifact_id or vice versa.
    aid_clean = aid.replace("-", "_")
    if aid_clean in artifact.aid or artifact.aid in aid_clean:
        score += 0.75

    # Bonus: any tag matches as substring of artifact_id.
    for t in tags:
        t_clean = t.replace("-", "_")
        if t_clean and (t_clean in artifact.aid or
                        artifact.aid in t_clean):
            score += 0.5
            break

    return score


def derive_produces(
    agent: AgentRecord,
    per_vertical: dict[str, list[Artifact]],
    cross_vertical: list[Artifact],
    valid_ids: set[str],
    floor: float = 1.0,
    max_n: int = 5,
) -> list[str]:
    """Return ordered list of artifact_ids the agent likely produces.

    The output is the union of (a) any manual override entries
    declared in MANUAL_OVERRIDES for this agent, plus (b) the
    heuristic score above the floor. Manual entries are kept in front
    so they appear first when a customer browses.
    """
    if not agent.has_create_artifact:
        return []

    out: list[str] = []
    seen: set[str] = set()

    # Manual overrides land first.
    for aid in MANUAL_OVERRIDES.get(agent.agent_id, []):
        if aid in valid_ids and aid not in seen:
            out.append(aid)
            seen.add(aid)

    pool = per_vertical.get(agent.industry, []) + cross_vertical
    scored: list[tuple[float, Artifact]] = []
    for art in pool:
        s = score_artifact(agent, art)
        if s >= floor:
            scored.append((s, art))
    scored.sort(key=lambda x: (-x[0], x[1].aid))

    for _, art in scored:
        if art.aid in seen:
            continue
        seen.add(art.aid)
        out.append(art.aid)
        if len(out) >= max_n:
            break
    return out


# ----- writer ----------------------------------------------------------
def inject_produces(record: AgentRecord, produces: list[str]) -> bool:
    """Write produces into the YAML. Returns True if file changed."""
    raw = record.raw
    existing = list(raw.get("produces", []) or [])
    if existing == produces:
        return False

    # Insert/replace the produces field after `tags` (or after `tools`
    # if no tags). ruamel CommentedMap supports key-position control.
    if "produces" in raw:
        raw["produces"] = produces
    else:
        # Build the ordered keys list and re-insert produces in the
        # correct position. We use ruamel's internal API to insert.
        anchor = "tags" if "tags" in raw else (
            "tools" if "tools" in raw else None)
        if anchor and hasattr(raw, "insert"):
            keys = list(raw.keys())
            anchor_idx = keys.index(anchor)
            raw.insert(anchor_idx + 1, "produces", produces)
        else:
            raw["produces"] = produces
    return True


# ----- main -----------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="actually update the YAMLs (default: dry-run)")
    ap.add_argument("--agent",
                    help="restrict to a single agent_id")
    ap.add_argument("--max", type=int, default=5,
                    help="max produces entries per agent")
    ap.add_argument("--floor", type=float, default=1.0,
                    help="minimum overlap score to keep")
    ap.add_argument("--show-empty", action="store_true",
                    help="also list agents with zero matches")
    args = ap.parse_args()

    print("Loading artifact catalogs…")
    per_vertical, cross_vertical, valid_ids = load_artifacts()
    n_artifacts = sum(len(v) for v in per_vertical.values()) + len(cross_vertical)
    print(f"  · {n_artifacts} artifact types in catalogs "
          f"({sum(len(v) for v in per_vertical.values())} vertical-specific "
          f"+ {len(cross_vertical)} cross-vertical)")

    print("Loading agents…")
    agents = load_agents()
    print(f"  · {len(agents)} active industry agents")

    yaml_rt = loadable_yaml()

    summary = {"updated": 0, "unchanged": 0, "no_match": 0,
               "no_create_artifact": 0}

    for record in agents:
        if args.agent and record.agent_id != args.agent:
            continue

        if not record.has_create_artifact:
            summary["no_create_artifact"] += 1
            continue

        produces = derive_produces(
            record, per_vertical, cross_vertical, valid_ids,
            floor=args.floor, max_n=args.max,
        )

        if not produces:
            summary["no_match"] += 1
            if args.show_empty:
                print(f"  (no match)  {record.industry:<25} "
                      f"{record.agent_id}")
            continue

        # Validate every entry against the real template_specs.
        for p in produces:
            if p not in valid_ids:
                print(f"  ! {record.agent_id} produces references missing "
                      f"template_spec: {p}", file=sys.stderr)

        changed = inject_produces(record, produces)
        if not changed:
            summary["unchanged"] += 1
            continue

        if args.write:
            with record.path.open("w") as fh:
                yaml_rt.dump(record.raw, fh)
            summary["updated"] += 1
        else:
            print(f"  [dry] {record.industry:<25} {record.agent_id:<40} "
                  f"=> {', '.join(produces)}")
            summary["updated"] += 1

    print()
    print("Summary:")
    for k, v in summary.items():
        print(f"  {k:<22} {v}")

    if not args.write:
        print("\n(dry-run — pass --write to apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
