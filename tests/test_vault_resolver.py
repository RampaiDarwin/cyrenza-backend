"""Vault folder → file ID resolver tests (Tranche 4 rewrite).

Pre-Tranche-4 the resolver had three resolution branches (explicit
row, implicit text path, deterministic hash). Now there's exactly one:
seed ``vault_folders`` rows + ``vault_files.folder_id`` FKs, then ask
:func:`resolve_folder_to_file_ids` to walk the subtree and collect
the file ids.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from unittest.mock import patch

import pytest

from cyrenza.models import VaultFileRow, VaultFolderRow
from cyrenza.vault.resolver import resolve_folder_to_file_ids

TENANT = "test-tenant"
WORKSPACE = "test-ws"


@dataclass
class _Auth:
    """Minimal duck-typed caller for ``apply_vault_acl`` (PR2.B1).

    ``resolve_folder_to_file_ids`` now requires a keyword-only ``auth``
    so confidential / restricted files are stripped via the vault ACL.
    These tests seed only workspace-level files owned by ``u1`` with no
    confidentiality, so a member-role caller in the same tenant/workspace
    sees every seeded file — the historical count assertions hold.
    """

    user_id: str = "u1"
    tenant_id: str = TENANT
    workspace_id: str = WORKSPACE
    role: str = "member"


import pytest_asyncio  # noqa: E402 — env setup must precede import


@pytest_asyncio.fixture
async def seeded_vault(db_session):
    """Insert vault_folders + vault_files using the new FK shape."""
    reports = VaultFolderRow(
        id="aabbccdd-1122-3344-5566-778899aabbcc",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        parent_id=None, name="reports", path="reports",
        owner_id="u1",
    )
    reports_2025 = VaultFolderRow(
        id=str(uuid.uuid4()),
        tenant_id=TENANT, workspace_id=WORKSPACE,
        parent_id=reports.id, name="2025", path="reports/2025",
        owner_id="u1",
    )
    legal = VaultFolderRow(
        id=str(uuid.uuid4()),
        tenant_id=TENANT, workspace_id=WORKSPACE,
        parent_id=None, name="legal", path="legal",
        owner_id="u1",
    )

    files = [
        VaultFileRow(
            id=str(uuid.uuid4()), tenant_id=TENANT, workspace_id=WORKSPACE,
            filename="q1.pdf", document_type="pdf", size_bytes=1000,
            storage_path="vault/q1.pdf", owner_id="u1", folder_id=reports.id,
        ),
        VaultFileRow(
            id=str(uuid.uuid4()), tenant_id=TENANT, workspace_id=WORKSPACE,
            filename="q2.pdf", document_type="pdf", size_bytes=2000,
            storage_path="vault/q2.pdf", owner_id="u1", folder_id=reports.id,
        ),
        VaultFileRow(
            id=str(uuid.uuid4()), tenant_id=TENANT, workspace_id=WORKSPACE,
            filename="annual.xlsx", document_type="xlsx", size_bytes=3000,
            storage_path="vault/annual.xlsx", owner_id="u1",
            folder_id=reports_2025.id,
        ),
        VaultFileRow(
            id=str(uuid.uuid4()), tenant_id=TENANT, workspace_id=WORKSPACE,
            filename="contract.docx", document_type="docx", size_bytes=5000,
            storage_path="vault/contract.docx", owner_id="u1",
            folder_id=legal.id,
        ),
    ]

    for f in (reports, reports_2025, legal):
        db_session.add(f)
    for r in files:
        db_session.add(r)
    await db_session.flush()
    return {"reports": reports, "reports_2025": reports_2025, "legal": legal}


@pytest.mark.asyncio
async def test_empty_list_returns_empty(db_session):
    with patch("cyrenza.vault.resolver.get_settings") as mock_settings:
        mock_settings.return_value.vault_folder_file_limit = 1000
        result = await resolve_folder_to_file_ids(
            [], TENANT, WORKSPACE, db_session, auth=_Auth(),
        )
    assert result == []


@pytest.mark.asyncio
async def test_resolve_folder_id_returns_files(db_session, seeded_vault):
    """A known folder_id resolves to its direct + descendant files."""
    with patch("cyrenza.vault.resolver.get_settings") as mock_settings:
        mock_settings.return_value.vault_folder_file_limit = 1000
        result = await resolve_folder_to_file_ids(
            [seeded_vault["reports"].id], TENANT, WORKSPACE, db_session,
            auth=_Auth(),
        )
    # 2 directly in reports + 1 in reports/2025
    assert len(result) == 3


@pytest.mark.asyncio
async def test_unrelated_folder_isolated(db_session, seeded_vault):
    """Resolving 'legal' returns only the legal file, not reports'."""
    with patch("cyrenza.vault.resolver.get_settings") as mock_settings:
        mock_settings.return_value.vault_folder_file_limit = 1000
        result = await resolve_folder_to_file_ids(
            [seeded_vault["legal"].id], TENANT, WORKSPACE, db_session,
            auth=_Auth(),
        )
    assert len(result) == 1


@pytest.mark.asyncio
async def test_max_files_cap(db_session, seeded_vault):
    with patch("cyrenza.vault.resolver.get_settings") as mock_settings:
        mock_settings.return_value.vault_folder_file_limit = 1000
        result = await resolve_folder_to_file_ids(
            [seeded_vault["reports"].id], TENANT, WORKSPACE, db_session,
            auth=_Auth(), max_files=2,
        )
    assert len(result) == 2


@pytest.mark.asyncio
async def test_recursive_subfolder(db_session, seeded_vault):
    """Files in nested folders are included via path-prefix walk."""
    with patch("cyrenza.vault.resolver.get_settings") as mock_settings:
        mock_settings.return_value.vault_folder_file_limit = 1000
        result = await resolve_folder_to_file_ids(
            [seeded_vault["reports"].id], TENANT, WORKSPACE, db_session,
            auth=_Auth(),
        )
    assert len(result) == 3


@pytest.mark.asyncio
async def test_unresolvable_folder_id_returns_empty(db_session, seeded_vault):
    fake_id = "deadbeef-dead-beef-dead-beefdeadbeef"
    with patch("cyrenza.vault.resolver.get_settings") as mock_settings:
        mock_settings.return_value.vault_folder_file_limit = 1000
        result = await resolve_folder_to_file_ids(
            [fake_id], TENANT, WORKSPACE, db_session,
            auth=_Auth(),
        )
    assert result == []


@pytest.mark.asyncio
async def test_cross_tenant_isolation(db_session, seeded_vault):
    """A folder_id from a different tenant doesn't resolve."""
    with patch("cyrenza.vault.resolver.get_settings") as mock_settings:
        mock_settings.return_value.vault_folder_file_limit = 1000
        result = await resolve_folder_to_file_ids(
            [seeded_vault["reports"].id], "other-tenant", WORKSPACE, db_session,
            auth=_Auth(tenant_id="other-tenant"),
        )
    assert result == []


@pytest.mark.asyncio
async def test_only_ready_files_returned(db_session, seeded_vault):
    """Files with status != 'ready' (pending / failed) are excluded."""
    pending_file = VaultFileRow(
        id=str(uuid.uuid4()), tenant_id=TENANT, workspace_id=WORKSPACE,
        filename="pending.pdf", document_type="pdf", size_bytes=100,
        storage_path="vault/pending.pdf", owner_id="u1",
        folder_id=seeded_vault["reports"].id,
        status="pending",
    )
    db_session.add(pending_file)
    await db_session.flush()

    with patch("cyrenza.vault.resolver.get_settings") as mock_settings:
        mock_settings.return_value.vault_folder_file_limit = 1000
        result = await resolve_folder_to_file_ids(
            [seeded_vault["reports"].id], TENANT, WORKSPACE, db_session,
            auth=_Auth(),
        )
    assert pending_file.id not in result
    assert len(result) == 3  # unchanged from earlier
