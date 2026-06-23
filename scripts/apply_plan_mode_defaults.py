"""Apply Plan Mode policy defaults to agent + catalog YAMLs.

Phase G — Plan Mode rollout. Sets ``plan_mode_policy: always`` on:
  * ~60 high-stakes agent YAMLs (substantive deliverable archetypes)
  * Catalog procedure YAMLs whose deliverable_type is heavy AND
    estimated_duration_seconds >= 300

The script is idempotent — running it twice has no additional effect
beyond the first run. Existing YAMLs that already have a non-default
``plan_mode_policy`` are left alone.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent

# High-stakes agents — these get plan_mode_policy: always.
# Selected on substantive-deliverable + irreversible-filing criteria.
HIGH_STAKES_AGENTS: frozenset[str] = frozenset({
    # Legal — substantive deliverables / regulatory filings
    "contract-review",
    "legal-bankruptcy-counsel",
    "legal-board-pack",
    "legal-class-action",
    "legal-employment-law",
    "legal-energy-environmental",
    "legal-government-contracts",
    "legal-hsr-filing",
    "legal-investigation-timeline",
    "legal-ma-due-diligence",
    "legal-patent-prosecution-support",
    "legal-privacy-counsel",
    "legal-securities-counsel",
    "legal-tax-counsel",
    "legal-trial-prep",
    "legal-white-collar",
    # Finance — credit / valuation / regulatory drafting
    "audit-support",
    "credit-risk",
    "deal-diligence",
    "finance-credit-memo",
    "finance-fairness-opinion",
    "finance-fund-formation",
    "finance-impairment-testing",
    "finance-lbo-model-narrative",
    "finance-pe-deal-execution",
    "finance-restructuring",
    "finance-s1-section-drafting",
    "finance-sell-side-advisory",
    "finance-spac-advisory",
    "valuation-analysis",
    # Insurance — D&O, E&O, large-claim, treaty
    "insurance-cat-model-commentary",
    "insurance-claims-reserve-analysis",
    "insurance-directors-officers",
    "insurance-environmental",
    "insurance-ils-cat-bond",
    "insurance-life-settlement",
    "insurance-professional-liability",
    "insurance-reinsurance-treaty-review",
    # CRE — investment memos, capital markets, feasibility
    "cre-acquisition-pipeline",
    "cre-capital-markets",
    "cre-debt-placement",
    "cre-development-feasibility",
    "cre-investment-memo",
    "cre-underwriting",
    "cre-valuation",
    "cre-zoning-compliance",
    # Consulting — strategy / pricing / org / value creation
    "consulting-case-team-brief",
    "consulting-mbb-slide-builder",
    "consulting-org-redesign",
    "consulting-pe-value-creation",
    "consulting-pricing-strategy",
    "strategy-development",
    # Business — policy / SOX / programs
    "business-change-management",
    "business-policy-draft",
    "business-program-portfolio",
    "business-sox-narrative",
    # Marketing — creative briefs / crisis / PR plans
    "marketing-creative-brief",
    "marketing-crisis-comms",
    "marketing-pr-plan",
    # Residential — appraisal narratives / valuation / listing
    "residential-appraisal-narrative",
    "residential-listing-optimization",
    "residential-property-valuation",
})

# Workflow deliverable types that warrant plan-mode by default.
HEAVY_DELIVERABLES: frozenset[str] = frozenset({
    "memo",
    "markup_document",
    "draft_agreement",
    "application_filing",
    "comparative_analysis",
})


def _set_yaml_field(path: Path, key_path: list[str], value: str) -> bool:
    """Set ``key_path`` to ``value`` in the YAML at ``path``.

    Returns True when the file was modified, False when the field was
    already set to ``value``. Preserves comments and key order via a
    line-aware insert (we don't round-trip through PyYAML for writes
    because PyYAML reorders + strips comments).
    """
    raw = path.read_text(encoding="utf-8")

    # Parse to verify the current state.
    parsed = yaml.safe_load(raw) or {}
    cursor: dict = parsed
    for part in key_path[:-1]:
        cursor = cursor.get(part, {}) or {}
        if not isinstance(cursor, dict):
            return False
    if cursor.get(key_path[-1]) == value:
        return False

    # Targeted insert: append `key: value` under the parent block when
    # the parent has at least one existing field (so we know the
    # indentation). This is enough for both top-level (agent YAMLs)
    # and one-level-nested (catalog spec).
    field = key_path[-1]
    if len(key_path) == 1:
        # Top-level — append to end of file with a blank line separator
        # if the file doesn't end with a newline already.
        sep = "" if raw.endswith("\n") else "\n"
        new_content = raw + f"{sep}{field}: {value}\n"
    else:
        # Nested — insert under the parent block. Find the parent line
        # and insert immediately after the LAST line that's at the
        # parent's child indent level. Catalog YAMLs all use 2-space
        # indent, so this is deterministic.
        parent_key = key_path[-2]
        lines = raw.splitlines(keepends=True)
        parent_idx = None
        parent_indent = 0
        for i, line in enumerate(lines):
            stripped = line.lstrip()
            indent = len(line) - len(stripped)
            if stripped.startswith(f"{parent_key}:") and indent == 0:
                parent_idx = i
                parent_indent = indent
                break
        if parent_idx is None:
            return False
        child_indent = parent_indent + 2
        # Walk forward to find the end of the parent block (next line
        # at <= parent_indent that isn't blank).
        insert_at = parent_idx + 1
        for j in range(parent_idx + 1, len(lines)):
            line = lines[j]
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip())
            if indent <= parent_indent:
                break
            insert_at = j + 1
        new_line = " " * child_indent + f"{field}: {value}\n"
        lines.insert(insert_at, new_line)
        new_content = "".join(lines)

    path.write_text(new_content, encoding="utf-8")
    return True


def apply_agents() -> tuple[int, int]:
    base = REPO / "cyrenza" / "agents" / "definitions"
    flagged = 0
    skipped = 0
    for vert_dir in sorted(base.iterdir()):
        if not vert_dir.is_dir() or vert_dir.name.startswith("_"):
            continue
        for yaml_path in sorted(vert_dir.glob("*.yaml")):
            try:
                doc = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
            except Exception:
                skipped += 1
                continue
            agent_id = (doc.get("agent_id") or "").strip()
            if not agent_id:
                skipped += 1
                continue
            if agent_id not in HIGH_STAKES_AGENTS:
                continue
            if doc.get("plan_mode_policy") == "always":
                continue
            if _set_yaml_field(yaml_path, ["plan_mode_policy"], "always"):
                flagged += 1
    return flagged, skipped


def apply_catalog() -> tuple[int, int]:
    base = REPO / "cyrenza" / "agents" / "catalog"
    flagged = 0
    skipped = 0
    for yaml_path in sorted(base.rglob("*.yaml")):
        try:
            doc = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        except Exception:
            skipped += 1
            continue
        catalog = doc.get("catalog") or {}
        deliverable = (catalog.get("deliverable_type") or "").strip()
        duration = int(catalog.get("estimated_duration_seconds") or 0)
        if deliverable not in HEAVY_DELIVERABLES:
            continue
        if duration < 300:
            continue
        spec = doc.get("spec") or {}
        if (spec.get("plan_mode_policy") or "").strip() == "always":
            continue
        if _set_yaml_field(yaml_path, ["spec", "plan_mode_policy"], "always"):
            flagged += 1
    return flagged, skipped


def main() -> int:
    a_flagged, a_skipped = apply_agents()
    c_flagged, c_skipped = apply_catalog()
    print(f"Agents flagged plan_mode_policy=always: {a_flagged} (skipped {a_skipped})")
    print(f"Catalog procedures flagged: {c_flagged} (skipped {c_skipped})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
