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

# D2: industry-specialised reviewers. Reference verticals have
# hand-authored YAMLs under ``agents/definitions/_system/``; every
# other industry falls through to the generic ``system-reviewer``.
INDUSTRY_REVIEWER_AGENT_IDS: dict[str, str] = {
    "legal": "system-reviewer-legal",
    "finance": "system-reviewer-finance",
    "residential_real_estate": "system-reviewer-residential-re",
    "commercial_real_estate": "system-reviewer-commercial-re",
    "insurance": "system-reviewer-insurance",
    "consulting": "system-reviewer-consulting",
    "marketing": "system-reviewer-marketing",
    "business": "system-reviewer-business",
}


class ReviewerSetupError(RuntimeError):
    """Raised when the reviewer pipeline is misconfigured — specifically
    when the generic ``system-reviewer`` YAML is not loadable from the
    registry. Caught by :func:`review_artifact` and converted to a
    fail-open ``ReviewerVerdict(passed=True, parse_failed=True)`` so
    artifact delivery is never blocked, but the counter tick surfaces
    the deploy bug.
    """


class ReviewerContractError(RuntimeError):
    """Raised when a reviewer verdict violates its own contract —
    specifically ``passed=False`` with no blocking/major issues. The
    Phase 1 B8 patch ticked a counter and silently flipped the
    verdict to pass; Remediation Phase 2b (final step) promotes the
    pattern to a typed error so ``review_artifact`` attributes it to
    the ``contradiction`` failure class and returns ``not_reviewed``
    (fail-open). Never blocks delivery — just makes the contradiction
    observable end-to-end rather than hidden behind a flip.
    """


def _record_reviewer_failure_class(failure_class: str) -> None:
    """Best-effort counter tick for Remediation A2 / Phase 2a reviewer
    failure attribution. ``failure_class``:
    outage_timeout | outage_network | outage_5xx | outage_other |
    parse_failed | industry_specialist_missing | yaml_missing |
    contradiction.

    PR4.G1 — the historical ``outage`` bucket is now split four ways
    (timeout / network / 5xx / other) so a flapping provider is
    distinguishable from a total outage on the same dashboard."""
    try:
        from cyrenza.observability.metrics import (
            record_artifact_reviewer_failure_class,
        )
        record_artifact_reviewer_failure_class(failure_class=failure_class)
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        pass


def _classify_reviewer_outage(exc: BaseException) -> str:
    """Map an exception raised during the reviewer LLM call to one of
    the ``outage_*`` failure classes. Optional dependency imports
    are guarded so a missing httpx / aiohttp doesn't break the
    classifier."""
    import asyncio as _asyncio
    if isinstance(exc, _asyncio.TimeoutError):
        return "outage_timeout"
    # httpx / aiohttp connect + timeout types — guard import in case
    # the deps aren't present in the call-site environment.
    try:
        import httpx as _httpx
        if isinstance(exc, _httpx.TimeoutException):
            return "outage_timeout"
        if isinstance(exc, _httpx.ConnectError):
            return "outage_network"
        if isinstance(exc, _httpx.HTTPStatusError):
            try:
                code = exc.response.status_code
            except Exception:
                code = None
            if code is not None and 500 <= code < 600:
                return "outage_5xx"
    except ImportError:
        pass
    try:
        import aiohttp as _aiohttp
        if isinstance(exc, _aiohttp.ClientConnectorError):
            return "outage_network"
    except ImportError:
        pass
    # Fall back: try to read a status_code attribute for SDKs that
    # raise their own 5xx wrappers (anthropic / openai).
    code = getattr(getattr(exc, "response", None), "status_code", None)
    if code is None:
        code = getattr(exc, "status_code", None)
    if isinstance(code, int) and 500 <= code < 600:
        return "outage_5xx"
    return "outage_other"


def _pick_reviewer_agent_id(industry: str | None) -> str:
    """Resolve which reviewer YAML to load for this industry.

    Returns the specialised reviewer id when we have one for the
    industry AND the registry has it loaded; falls back to the generic
    ``system-reviewer`` otherwise. Ticks
    ``artifact_reviewer_failure_class_total{class="industry_specialist_missing"}``
    on the fallback path so ops can see when a specialist YAML is
    expected but absent (Remediation A6).
    """
    if not industry:
        return REVIEWER_AGENT_ID
    specialised = INDUSTRY_REVIEWER_AGENT_IDS.get(industry)
    if not specialised:
        return REVIEWER_AGENT_ID
    try:
        from cyrenza.agents.registry import get_registry
        registry = get_registry()
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        registry = None
    if registry is not None and registry.get(specialised):
        return specialised
    # Specialist expected but missing — tick the attribution counter.
    # PR4.G2 — log level is WARNING (not INFO) so a missing
    # specialist YAML in production paginates an alert. The CI gate
    # tests/test_all_specialists_present.py prevents this in code
    # review by failing the build when INDUSTRY_REVIEWER_AGENT_IDS
    # references a YAML that doesn't exist on disk.
    _record_reviewer_failure_class("industry_specialist_missing")
    logger.warning(
        "reviewer_industry_specialist_missing",
        industry=industry,
        expected_agent_id=specialised,
        using=REVIEWER_AGENT_ID,
    )
    return REVIEWER_AGENT_ID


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
    industry: str | None = None,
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
            industry=industry,
        )
    except ReviewerSetupError as e:
        # ``yaml_missing`` class already ticked at the raise site;
        # still fail-open so delivery is never blocked on config bug.
        logger.error(
            "reviewer_setup_error",
            error=str(e)[:300],
        )
        return ReviewerVerdict(
            passed=True,
            parse_failed=True,
            reviewer_model="setup_error",
        )
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception as e:
        # PR4.G1 — split the catch-all ``outage`` class so ops can
        # tell flapping-provider from total-outage from network from
        # 5xx-burst. Detection by exception type / module of origin
        # (we can't always import provider exception classes here
        # because they're optional dependencies).
        failure_class = _classify_reviewer_outage(e)
        _record_reviewer_failure_class(failure_class)
        logger.warning(
            "reviewer_call_failed",
            failure_class=failure_class,
            error=str(e)[:300],
            error_type=e.__class__.__name__,
        )
        return ReviewerVerdict(
            passed=True,   # fail-open — don't block on reviewer outage
            parse_failed=True,
            reviewer_model="error",
        )

    try:
        verdict = _parse_reviewer_output(raw, reviewer_model=model_id)
    except ReviewerContractError as e:
        # Phase 2b (final step) — a contradictory verdict now raises;
        # we fail-open here so delivery is never blocked. The
        # ``contradiction`` failure class already ticked at the raise
        # site; ``parse_failed=True`` flips create_artifact's
        # review_status to ``not_reviewed`` so the FE banner fires.
        logger.info("reviewer_contract_error_fail_open", error=str(e)[:200])
        return ReviewerVerdict(
            passed=True,
            parse_failed=True,
            reviewer_model=model_id or "contract_error",
            raw_text=raw,
        )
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
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        pass
    if verdict.parse_failed:
        _record_reviewer_failure_class("parse_failed")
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
    sources_summary: str, industry: str | None = None,
) -> tuple[str, str]:
    """One Opus-tier reviewer pass. Returns (raw_text, model_used)."""
    from cyrenza.agents.registry import get_registry
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import get_model, resolve_model
    from cyrenza.pipeline.prompt import build_system_prompt

    # Phase D4 — model-tier discipline: reviewers run at the "expert"
    # tier. Resolve once here so concrete model-ID strings stay out of
    # this file and the registry remains the single source of truth.
    _default_reviewer_model_id = resolve_model("expert").model_id

    try:
        registry = get_registry()
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception as exc:
        _record_reviewer_failure_class("yaml_missing")
        raise ReviewerSetupError(
            "Agent registry is not loadable; system-reviewer YAML "
            "cannot be resolved."
        ) from exc

    system_prompt: str
    model_id: str
    temperature = 0.0
    max_tokens = 2000

    reviewer_agent_id = _pick_reviewer_agent_id(industry)
    agent = registry.get(reviewer_agent_id) if registry is not None else None
    if agent is None:
        # _pick_reviewer_agent_id already falls back to the generic
        # ``system-reviewer`` when a specialist is missing. Reaching
        # here means the GENERIC reviewer YAML is also missing — a
        # deploy bug. Previously the module fell through to a tiny
        # inline prompt that silently pretended to review; Remediation
        # A6 replaces that with a typed error + counter tick so the
        # artifact ships as ``not_reviewed`` (fail-open) rather than
        # ``reviewed-but-by-a-toy``.
        _record_reviewer_failure_class("yaml_missing")
        raise ReviewerSetupError(
            f"Reviewer agent '{reviewer_agent_id}' is not in the "
            "registry. The generic 'system-reviewer' YAML at "
            "cyrenza/agents/definitions/_system/reviewer.yaml MUST "
            "be present for artifact review to function."
        )
    system_prompt = build_system_prompt(agent.spec, [], {})
    model_cfg = agent.spec.get("model") or {}
    model_id = (
        model_cfg.get("model_id") if isinstance(model_cfg, dict) else None
    ) or _default_reviewer_model_id
    if isinstance(model_cfg, dict):
        try:
            temperature = float(model_cfg.get("temperature", 0.0))
        except (TypeError, ValueError):
            temperature = 0.0
        try:
            max_tokens = int(model_cfg.get("max_tokens", 2000))
        except (TypeError, ValueError):
            max_tokens = 2000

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

    # Remediation B8 — detect a verdict whose ``passed`` field
    # disagrees with the severity distribution of ``issues``. The two
    # contradictory shapes:
    #   * passed=true + at least one blocking/major issue (downgraded
    #     above to passed=false)
    #   * passed=false + zero blocking/major issues (silently flipped
    #     to passed=true)
    # Both shapes previously shipped without a signal. Phase 1 ticks a
    # counter and logs so ops can chart the rate; Phase 2b promotes
    # the second shape to a typed ReviewerContractError.
    if explicit_pass and has_blocking_or_major:
        try:
            from cyrenza.observability.metrics import (
                record_artifact_reviewer_verdict_contradiction,
            )
            record_artifact_reviewer_verdict_contradiction()
        # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
        except Exception:
            pass
        _record_reviewer_failure_class("contradiction")
        logger.warning(
            "reviewer_verdict_contradiction",
            kind="passed_true_but_major_issue",
            issue_severities=sorted({i.severity for i in issues}),
        )
    elif (not explicit_pass) and not has_blocking_or_major:
        try:
            from cyrenza.observability.metrics import (
                record_artifact_reviewer_verdict_contradiction,
            )
            record_artifact_reviewer_verdict_contradiction()
        # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
        except Exception:
            pass
        _record_reviewer_failure_class("contradiction")
        logger.warning(
            "reviewer_verdict_contradiction",
            kind="passed_false_but_no_major",
            issue_severities=sorted({i.severity for i in issues}) or ["<none>"],
        )
        # Remediation Phase 2b (final step) — promote to typed error.
        # The caller (review_artifact) catches ReviewerContractError
        # specifically and surfaces a fail-open ``not_reviewed``
        # verdict so the contradiction is observable end-to-end.
        raise ReviewerContractError(
            "Reviewer verdict contradiction: passed=false with no "
            "blocking/major issues."
        )

    return ReviewerVerdict(
        passed=passed,
        issues=issues,
        reviewer_model=reviewer_model,
        parse_failed=False,
        raw_text=raw[:8000],
    )
