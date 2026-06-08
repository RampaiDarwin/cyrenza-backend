"""Per-tenant bootstrap — T-AE Phase 1 P1.3 + P1.4.

Every time a tenant is created (signup / admin create), this module
seeds the tenant with the industry-appropriate defaults so day-1
experience is practitioner-grade rather than empty:

  * **P1.3 house style** — one :class:`FirmHouseStyleRow` per tenant,
    populated from the industry default in
    ``cyrenza/agents/definitions/_defaults/house_styles/{industry}.yaml``.
    If the tenant spans multiple industries the first industry wins
    (house style is one-per-tenant; admins override via
    ``/v1/admin/firm-knowledge/house-style``).

  * **P1.4 workflow library** — one :class:`WorkflowRow` +
    :class:`WorkflowRevisionRow` per default workflow, pulled from
    ``cyrenza/agents/definitions/_defaults/workflows/{industry}/
    workflows.yaml``. Each workflow gets revision 1. Revision content
    is validated against :class:`WorkflowSpec` at insert time; a bad
    default YAML fails loud rather than shipping broken seed data.

The function is **idempotent**:

  * House style — unique (tenant_id) constraint means the row either
    exists or does not; re-running bootstrap no-ops.
  * Workflows — unique (tenant_id, workspace_id, name) is not enforced
    by the DB, so idempotency is enforced at the function level: we
    skip inserting a workflow whose (workspace_id, name) already
    exists.

Failures inside bootstrap never break signup. The function catches
every exception at the row level and logs; a best-effort result
object is returned to the caller so the caller can surface a warning
if something came back empty.

**File discovery.** Defaults live on disk at
``cyrenza/agents/definitions/_defaults/`` — same tree that the
:class:`AgentRegistry` scans. Files are read lazily (not at import
time) so test fixtures can stub them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog
import yaml
from sqlalchemy import select

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------


# Path to the on-disk defaults tree. Tests can monkey-patch this.
DEFAULTS_ROOT: Path = (
    Path(__file__).parent.parent / "agents" / "definitions" / "_defaults"
)

# Recognised industry slugs — mirror cyrenza.rollout.phase7.INDUSTRIES.
# Kept local here too so this module stays import-cycle-free.
SUPPORTED_INDUSTRIES: tuple[str, ...] = (
    "legal",
    "finance",
    "insurance",
    "commercial_real_estate",
    "residential_real_estate",
    "consulting",
    "marketing",
    "business",
)


# ---------------------------------------------------------------------------
# Result shape
# ---------------------------------------------------------------------------


@dataclass
class BootstrapResult:
    """Summary of what the bootstrap did — returned to caller for logging."""

    tenant_id: str
    industries_considered: list[str] = field(default_factory=list)
    house_style_installed: bool = False
    house_style_skipped_existing: bool = False
    workflows_installed: int = 0
    workflows_skipped_existing: int = 0
    errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# YAML loaders
# ---------------------------------------------------------------------------


def _load_house_style_yaml(industry: str) -> dict[str, Any] | None:
    """Load the house-style seed YAML for an industry; None if missing."""
    path = DEFAULTS_ROOT / "house_styles" / f"{industry}.yaml"
    if not path.exists():
        return None
    try:
        with path.open() as f:
            data = yaml.safe_load(f) or {}
        if not isinstance(data, dict):
            return None
        return data
    # rationale: bootstrap best-effort; unreadable seed file logs + skips
    except Exception as exc:
        logger.warning(
            "bootstrap_house_style_load_failed",
            industry=industry,
            path=str(path),
            error=str(exc),
        )
        return None


def _load_workflow_library_yaml(industry: str) -> list[dict[str, Any]]:
    """Load the workflow-library seed YAML for an industry; empty list if missing."""
    path = DEFAULTS_ROOT / "workflows" / industry / "workflows.yaml"
    if not path.exists():
        return []
    try:
        with path.open() as f:
            data = yaml.safe_load(f) or {}
        workflows = data.get("workflows") or []
        if not isinstance(workflows, list):
            return []
        return workflows
    # rationale: bootstrap best-effort; unreadable seed file logs + skips
    except Exception as exc:
        logger.warning(
            "bootstrap_workflow_library_load_failed",
            industry=industry,
            path=str(path),
            error=str(exc),
        )
        return []


# ---------------------------------------------------------------------------
# House style installer (P1.3)
# ---------------------------------------------------------------------------


async def _install_house_style(
    tenant_id: str,
    industry: str,
    session: AsyncSession,
    result: BootstrapResult,
) -> None:
    """Install the industry default FirmHouseStyleRow for a tenant.

    Idempotent: returns early if the tenant already has a house-style row.
    """
    from cyrenza.models import FirmHouseStyleRow

    existing = await session.execute(
        select(FirmHouseStyleRow).where(FirmHouseStyleRow.tenant_id == tenant_id)
    )
    if existing.scalar_one_or_none() is not None:
        result.house_style_skipped_existing = True
        return

    seed = _load_house_style_yaml(industry)
    if seed is None:
        result.errors.append(f"house-style seed missing for industry={industry}")
        return

    try:
        row = FirmHouseStyleRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            drafting_conventions=seed.get("drafting_conventions") or {},
            boilerplate_disclaimers=seed.get("boilerplate_disclaimers") or {},
            section_label_aliases=seed.get("section_label_aliases") or {},
            preferred_heading_depth=int(seed.get("preferred_heading_depth", 3)),
            preferred_voice=seed.get("preferred_voice") or "third_person_formal",
            preferred_positions=seed.get("preferred_positions") or [],
        )
        session.add(row)
        await session.flush()
        result.house_style_installed = True
    # rationale: bootstrap best-effort; row-level insert failure is logged + skipped
    except Exception as exc:
        result.errors.append(f"house-style insert failed for industry={industry}: {exc}")
        logger.warning(
            "bootstrap_house_style_insert_failed",
            tenant_id=tenant_id,
            industry=industry,
            error=str(exc),
        )


# ---------------------------------------------------------------------------
# Workflow library installer (P1.4)
# ---------------------------------------------------------------------------


async def _install_workflow_library(
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    industry: str,
    session: AsyncSession,
    result: BootstrapResult,
) -> None:
    """Install the industry default workflow library for a tenant.

    Each default workflow becomes one WorkflowRow + one initial
    WorkflowRevisionRow (revision 1). Idempotent on
    (workspace_id, name) — skips a workflow whose name already exists
    in the workspace.
    """
    from cyrenza.models import WorkflowRevisionRow, WorkflowRow, WorkflowSpec

    seed_workflows = _load_workflow_library_yaml(industry)
    if not seed_workflows:
        return

    for seed in seed_workflows:
        try:
            name = (seed.get("name") or "").strip()
            if not name:
                continue

            # Idempotency check — skip if a workflow with this name
            # already lives in the workspace.
            exists_stmt = select(WorkflowRow).where(
                WorkflowRow.workspace_id == workspace_id,
                WorkflowRow.name == name,
            )
            if (await session.execute(exists_stmt)).scalar_one_or_none():
                result.workflows_skipped_existing += 1
                continue

            # Validate the spec via the Pydantic model — a bad seed fails loud.
            spec_payload = seed.get("spec") or {}
            validated_spec = WorkflowSpec(**spec_payload)

            workflow_id = str(uuid.uuid4())
            revision_id = str(uuid.uuid4())

            # Break the workflows <-> workflow_revisions insert cycle. The ORM
            # declares BOTH workflows.current_revision_id -> workflow_revisions
            # AND workflow_revisions.workflow_id -> workflows as FKs, so a single
            # flush can't order the pair; SQLAlchemy inserts the revision first
            # and the DB-enforced workflow_id FK explodes
            # (ForeignKeyViolationError). Insert the workflow with a NULL
            # pointer, flush, insert the revision (workflow now exists), then set
            # the pointer. Wrap in a SAVEPOINT so a single bad seed rolls back
            # only itself — NOT the surrounding signup transaction. The original
            # bug poisoned the whole session and turned a best-effort bootstrap
            # failure into a signup 500.
            async with session.begin_nested():
                workflow = WorkflowRow(
                    id=workflow_id,
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    created_by=user_id,
                    name=name,
                    description=seed.get("description") or "",
                    icon=seed.get("icon"),
                    status="active",
                    current_revision_id=None,
                    source_conversation_id=None,
                )
                session.add(workflow)
                await session.flush()

                revision = WorkflowRevisionRow(
                    id=revision_id,
                    workflow_id=workflow_id,
                    revision_number=1,
                    created_by=user_id,
                    change_note="initial default seed",
                    spec=validated_spec.model_dump(),
                )
                session.add(revision)
                await session.flush()

                workflow.current_revision_id = revision_id
                await session.flush()

            result.workflows_installed += 1

        # rationale: bootstrap best-effort; row-level insert failure is logged + skipped
        except Exception as exc:
            result.errors.append(
                f"workflow insert failed (industry={industry}, "
                f"name={seed.get('name')}): {exc}"
            )
            logger.warning(
                "bootstrap_workflow_insert_failed",
                tenant_id=tenant_id,
                industry=industry,
                workflow_name=seed.get("name"),
                error=str(exc),
            )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def install_defaults_for_tenant(
    tenant_id: str,
    industries: list[str] | None,
    session: AsyncSession,
    *,
    workspace_id: str | None = None,
    user_id: str | None = None,
) -> BootstrapResult:
    """Install industry defaults for a freshly-created tenant.

    Parameters
    ----------
    tenant_id:
        The newly created :class:`TenantRow.id`.
    industries:
        The tenant's ``enabled_industries`` list. The bootstrap picks
        the first supported industry for house style (house style is
        one-per-tenant) and installs workflows for every supported
        industry in the list (workflows are many-per-tenant).
    session:
        Open :class:`AsyncSession`. The caller is responsible for the
        surrounding ``commit()``.
    workspace_id:
        The tenant's default workspace id, required for workflow
        installation. If ``None``, workflow installation is skipped.
    user_id:
        The tenant's first user (owner) — used as ``created_by`` on
        workflow + revision rows. If ``None``, workflow installation
        is skipped.

    Returns
    -------
    :class:`BootstrapResult`
        Summary of what was installed vs skipped. Always returned —
        never raises.

    Notes
    -----
    This function is intentionally forgiving: any per-row error is
    logged + captured in the result's ``errors`` list, but the
    function always returns normally. Bootstrap failures must not
    break the tenant-creation transaction.
    """
    result = BootstrapResult(tenant_id=tenant_id)

    normalised: list[str] = []
    for ind in industries or []:
        slug = (ind or "").strip().lower()
        if slug in SUPPORTED_INDUSTRIES and slug not in normalised:
            normalised.append(slug)

    result.industries_considered = normalised

    if not normalised:
        logger.info(
            "bootstrap_no_industries",
            tenant_id=tenant_id,
        )
        return result

    # House style — one per tenant; first industry wins.
    await _install_house_style(
        tenant_id=tenant_id,
        industry=normalised[0],
        session=session,
        result=result,
    )

    # Workflows — installed for every supported industry in the list,
    # subject to having a workspace + user context.
    if workspace_id and user_id:
        for industry in normalised:
            await _install_workflow_library(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                industry=industry,
                session=session,
                result=result,
            )

    logger.info(
        "bootstrap_complete",
        tenant_id=tenant_id,
        industries=normalised,
        house_style_installed=result.house_style_installed,
        house_style_skipped=result.house_style_skipped_existing,
        workflows_installed=result.workflows_installed,
        workflows_skipped=result.workflows_skipped_existing,
        errors=len(result.errors),
    )
    return result
