"""Catalog workflow loader — Phase G1.

Reads ``cyrenza/agents/catalog/**/*.yaml`` at startup, validates each
against the ``WorkflowSpec`` Pydantic model (with the new ``catalog``
block populated), and upserts the workflows into a platform-owned
tenant + workspace so they appear in ``/v1/catalog/procedures``.

Design notes
------------

**Platform-owned, not per-tenant.** Catalog workflows are pre-shipped
property of the platform, not of any one customer. They live under a
single ``platform-catalog`` tenant + workspace + system user. Tenants
*invoke* them via the catalog run endpoint, but never own them. This
avoids replicating 500+ rows across N tenants and keeps catalog
upgrades atomic — one file change in this repo, one re-seed at
deploy.

**RLS bypass for the seeder.** The seeder writes across the platform
tenant from a request-less startup context where ``_current_tenant_id``
is None. It runs ``SET LOCAL app.is_admin = 'true'`` per transaction
just like ``_seed_dev_user`` and the connector sync engine.

**Idempotent.** Each catalog YAML's ``workflow_id`` is its stable key
across restarts. On re-seed:

  * If no ``WorkflowRow`` exists for the id → insert workflow + first
    revision. ``revision_number = 1``.
  * If a workflow exists and the spec hash matches the latest revision
    → no-op.
  * If a workflow exists and the spec differs → insert a NEW revision
    (revision_number = N+1) and point ``current_revision_id`` at it.
    Old revisions stay; users who ran the prior version see the prior
    spec in their audit trail. Same contract as the user-facing PATCH
    workflow path.

This file deliberately does not import the run pipeline — the loader's
job is content-on-disk → DB. Execution happens through the existing
``/v1/workflows/{id}/run`` handler, which is reused by the catalog
run endpoint in G2.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable
from pathlib import Path

import structlog
import yaml
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    CatalogBlock,
    TenantRow,
    UserRow,
    WorkflowRevisionRow,
    WorkflowRow,
    WorkflowSpec,
    WorkspaceRow,
)

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Platform tenancy constants — owners of every catalog workflow.
# These IDs are reserved; no real tenant may use them (see the validate-
# tenant-id ingress guard which rejects platform IDs in JWTs / API keys).
# ---------------------------------------------------------------------------

PLATFORM_TENANT_ID = "platform-catalog"
PLATFORM_WORKSPACE_ID = "platform-catalog-ws"
PLATFORM_USER_ID = "platform-catalog-bot"

# Catalog YAML files live here, organised by vertical / practice area.
CATALOG_ROOT = (
    Path(__file__).resolve().parent.parent / "agents" / "catalog"
)


# ---------------------------------------------------------------------------
# Public entry — called once from the lifespan startup pass.
# ---------------------------------------------------------------------------


async def seed_catalog_workflows(session: AsyncSession) -> dict[str, int]:
    """Read every YAML under CATALOG_ROOT and upsert it. Returns a count
    summary keyed by ``inserted`` / ``revised`` / ``unchanged`` /
    ``failed`` / ``archived``. Caller is responsible for opening the
    transaction and setting admin bypass.

    Safe to call multiple times. Failed YAMLs are logged and skipped;
    a single bad file does not abort the seed.

    **Self-healing.** The upsert loop only ever adds or updates. After
    it runs, a reconcile pass flips any *catalog* row whose YAML no
    longer exists on disk from ``status='active'`` to ``'archived'``.
    Without it, a workflow removed from disk (e.g. the CRE-refocus chop)
    would linger as a stale active gallery entry that 424s on run. The
    flip is reversible — the gallery filters ``status == 'active'`` so
    archiving hides the row while preserving its revision/run history;
    re-adding the YAML re-activates it on the next seed. The reconcile
    is *skipped* whenever any YAML failed to parse this run, so a
    transient bad edit can never archive a good row.
    """
    summary = {
        "inserted": 0, "revised": 0, "unchanged": 0,
        "failed": 0, "archived": 0,
    }

    if not CATALOG_ROOT.exists():
        logger.info("catalog_root_missing", path=str(CATALOG_ROOT))
        return summary

    # Phase 1 — make sure the platform tenant exists. The catalog can
    # only land if its FK targets do.
    await _ensure_platform_tenancy(session)

    # Phase 2 — walk YAMLs. Each one yields (workflow_id, name, spec).
    seen_ids: set[str] = set()
    for yaml_path in _iter_catalog_yamls():
        try:
            workflow_id, name, spec = _load_yaml_into_spec(yaml_path)
        except Exception as e:  # rationale: per-file fail-open; one bad YAML must not block seeding
            logger.warning(
                "catalog_yaml_load_failed",
                path=str(yaml_path),
                error=str(e)[:300],
            )
            summary["failed"] += 1
            continue

        seen_ids.add(workflow_id)
        outcome = await _upsert_catalog_workflow(
            session, workflow_id=workflow_id, name=name, spec=spec,
        )
        summary[outcome] += 1

    # Phase 3 — reconcile: archive catalog rows whose YAML is gone. Skip
    # entirely if any file failed to parse this run (we can't tell a
    # deleted workflow from one whose YAML is transiently broken, so the
    # safe move is to leave every row untouched until the parse is clean).
    if seen_ids and summary["failed"] == 0:
        result = await session.execute(
            update(WorkflowRow)
            .where(
                WorkflowRow.is_catalog_entry.is_(True),
                WorkflowRow.status == "active",
                WorkflowRow.id.notin_(seen_ids),
            )
            .values(status="archived")
        )
        summary["archived"] = int(result.rowcount or 0)
    elif summary["failed"]:
        logger.warning(
            "catalog_reconcile_skipped_parse_failures",
            failed=summary["failed"],
        )

    logger.info("catalog_seed_complete", **summary)
    return summary


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _ensure_platform_tenancy(session: AsyncSession) -> None:
    """Idempotently create the platform tenant + workspace + bot user.
    All three are FK targets for catalog WorkflowRow inserts."""
    existing_tenant = await session.get(TenantRow, PLATFORM_TENANT_ID)
    if not existing_tenant:
        session.add(TenantRow(
            id=PLATFORM_TENANT_ID,
            name="Cyrenza Platform Catalog",
            slug="platform-catalog",
            plan="enterprise",
            enabled_industries=[
                "business", "commercial_real_estate", "consulting", "finance",
                "insurance", "legal", "marketing", "residential_real_estate",
            ],
        ))
        await session.flush()

    existing_user = await session.get(UserRow, PLATFORM_USER_ID)
    if not existing_user:
        session.add(UserRow(
            id=PLATFORM_USER_ID,
            tenant_id=PLATFORM_TENANT_ID,
            email="catalog-bot@cyrenza.platform",
            username="catalog-bot",
            password_hash="!disabled",  # never used; bot account
            role="owner",
            status="active",
            email_verified=True,
            profile={"first_name": "Catalog", "last_name": "Bot"},
        ))
        await session.flush()

    existing_ws = await session.get(WorkspaceRow, PLATFORM_WORKSPACE_ID)
    if not existing_ws:
        session.add(WorkspaceRow(
            id=PLATFORM_WORKSPACE_ID,
            tenant_id=PLATFORM_TENANT_ID,
            name="Catalog Workspace",
            slug="platform-catalog",
            owner_id=PLATFORM_USER_ID,
            is_personal=False,
        ))
        await session.flush()


def _iter_catalog_yamls() -> Iterable[Path]:
    """Yield every .yaml under CATALOG_ROOT, recursively. Skips dotfiles,
    the convention-anchor ``_template.yaml``, and anything under an
    ``_archived`` directory (the CRE-refocus shelf — 2026-06-15; shelved
    verticals live there reversibly, like agents/definitions/_archived)."""
    for root, dirs, files in os.walk(CATALOG_ROOT):
        # prune archived/shelved subtrees in place so os.walk skips them
        dirs[:] = [d for d in dirs if d != "_archived" and not d.startswith(".")]
        for name in files:
            if not name.endswith(".yaml") and not name.endswith(".yml"):
                continue
            if name.startswith(".") or name == "_template.yaml":
                continue
            yield Path(root) / name


def _load_yaml_into_spec(yaml_path: Path) -> tuple[str, str, WorkflowSpec]:
    """Parse a catalog YAML and validate through ``WorkflowSpec``.

    Returns ``(workflow_id, display_name, spec)``. ``display_name`` lands
    on ``WorkflowRow.name``; ``spec`` lands on the WorkflowRevisionRow.

    Catalog YAML format::

        workflow_id: cap-markets.markup-underwriting-agreement
        name: Draft Markup of Underwriting Agreement
        catalog:
          vertical: legal
          practice_area: capital_markets
          deliverable_type: markup_document
          description: ...
          required_inputs: [...]
          ...
        spec:
          intent: |
            ...
          agent_id: cy-capital-markets
          procedure: |
            ...
          house_rules: |
            ...
          golden_examples: []
          # ... any other WorkflowSpec fields

    The ``catalog`` block is moved INTO the spec dict (since
    ``WorkflowSpec`` carries it in G1). The top-level ``name`` is a
    workflow-row concern, returned alongside the spec.
    """
    raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"YAML root must be a mapping; got {type(raw).__name__}")

    workflow_id = raw.get("workflow_id")
    if not workflow_id:
        raise ValueError("missing required field: workflow_id")

    name = raw.get("name") or ""
    if not name:
        raise ValueError("missing required field: name")

    spec_dict = dict(raw.get("spec") or {})
    catalog_block = raw.get("catalog")
    if catalog_block is not None:
        # Validate as a CatalogBlock first for a clearer error message
        # when a catalog YAML is malformed (vs. the WorkflowSpec error
        # mentioning every other field).
        CatalogBlock.model_validate(catalog_block)
        spec_dict["catalog"] = catalog_block

    # Carry top-level workflow-row fields onto the spec dict so the
    # upsert can read everything from one place.
    spec_dict.setdefault("agent_id", raw.get("agent_id"))

    spec = WorkflowSpec.model_validate(spec_dict)
    if spec.catalog is None:
        raise ValueError(
            "catalog YAML missing required catalog block — every file under "
            "agents/catalog must declare catalog metadata"
        )

    return workflow_id, name, spec


def _spec_hash(spec: WorkflowSpec) -> str:
    """Stable content hash used to detect spec changes between re-seeds."""
    payload = spec.model_dump(mode="json", exclude_none=False)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _upsert_catalog_workflow(
    session: AsyncSession,
    *,
    workflow_id: str,
    name: str,
    spec: WorkflowSpec,
) -> str:
    """Idempotent upsert returning ``"inserted"`` / ``"revised"`` /
    ``"unchanged"``. Caller manages the transaction.

    Spec-hash comparison decides revision creation:
      * existing latest revision hash == new hash → unchanged
      * different hash → new revision row + workflow.current_revision_id update
      * no workflow row → insert workflow + first revision
    """
    # The workflow's top-line metadata comes from spec + catalog block.
    catalog = spec.catalog
    assert catalog is not None  # validated by _load_yaml_into_spec

    # Try to load existing.
    existing: WorkflowRow | None = await session.get(WorkflowRow, workflow_id)

    if existing is None:
        session.add(WorkflowRow(
            id=workflow_id,
            tenant_id=PLATFORM_TENANT_ID,
            workspace_id=PLATFORM_WORKSPACE_ID,
            created_by=PLATFORM_USER_ID,
            name=name,
            description=catalog.description,
            status="active",
            is_catalog_entry=True,
            catalog_vertical=catalog.vertical,
            catalog_practice_area=catalog.practice_area,
            catalog_deliverable_type=catalog.deliverable_type,
        ))
        await session.flush()
        rev_id = await _insert_revision(
            session, workflow_id=workflow_id, revision_number=1, spec=spec,
        )
        await session.execute(
            text("UPDATE workflows SET current_revision_id = :rid "
                 "WHERE id = :wid"),
            {"rid": rev_id, "wid": workflow_id},
        )
        return "inserted"

    # Existing — compare hash.
    latest_rev: WorkflowRevisionRow | None = None
    if existing.current_revision_id:
        latest_rev = await session.get(
            WorkflowRevisionRow, existing.current_revision_id,
        )
    if latest_rev is not None:
        existing_hash = _spec_hash(WorkflowSpec.model_validate(latest_rev.spec))
        if existing_hash == _spec_hash(spec):
            # Still refresh the denormalized columns + name + description in
            # case a catalog metadata-only change (e.g., renaming or fixing
            # estimated_duration) coincides with no spec change. Safe no-op
            # when truly unchanged.
            existing.name = name
            existing.description = catalog.description
            existing.catalog_vertical = catalog.vertical
            existing.catalog_practice_area = catalog.practice_area
            existing.catalog_deliverable_type = catalog.deliverable_type
            return "unchanged"

    # Hash differs → new revision.
    next_number = ((latest_rev.revision_number if latest_rev else 0) + 1)
    rev_id = await _insert_revision(
        session, workflow_id=workflow_id,
        revision_number=next_number, spec=spec,
    )
    existing.name = name
    existing.description = catalog.description
    existing.catalog_vertical = catalog.vertical
    existing.catalog_practice_area = catalog.practice_area
    existing.catalog_deliverable_type = catalog.deliverable_type
    existing.current_revision_id = rev_id
    return "revised"


async def _insert_revision(
    session: AsyncSession,
    *,
    workflow_id: str,
    revision_number: int,
    spec: WorkflowSpec,
) -> str:
    """Insert a WorkflowRevisionRow and return its id."""
    rev = WorkflowRevisionRow(
        workflow_id=workflow_id,
        revision_number=revision_number,
        created_by=PLATFORM_USER_ID,
        change_note=f"catalog-seed r{revision_number}",
        spec=spec.model_dump(mode="json"),
    )
    session.add(rev)
    await session.flush()
    return rev.id
