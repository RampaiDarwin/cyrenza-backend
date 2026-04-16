"""Reviewer agent integration (Tranche 10 10A).

Runs the ``system-reviewer`` agent against every synthesised artifact
between the integrity gate and storage. The reviewer returns a
structured verdict — ``{passed, issues}``. The synthesis layer:

* Ships immediately when ``passed=True``.
* Retries synthesis ONCE when ``passed=False`` and at least one issue
  is severity >= ``major``. The retry prompt carries the reviewer's
  patch instructions.
* Ships with a visible ``review_issues_banner`` payload when the
  retry also fails — better to ship with a flag than not at all.

The module never raises. On reviewer outage / parse failure, the
artifact ships with ``review_status='not_reviewed'`` and the reviewer
metric ticks ``parse_failed=true``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


REVIEWER_AGENT_ID = "system-reviewer"

# Severity vocabulary — ordered low → high.
SEVERITY_ORDER: tuple[str, ...] = ("minor", "major", "blocking")
RETRY_TRIGGER_SEVERITY = "major"   # retry when any issue is >= major


@dataclass
class ReviewIssue:
    severity: str           # minor | major | blocking
    location: str = ""
    description: str = ""
    suggested_fix: str = ""
    code: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "location": self.location,
            "description": self.description,
            "suggested_fix": self.suggested_fix,
            "code": self.code,
        }


@dataclass
class ReviewerVerdict:
    """Outcome of one reviewer call."""
    passed: bool
    issues: list[ReviewIssue] = field(default_factory=list)
    reviewer_model: str = ""
    parse_failed: bool = False
    raw_text: str = ""

    @property
    def has_blocking_or_major(self) -> bool:
        return any(
            i.severity in {"blocking", "major"} for i in self.issues
        )

    def filtered_for_retry(self) -> list[ReviewIssue]:
        """Issues the synthesis retry should address (>= major)."""
        return [i for i in self.issues if i.severity in {"blocking", "major"}]

    def to_storage_payload(self) -> list[dict[str, Any]]:
        """JSONB payload persisted to ``ArtifactRow.review_issues``."""
        return [i.to_dict() for i in self.issues]


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


async def review_artifact(
    *,
    artifact_text: str,
    artifact_type: str,
    audience: str,
    sources_summary: str = "",
    tenant_id: str | None = None,
) -> ReviewerVerdict:
    """Run the reviewer agent. Returns :class:`ReviewerVerdict` even
    on failure — caller branches on ``parse_failed``."""
    if not (artifact_text or "").strip():
        return ReviewerVerdict(passed=True, parse_failed=False)

    try:
        raw, model_id = await _call_reviewer(
            artifact_text=artifact_text,
            artifact_type=artifact_type,
            audience=audience,
            sources_summary=sources_summary,
        )
    except Exception as e:
        logger.warning("reviewer_call_failed", error=str(e)[:300])
        return ReviewerVerdict(
            passed=True,   # fail-open — don't block on reviewer outage
            parse_failed=True,
            reviewer_model="error",
        )

    verdict = _parse_reviewer_output(raw, reviewer_model=model_id)
    # Metric ticks happen here so success + parse failure both count.
    try:
        from cyrenza.observability.metrics import (
            record_artifact_reviewer_issues,
            record_artifact_reviewer_passed,
        )
        record_artifact_reviewer_passed(
            passed=verdict.passed, parse_failed=verdict.parse_failed,
        )
        for issue in verdict.issues:
            record_artifact_reviewer_issues(severity=issue.severity)
    except Exception:
        pass
    return verdict


def build_retry_addendum(verdict: ReviewerVerdict) -> str:
    """Compose the patch instructions appended to the synthesis retry
    prompt. Includes only blocking + major issues — minor stays out."""
    actionable = verdict.filtered_for_retry()
    if not actionable:
        return ""
    parts = [
        "REVIEWER FEEDBACK — fix the following issues in this revision:",
    ]
    for i, issue in enumerate(actionable, 1):
        parts.append(
            f"{i}. [{issue.severity.upper()}] {issue.location}\n"
            f"   Problem: {issue.description}\n"
            f"   Fix: {issue.suggested_fix or '(reviewer did not propose a specific fix)'}"
        )
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# LLM call
# ---------------------------------------------------------------------------


_REVIEW_USER_TEMPLATE = (
    "ARTIFACT_TYPE: {artifact_type}\n"
    "AUDIENCE: {audience}\n"
    "\n"
    "ARTIFACT BODY:\n"
    "---\n"
    "{artifact_text}\n"
    "---\n"
    "\n"
    "SOURCES SUMMARY (the source material the artifact drew on):\n"
    "---\n"
    "{sources_summary}\n"
    "---\n"
    "\n"
    "Apply the review checklist. Return ONLY the fenced JSON verdict."
)


async def _call_reviewer(
    *, artifact_text: str, artifact_type: str, audience: str,
    sources_summary: str,
) -> tuple[str, str]:
    """One Opus-tier reviewer pass. Returns (raw_text, model_used)."""
    from cyrenza.agents.registry import get_registry
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import get_model
    from cyrenza.pipeline.prompt import build_system_prompt

    try:
        registry = get_registry()
    except Exception:
        registry = None

    system_prompt: str
    model_id: str
    temperature = 0.0
    max_tokens = 2000

    if registry is not None and registry.get(REVIEWER_AGENT_ID):
        agent = registry.get(REVIEWER_AGENT_ID)
        system_prompt = build_system_prompt(agent.spec, [], {})
        model_cfg = agent.spec.get("model") or {}
        model_id = (
            model_cfg.get("model_id") if isinstance(model_cfg, dict) else None
        ) or "claude-opus-4-6"
        if isinstance(model_cfg, dict):
            try:
                temperature = float(model_cfg.get("temperature", 0.0))
            except (TypeError, ValueError):
                temperature = 0.0
            try:
                max_tokens = int(model_cfg.get("max_tokens", 2000))
            except (TypeError, ValueError):
                max_tokens = 2000
    else:
        # Reviewer YAML not in the registry — fall back to a tiny
        # inline prompt so the pipeline still works in test envs.
        system_prompt = (
            "You are the Cyrenza editorial reviewer. Score this artifact "
            "and return JSON: {passed: bool, issues: [...]}."
        )
        model_id = "claude-opus-4-6"

    user = _REVIEW_USER_TEMPLATE.format(
        artifact_type=artifact_type or "report",
        audience=audience or "internal_peer",
        artifact_text=artifact_text[:30_000],
        sources_summary=(sources_summary or "(no source summary provided)")[:8_000],
    )
    model = get_model(model_id)
    provider = get_provider(model.provider)

    parts: list[str] = []
    async for event in provider.stream(
        model=model, system_prompt=system_prompt,
        messages=[{"role": "user", "content": user}],
        tools=None, temperature=temperature, max_tokens=max_tokens,
    ):
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return "".join(parts).strip(), model.model_id


# ---------------------------------------------------------------------------
# Output parsing
# ---------------------------------------------------------------------------


_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(?P<body>\{.*?\})\s*\n?```", re.DOTALL)


def _parse_reviewer_output(raw: str, *, reviewer_model: str) -> ReviewerVerdict:
    if not raw:
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )
    m = _FENCE_RE.search(raw)
    candidate = m.group("body") if m else raw
    candidate = re.sub(r",(\s*[}\]])", r"\1", candidate)

    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )
    if not isinstance(data, dict):
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )

    raw_issues = data.get("issues") or []
    issues: list[ReviewIssue] = []
    if isinstance(raw_issues, list):
        for it in raw_issues[:10]:   # cap at 10 per the prompt
            if not isinstance(it, dict):
                continue
            sev = str(it.get("severity") or "minor").strip().lower()
            if sev not in SEVERITY_ORDER:
                sev = "minor"
            issues.append(ReviewIssue(
                severity=sev,
                location=str(it.get("location") or "")[:200],
                description=str(it.get("description") or "")[:1000],
                suggested_fix=str(it.get("suggested_fix") or "")[:1000],
                code=str(it.get("code") or "")[:64],
            ))

    # Compute passed authoritatively from the issues — don't trust a
    # claimed ``passed: true`` when we see blocking/major issues.
    explicit_pass = bool(data.get("passed", True))
    has_blocking_or_major = any(
        i.severity in {"blocking", "major"} for i in issues
    )
    passed = explicit_pass and not has_blocking_or_major

    return ReviewerVerdict(
        passed=passed,
        issues=issues,
        reviewer_model=reviewer_model,
        parse_failed=False,
        raw_text=raw[:8000],
    )
