"""Agent differentiation audit — flag near-duplicate pairs within each vertical.

Phase C deliverable C5. Computes pairwise cosine similarity over a
semantic blob built from each agent's YAML (system_prompt,
routing_profile, mission, objectives descriptions) and flags pairs
inside the same industry that cluster above a configurable threshold.

Exit codes:
* 0 — audit ran, no HIGH_OVERLAP pairs found
* 1 — audit ran, HIGH_OVERLAP pairs found (CI gate fails)
* 2 — embedding provider unavailable (not a failure)
* 3 — fatal error

Usage
-----
    python scripts/audit_agent_differentiation.py
    python scripts/audit_agent_differentiation.py --threshold 0.85
    python scripts/audit_agent_differentiation.py --ci
    python scripts/audit_agent_differentiation.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print("PyYAML is required", file=sys.stderr)
    sys.exit(3)


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DEFINITIONS_DIR = REPO_ROOT / "cyrenza" / "agents" / "definitions"
DEFAULT_REPORT = REPO_ROOT / "docs" / "agent_differentiation_audit.md"
DEFAULT_JSON = REPO_ROOT / "docs" / "agent_differentiation_audit.json"

TIER_HIGH = "HIGH_OVERLAP"
TIER_REVIEW = "REVIEW"
TIER_OK = "OK"

_INTERNAL_INDUSTRY_PREFIX = "_"


@dataclass
class AgentBlob:
    agent_id: str
    industry: str
    name: str
    blob: str


@dataclass
class PairFinding:
    agent_a: str
    agent_b: str
    cosine: float
    tier: str


@dataclass
class IndustryReport:
    industry: str
    agent_count: int
    pair_count: int
    findings: list[PairFinding] = field(default_factory=list)

    @property
    def high_overlap(self) -> list[PairFinding]:
        return [f for f in self.findings if f.tier == TIER_HIGH]

    @property
    def review(self) -> list[PairFinding]:
        return [f for f in self.findings if f.tier == TIER_REVIEW]


def _load_agent_yaml(path: Path) -> AgentBlob | None:
    try:
        raw = yaml.safe_load(path.read_text())
    except yaml.YAMLError:
        return None
    if not isinstance(raw, dict):
        return None
    if str(raw.get("status") or "active").lower() != "active":
        return None
    industry = str(raw.get("industry") or "").strip()
    if not industry or industry.startswith(_INTERNAL_INDUSTRY_PREFIX):
        return None

    parts: list[str] = []
    sp = raw.get("system_prompt")
    if isinstance(sp, str):
        parts.append(sp)
    rp = raw.get("routing_profile")
    if isinstance(rp, str):
        parts.append(rp)
    mission = raw.get("mission")
    if isinstance(mission, str):
        parts.append(mission)
    objectives = raw.get("objectives") or []
    if isinstance(objectives, list):
        for obj in objectives:
            if isinstance(obj, dict):
                desc = obj.get("description")
                if isinstance(desc, str):
                    parts.append(desc)

    blob = "\n\n".join(p.strip() for p in parts if p and p.strip())
    if not blob:
        return None

    return AgentBlob(
        agent_id=str(raw.get("agent_id") or path.stem),
        industry=industry,
        name=str(raw.get("name") or raw.get("agent_id") or path.stem),
        blob=blob,
    )


def load_all_agents(root: Path) -> list[AgentBlob]:
    yaml_files: list[Path] = []
    for ext in ("*.yaml", "*.yml"):
        yaml_files.extend(root.rglob(ext))
    out: list[AgentBlob] = []
    for p in sorted(yaml_files):
        blob = _load_agent_yaml(p)
        if blob is not None:
            out.append(blob)
    return out


def _embed_blobs(blobs: list[str]) -> list[list[float]] | None:
    try:
        from cyrenza.rag.embeddings import embed_batch
    except Exception as e:
        print(f"Embedding module unavailable: {e}", file=sys.stderr)
        return None
    try:
        return embed_batch(blobs)
    except Exception as e:
        print(
            f"Embedding call failed (missing OPENAI_API_KEY?): {e}",
            file=sys.stderr,
        )
        return None


def _cosine_matrix(vectors: list[list[float]]):
    import numpy as np

    mat = np.array(vectors, dtype=np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    normed = mat / norms
    return normed @ normed.T


def classify_pair(cosine: float, *, high: float = 0.90, review: float = 0.75) -> str:
    if cosine >= high:
        return TIER_HIGH
    if cosine >= review:
        return TIER_REVIEW
    return TIER_OK


def audit_industries(
    agents: list[AgentBlob],
    cosines: Any,
    *, threshold: float = 0.90, review_threshold: float = 0.75,
) -> list[IndustryReport]:
    by_industry: dict[str, list[tuple[int, AgentBlob]]] = {}
    for i, a in enumerate(agents):
        by_industry.setdefault(a.industry, []).append((i, a))

    reports: list[IndustryReport] = []
    for industry, entries in sorted(by_industry.items()):
        findings: list[PairFinding] = []
        for ai in range(len(entries)):
            for bi in range(ai + 1, len(entries)):
                i_a, a_a = entries[ai]
                i_b, a_b = entries[bi]
                cos = float(cosines[i_a, i_b])
                tier = classify_pair(cos, high=threshold, review=review_threshold)
                if tier == TIER_OK:
                    continue
                findings.append(PairFinding(
                    agent_a=a_a.agent_id,
                    agent_b=a_b.agent_id,
                    cosine=round(cos, 4),
                    tier=tier,
                ))
        findings.sort(key=lambda f: f.cosine, reverse=True)

        pair_count = len(entries) * (len(entries) - 1) // 2
        reports.append(IndustryReport(
            industry=industry,
            agent_count=len(entries),
            pair_count=pair_count,
            findings=findings,
        ))
    return reports


def render_markdown(reports: list[IndustryReport], *, threshold: float) -> str:
    total_pairs = sum(r.pair_count for r in reports)
    total_high = sum(len(r.high_overlap) for r in reports)
    total_review = sum(len(r.review) for r in reports)

    lines: list[str] = [
        "# Agent Differentiation Audit",
        "",
        "Pairwise cosine similarity within each vertical over a blob of "
        "``system_prompt + routing_profile + mission + objectives.description``. "
        f"High-overlap threshold: **{threshold:.2f}**.",
        "",
        f"**Total pairs audited:** {total_pairs}",
        f"**HIGH_OVERLAP pairs:** {total_high}",
        f"**REVIEW pairs:** {total_review}",
        "",
    ]
    for r in reports:
        lines.append(f"## {r.industry} ({r.agent_count} agents, {r.pair_count} pairs)")
        if not r.findings:
            lines.append("")
            lines.append("_No pairs above review threshold._")
            lines.append("")
            continue
        lines.append("")
        lines.append("| agent_a | agent_b | cosine | tier |")
        lines.append("|---|---|---|---|")
        for f in r.findings:
            lines.append(
                f"| {f.agent_a} | {f.agent_b} | {f.cosine:.4f} | {f.tier} |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def render_json(reports: list[IndustryReport], *, threshold: float) -> str:
    payload = {
        "threshold": threshold,
        "total_pairs": sum(r.pair_count for r in reports),
        "high_overlap_pairs": sum(len(r.high_overlap) for r in reports),
        "review_pairs": sum(len(r.review) for r in reports),
        "industries": [
            {
                "industry": r.industry,
                "agent_count": r.agent_count,
                "pair_count": r.pair_count,
                "findings": [
                    {
                        "agent_a": f.agent_a,
                        "agent_b": f.agent_b,
                        "cosine": f.cosine,
                        "tier": f.tier,
                    }
                    for f in r.findings
                ],
            }
            for r in reports
        ],
    }
    return json.dumps(payload, indent=2) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(DEFAULT_DEFINITIONS_DIR))
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--json-out", default=str(DEFAULT_JSON))
    parser.add_argument("--threshold", type=float, default=0.90)
    parser.add_argument("--review-threshold", type=float, default=0.75)
    parser.add_argument("--ci", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"Definitions dir missing: {root}", file=sys.stderr)
        return 3

    agents = load_all_agents(root)
    if not agents:
        print("No active agents loaded — nothing to audit.", file=sys.stderr)
        return 0

    vectors = _embed_blobs([a.blob for a in agents])
    if vectors is None:
        if not args.ci:
            print(
                "Audit skipped: embeddings unavailable. Set OPENAI_API_KEY "
                "or run in an environment with embedding access.",
                file=sys.stderr,
            )
        return 2

    cosines = _cosine_matrix(vectors)
    reports = audit_industries(
        agents, cosines,
        threshold=args.threshold,
        review_threshold=args.review_threshold,
    )

    md = render_markdown(reports, threshold=args.threshold)
    js = render_json(reports, threshold=args.threshold)

    report_path = Path(args.report)
    json_path = Path(args.json_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(md)
    json_path.write_text(js)

    total_high = sum(len(r.high_overlap) for r in reports)
    total_review = sum(len(r.review) for r in reports)

    if args.json:
        sys.stdout.write(js)

    if not args.ci:
        print(
            f"Audited {len(agents)} agents across "
            f"{len(reports)} industries. HIGH_OVERLAP={total_high}, "
            f"REVIEW={total_review}. Report: {report_path}",
        )

    return 1 if total_high > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
