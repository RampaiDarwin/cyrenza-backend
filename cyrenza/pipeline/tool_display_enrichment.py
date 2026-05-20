"""Server-side name-resolution for tool progress chips.

Phase H.8 server-rendered chips show ``display_label`` to the user as
each tool runs. The base label is computed by
:func:`cyrenza.pipeline.tool_display.make_tool_display_label` from the
raw tool args. For vault-side tools, those args carry UUIDs
(``file_id``, ``folder_id``) which render as unreadable strings in
the chip:

  Reading 1272496f-e768-46fe-a5ca-ba396d3a16f7 for "LTM EBITDA…"
  Reading folder c9feacf7-8e80-4638-8fcd-df2a9bce7c3f

This module wraps the base label with a DB-backed resolve step that
substitutes UUIDs with the human-readable name (folder name, file
filename) before the chip ships:

  Reading "Q4 Diligence Pack" for "LTM EBITDA…"
  Reading folder "Project Triton Diligence Materials"

The resolved label is what the FE renders during the turn AND what
gets baked onto ``MessageRow.tool_calls[i].display_label`` for the
post-completion render — so reloading the conversation later still
shows readable names, not stale UUIDs.

Safety rules:
  * Tenant + workspace scoped. A folder/file from another tenant or
    workspace MUST NOT resolve — falls back to the UUID label.
  * Fail-open. Any lookup error returns the original label; the chip
    never crashes the stream.
  * Bounded cost. The caller supplies a per-round cache so the same
    file_id queried by ``vault_fetch_chunks`` and ``vault_fetch_file``
    is one DB hit, not two.
"""

from __future__ import annotations

import re
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# Vault tools whose chip labels benefit from name resolution.
_VAULT_FILE_TOOLS: frozenset[str] = frozenset({
    "vault_fetch_file",
    "vault_fetch_chunks",
    "document_extract",
})
_VAULT_FOLDER_TOOLS: frozenset[str] = frozenset({
    "vault_fetch_folder",
    "vault_analyze_folder",
})


# UUID pattern — matches the canonical 8-4-4-4-12 hex form. Conservative:
# only substitutes substrings that look like proper UUIDs, so a folder
# named "Q1 2026 Plan" containing hex characters isn't accidentally
# pattern-matched.
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


async def _resolve_file_name(
    *, file_id: str, tenant_id: str, workspace_id: str | None,
    db: AsyncSession, cache: dict[str, str | None],
) -> str | None:
    """Return the file's ``filename`` or None when not visible.

    Scoped to (tenant_id, workspace_id) so cross-tenant access is
    impossible. Workspace_id is checked when supplied; the file may
    span workspaces for shared-workspace cases — tenant scope still
    holds.
    """
    cache_key = f"file:{file_id}"
    if cache_key in cache:
        return cache[cache_key]
    try:
        from cyrenza.models import VaultFileRow
        stmt = select(VaultFileRow.filename).where(
            VaultFileRow.id == file_id,
            VaultFileRow.tenant_id == tenant_id,
        )
        if workspace_id:
            stmt = stmt.where(VaultFileRow.workspace_id == workspace_id)
        result = (await db.execute(stmt)).scalar_one_or_none()
        cache[cache_key] = result
        return result
    # rationale: chip label is advisory; never let a DB error crash the stream
    except Exception as exc:
        logger.debug(
            "tool_chip_file_resolve_failed",
            file_id=file_id[:36], error=str(exc)[:200],
        )
        cache[cache_key] = None
        return None


async def _resolve_folder_name(
    *, folder_id: str, tenant_id: str, workspace_id: str | None,
    db: AsyncSession, cache: dict[str, str | None],
) -> str | None:
    """Return the folder's ``name`` or None when not visible."""
    cache_key = f"folder:{folder_id}"
    if cache_key in cache:
        return cache[cache_key]
    try:
        from cyrenza.models import VaultFolderRow
        stmt = select(VaultFolderRow.name).where(
            VaultFolderRow.id == folder_id,
            VaultFolderRow.tenant_id == tenant_id,
        )
        if workspace_id:
            stmt = stmt.where(VaultFolderRow.workspace_id == workspace_id)
        result = (await db.execute(stmt)).scalar_one_or_none()
        cache[cache_key] = result
        return result
    # rationale: chip label is advisory; never let a DB error crash the stream
    except Exception as exc:
        logger.debug(
            "tool_chip_folder_resolve_failed",
            folder_id=folder_id[:36], error=str(exc)[:200],
        )
        cache[cache_key] = None
        return None


async def enrich_display_label(
    *,
    base_label: str,
    tool_name: str,
    args: dict[str, Any],
    db: AsyncSession,
    tenant_id: str,
    workspace_id: str | None,
    cache: dict[str, str | None],
) -> str:
    """Return ``base_label`` with any vault UUIDs resolved to names —
    AND, if the template didn't reference the UUID at all, append the
    resolved name as a context tail so the chip is always specific.

    Two substitution paths:

      1. **In-place replace** — when the template HAS a ``{folder}``
         or ``{filename}`` placeholder that already substituted the
         UUID into the label. We replace the UUID with the quoted
         human name in-line.

      2. **Tail append** (2026-05-11) — when the template is generic
         (no placeholder) so the UUID never made it into the label.
         The chip would otherwise be the same text on every call
         regardless of which folder/file is being read. We append
         " — “Folder Name”" before the trailing ellipsis so the chip
         is always specific.

    Together these handle both well-authored and generic templates
    uniformly. ~54% of agent ``vault_fetch_folder`` templates lack a
    placeholder; this path fixes them all without YAML rewrites.

    ``cache`` is a per-round dict the caller maintains. Subsequent
    calls with the same UUID hit the cache, not the DB.

    Returns the base label unchanged on any resolve failure.
    """
    if not base_label or not isinstance(args, dict):
        return base_label

    def _append_name(label: str, name: str) -> str:
        """Append ``— "Name"`` before any trailing ellipsis. Idempotent
        — if the quoted name is already in the label, no-op."""
        quoted = f"“{name}”"
        if quoted in label:
            return label
        # Strip trailing whitespace + ellipsis, append, restore.
        stripped = label.rstrip()
        had_ellipsis = stripped.endswith("…")
        if had_ellipsis:
            stripped = stripped[:-1].rstrip()
        return f"{stripped} — {quoted}" + ("…" if had_ellipsis else "")

    # File-id resolution.
    if tool_name in _VAULT_FILE_TOOLS:
        file_id = args.get("file_id") or args.get("id") or ""
        if isinstance(file_id, str) and _UUID_RE.fullmatch(file_id):
            filename = await _resolve_file_name(
                file_id=file_id, tenant_id=tenant_id,
                workspace_id=workspace_id, db=db, cache=cache,
            )
            if filename:
                if file_id in base_label:
                    # Path 1 — template substituted the UUID; replace
                    # it with the quoted human filename.
                    base_label = base_label.replace(
                        file_id, f"“{filename}”",
                    )
                else:
                    # Path 2 — template was generic; append the name.
                    base_label = _append_name(base_label, filename)

    # Folder-id resolution.
    if tool_name in _VAULT_FOLDER_TOOLS:
        folder_id = args.get("folder_id") or args.get("folder") or ""
        if isinstance(folder_id, str) and _UUID_RE.fullmatch(folder_id):
            folder_name = await _resolve_folder_name(
                folder_id=folder_id, tenant_id=tenant_id,
                workspace_id=workspace_id, db=db, cache=cache,
            )
            if folder_name:
                if folder_id in base_label:
                    base_label = base_label.replace(
                        folder_id, f"“{folder_name}”",
                    )
                else:
                    base_label = _append_name(base_label, folder_name)

    return base_label


__all__ = ["enrich_display_label"]
