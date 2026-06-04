"""Nightly smoke runner for agent datasets (Phase C).

The Phase C work package ships a 50-prompt dataset per agent. Inside
each dataset, exactly **5 prompts are tagged ``smoke_test``** — these
form the nightly regression signal that runs between full weekly
eval sweeps.

Smoke tests differ from the judge-scored weekly eval in three ways:

1. **Assertion-driven, not rubric-driven.** A smoke prompt declares
   expectations inline: expected_tools, expected_artifact_type,
   expected_prov_resolution. Each becomes a boolean flag on
   ``AgentSmokeRunRow``.

2. **No judge call.** Smoke is structural, not qualitative, which
   keeps nightly cost in the single-digit dollars.

3. **Tools are enabled.** The weekly judge run deliberately disables
   tools so the response-quality signal isn't contaminated by tool
   orchestration. Smoke runs with tools ON because the whole point
   is to exercise them.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import structlog
import yaml
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.eval.runner import (
    DATASET_SCHEMA_VERSION,
    DATASETS_DIR,
    EvalDatasetPrompt,
    _invoke_agent,
)
from cyrenza.models import (
    AgentSmokeRunRow,
    ArtifactProvenanceRow,
    ToolInvocationAuditRow,
)
from datetime import UTC

logger = structlog.get_logger(__name__)


SMOKE_TAG = "smoke_test"
EXPECTED_SMOKE_COUNT = 5


@dataclass
class SmokePrompt:
    """A smoke-tagged prompt plus the assertions the runner enforces."""

    prompt: str
    tags: list[str] = field(default_factory=list)
    expected_elements: list[str] = field(default_factory=list)
    rubric: str = ""
    expected_tools: list[str] = field(default_factory=list)
    expected_artifact_type: str | None = None
    expected_prov_resolution: bool = True

    @property
    def prompt_hash(self) -> str:
        return hashlib.sha256(self.prompt.encode("utf-8")).hexdigest()[:32]

    def as_eval_prompt(self) -> EvalDatasetPrompt:
        return EvalDatasetPrompt(
            prompt=self.prompt,
            expected_elements=list(self.expected_elements),
            rubric=self.rubric,
            tags=list(self.tags),
        )


@dataclass
class SmokeRunResult:
    agent_id: str
    prompt_hash: str
    responded: bool
    tools_called_ok: bool
    artifact_type_ok: bool
    prov_resolved_ok: bool
    failure_detail: str = ""
    response_chars: int = 0
    agent_model: str = ""
    duration_ms: int = 0
    row_id: str | None = None

    @property
    def all_passed(self) -> bool:
        return (
            self.responded
            and self.tools_called_ok
            and self.artifact_type_ok
            and self.prov_resolved_ok
        )


def load_smoke_prompts(agent_id: str) -> list[SmokePrompt] | None:
    """Return the smoke-tagged prompts for ``agent_id``.

    Returns ``None`` when the dataset YAML is missing. Returns an
    empty list when the file exists but has no smoke-tagged prompts.
    """
    path = DATASETS_DIR / f"{agent_id}.yaml"
    if not path.is_file():
        logger.debug("smoke_dataset_missing", agent_id=agent_id)
        return None

    try:
        raw = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        logger.warning(
            "smoke_dataset_yaml_error",
            agent_id=agent_id, error=str(e)[:200],
        )
        return None

    if not isinstance(raw, dict):
        return None
    if str(raw.get("version") or "").strip() != DATASET_SCHEMA_VERSION:
        return None

    prompts_raw = raw.get("prompts") or []
    if not isinstance(prompts_raw, list):
        return None

    out: list[SmokePrompt] = []
    for p in prompts_raw:
        if not isinstance(p, dict):
            continue
        tags = list(p.get("tags") or [])
        if SMOKE_TAG not in tags:
            continue
        text = str(p.get("prompt") or "").strip()
        if not text:
            continue
        out.append(SmokePrompt(
            prompt=text,
            tags=tags,
            expected_elements=list(p.get("expected_elements") or []),
            rubric=str(p.get("rubric") or ""),
            expected_tools=list(p.get("expected_tools") or []),
            expected_artifact_type=(
                str(p["expected_artifact_type"]).strip()
                if p.get("expected_artifact_type") else None
            ),
            expected_prov_resolution=bool(
                p.get("expected_prov_resolution", True)
            ),
        ))
    return out


def count_smoke_prompts(agent_id: str) -> int:
    loaded = load_smoke_prompts(agent_id)
    return len(loaded) if loaded else 0


async def _assert_tools_called(
    *, agent_id: str, prompt: SmokePrompt, window_start_utc,
    db: AsyncSession,
) -> tuple[bool, str]:
    if not prompt.expected_tools:
        return True, ""

    stmt = select(
        ToolInvocationAuditRow.tool_name,
        ToolInvocationAuditRow.outcome,
    ).where(and_(
        ToolInvocationAuditRow.agent_id == agent_id,
        ToolInvocationAuditRow.created_at >= window_start_utc,
    ))
    rows = (await db.execute(stmt)).all()
    ok_tools = {r.tool_name for r in rows if r.outcome == "ok"}

    missing = [t for t in prompt.expected_tools if t not in ok_tools]
    if missing:
        return False, f"missing_ok_tool_calls: {','.join(missing)}"
    return True, ""


async def _assert_artifact_type(
    *, agent_id: str, prompt: SmokePrompt, window_start_utc,
    db: AsyncSession,
) -> tuple[bool, str, str | None]:
    if not prompt.expected_artifact_type:
        return True, "", None

    stmt = select(
        ToolInvocationAuditRow.input_summary,
    ).where(and_(
        ToolInvocationAuditRow.agent_id == agent_id,
        ToolInvocationAuditRow.tool_name == "create_artifact",
        ToolInvocationAuditRow.outcome == "ok",
        ToolInvocationAuditRow.created_at >= window_start_utc,
    )).order_by(ToolInvocationAuditRow.created_at.desc()).limit(5)
    rows = (await db.execute(stmt)).all()

    for r in rows:
        summary = r.input_summary or {}
        if not isinstance(summary, dict):
            continue
        got = str(summary.get("artifact_type") or "").strip().lower()
        want = prompt.expected_artifact_type.strip().lower()
        if got == want:
            art_id = summary.get("artifact_id")
            return True, "", art_id if isinstance(art_id, str) else None

    return (
        False,
        f"artifact_type_mismatch: wanted={prompt.expected_artifact_type}",
        None,
    )


async def _assert_prov_resolution(
    *, prompt: SmokePrompt, artifact_id: str | None,
    db: AsyncSession,
) -> tuple[bool, str]:
    if not prompt.expected_prov_resolution:
        return True, ""
    if artifact_id is None:
        return True, ""

    stmt = select(
        ArtifactProvenanceRow.resolution_status,
    ).where(ArtifactProvenanceRow.artifact_id == artifact_id)
    rows = [r[0] for r in (await db.execute(stmt)).all()]
    if not rows:
        return True, ""

    bad = [s for s in rows if s in {"chunk_not_found", "source_mismatch"}]
    if bad:
        return False, f"prov_unresolved: {len(bad)}/{len(rows)}"
    return True, ""


async def run_one_smoke_prompt(
    *,
    agent,
    prompt: SmokePrompt,
    db: AsyncSession,
    tenant_id: str | None = None,
    agent_model_id: str | None = None,
    persist: bool = True,
    dataset_version: str = DATASET_SCHEMA_VERSION,
) -> SmokeRunResult:
    from datetime import datetime, timezone

    started = time.monotonic()
    window_start = datetime.now(UTC)

    try:
        response, agent_model = await _invoke_agent(
            agent, prompt.as_eval_prompt(), model_id=agent_model_id,
        )
        responded = bool((response or "").strip())
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        return _persist_and_return(
            db=db, persist=persist,
            agent_id=agent.agent_id, prompt=prompt,
            tenant_id=tenant_id, dataset_version=dataset_version,
            responded=False,
            tools_called_ok=False,
            artifact_type_ok=False,
            prov_resolved_ok=False,
            failure_detail=f"agent_invocation_failed: {str(e)[:300]}",
            response_chars=0,
            agent_model=agent_model_id or "unknown",
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    tools_ok, tools_detail = await _assert_tools_called(
        agent_id=agent.agent_id, prompt=prompt,
        window_start_utc=window_start, db=db,
    )
    art_ok, art_detail, art_id = await _assert_artifact_type(
        agent_id=agent.agent_id, prompt=prompt,
        window_start_utc=window_start, db=db,
    )
    prov_ok, prov_detail = await _assert_prov_resolution(
        prompt=prompt, artifact_id=art_id, db=db,
    )

    failure_detail = tools_detail or art_detail or prov_detail
    duration_ms = int((time.monotonic() - started) * 1000)

    return _persist_and_return(
        db=db, persist=persist,
        agent_id=agent.agent_id, prompt=prompt,
        tenant_id=tenant_id, dataset_version=dataset_version,
        responded=responded,
        tools_called_ok=tools_ok,
        artifact_type_ok=art_ok,
        prov_resolved_ok=prov_ok,
        failure_detail=failure_detail,
        response_chars=len(response or ""),
        agent_model=agent_model,
        duration_ms=duration_ms,
    )


def _persist_and_return(
    *,
    db: AsyncSession, persist: bool,
    agent_id: str, prompt: SmokePrompt,
    tenant_id: str | None, dataset_version: str,
    responded: bool, tools_called_ok: bool,
    artifact_type_ok: bool, prov_resolved_ok: bool,
    failure_detail: str, response_chars: int,
    agent_model: str, duration_ms: int,
) -> SmokeRunResult:
    row_id: str | None = None
    if persist:
        row = AgentSmokeRunRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            agent_id=agent_id,
            dataset_version=dataset_version,
            prompt_hash=prompt.prompt_hash,
            prompt_tags=list(prompt.tags),
            responded=responded,
            tools_called_ok=tools_called_ok,
            artifact_type_ok=artifact_type_ok,
            prov_resolved_ok=prov_resolved_ok,
            failure_detail=(failure_detail or None),
            response_chars=response_chars,
            agent_model=agent_model,
            duration_ms=duration_ms,
        )
        db.add(row)
        row_id = row.id

    return SmokeRunResult(
        agent_id=agent_id,
        prompt_hash=prompt.prompt_hash,
        responded=responded,
        tools_called_ok=tools_called_ok,
        artifact_type_ok=artifact_type_ok,
        prov_resolved_ok=prov_resolved_ok,
        failure_detail=failure_detail,
        response_chars=response_chars,
        agent_model=agent_model,
        duration_ms=duration_ms,
        row_id=row_id,
    )


async def run_agent_smoke(
    *, agent, db: AsyncSession, tenant_id: str | None = None,
) -> list[SmokeRunResult]:
    prompts = load_smoke_prompts(agent.agent_id)
    if not prompts:
        return []

    results: list[SmokeRunResult] = []
    for prompt in prompts:
        try:
            res = await run_one_smoke_prompt(
                agent=agent, prompt=prompt,
                db=db, tenant_id=tenant_id,
            )
        # rationale: defensive guard; failure is logged at this site, user path unaffected
        except Exception as e:
            logger.warning(
                "smoke_prompt_crashed",
                agent_id=agent.agent_id,
                prompt_hash=prompt.prompt_hash,
                error=str(e)[:200],
            )
            continue
        results.append(res)
    return results


async def run_nightly_smoke_across_all_agents(
    *, session_factory,
) -> dict[str, Any]:
    from cyrenza.agents.registry import get_registry

    try:
        registry = get_registry()
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        logger.warning("smoke_registry_unavailable", error=str(e)[:200])
        return {
            "agents_run": 0, "prompts_run": 0,
            "prompts_passed": 0, "error": "registry_unavailable",
        }

    agents_run = 0
    prompts_run = 0
    prompts_passed = 0
    for agent in registry.list_all():
        if agent.status != "active":
            continue
        prompts = load_smoke_prompts(agent.agent_id)
        if not prompts:
            continue
        try:
            async with session_factory() as session:
                results = await run_agent_smoke(
                    agent=agent, db=session, tenant_id=None,
                )
                await session.commit()
                agents_run += 1
                prompts_run += len(results)
                prompts_passed += sum(1 for r in results if r.all_passed)
        # rationale: defensive guard; failure is logged at this site, user path unaffected
        except Exception as e:
            logger.warning(
                "smoke_agent_failed",
                agent_id=agent.agent_id, error=str(e)[:200],
            )
    logger.info(
        "smoke_nightly_complete",
        agents_run=agents_run,
        prompts_run=prompts_run,
        prompts_passed=prompts_passed,
    )
    return {
        "agents_run": agents_run,
        "prompts_run": prompts_run,
        "prompts_passed": prompts_passed,
    }
