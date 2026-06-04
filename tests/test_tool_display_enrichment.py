"""Tool chip name resolution — UUIDs → human-readable names.

The Phase H.8 server-rendered chip carries a ``display_label`` that
the FE paints verbatim. When the model calls ``vault_fetch_folder``
with a UUID ``folder_id``, the base label reads "Reading folder
c9feacf7-8e80-4638-...". This module rewrites that with the resolved
folder name before the chip ships.

Tests pin:
  * Folder UUID → folder name substitution
  * File UUID → filename substitution (vault_fetch_file,
    vault_fetch_chunks, document_extract)
  * Tenant isolation — cross-tenant lookups must NOT resolve
  * Workspace isolation — cross-workspace lookups must NOT resolve
  * Missing row → fall back to the UUID (label unchanged)
  * Cache — same UUID looked up twice in one round hits the cache
  * Non-vault tool names → pass through unchanged
  * Non-UUID args (e.g. a name passed by mistake) → pass through
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.models import (
    TenantRow,
    UserRow,
    VaultFileRow,
    VaultFolderRow,
    WorkspaceRow,
)
from cyrenza.pipeline.tool_display_enrichment import enrich_display_label


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "chip_enrich_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


# Use canonical UUID-shape strings so the _UUID_RE in the module matches.
TENANT_A = "11111111-1111-1111-1111-111111111111"
TENANT_B = "22222222-2222-2222-2222-222222222222"
WORKSPACE_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
WORKSPACE_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
USER_A = "cccccccc-cccc-cccc-cccc-cccccccccccc"
FILE_A = "402e6ce3-8163-4cb3-8bd2-fc90fe8a5a66"
FOLDER_A = "c9feacf7-8e80-4638-8fcd-df2a9bce7c3f"


async def _seed_base(db):
    db.add(TenantRow(id=TENANT_A, name="A", slug="a", plan="pro"))
    db.add(TenantRow(id=TENANT_B, name="B", slug="b", plan="pro"))
    db.add(UserRow(
        id=USER_A, tenant_id=TENANT_A,
        email="u@a.test", username="u", password_hash="x", role="owner",
    ))
    db.add(WorkspaceRow(
        id=WORKSPACE_A, tenant_id=TENANT_A, name="ws-a", slug="ws-a",
        owner_id=USER_A, is_personal=True,
    ))
    db.add(WorkspaceRow(
        id=WORKSPACE_B, tenant_id=TENANT_A, name="ws-b", slug="ws-b",
        owner_id=USER_A, is_personal=False,
    ))
    await db.commit()


async def _seed_folder(db, *, folder_id=FOLDER_A,
                       tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
                       name="Project Triton Diligence Materials"):
    db.add(VaultFolderRow(
        id=folder_id,
        tenant_id=tenant_id, workspace_id=workspace_id,
        parent_id=None, name=name, path=f"/{name}", owner_id=USER_A,
    ))
    await db.commit()


async def _seed_file(db, *, file_id=FILE_A,
                     tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
                     filename="Q4_Diligence_Pack.pdf"):
    db.add(VaultFileRow(
        id=file_id,
        tenant_id=tenant_id, workspace_id=workspace_id,
        filename=filename, document_type="pdf",
        size_bytes=12345, storage_path=f"/{file_id}",
        owner_id=USER_A,  # NOT NULL on the model
    ))
    await db.commit()


# =============================================================================
# Folder resolution
# =============================================================================


class TestFolderResolution:
    @pytest.mark.asyncio
    async def test_folder_uuid_substituted(self, isolated_db):
        await _seed_base(isolated_db)
        await _seed_folder(isolated_db)
        base = f"Reading folder {FOLDER_A}"
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_folder",
            args={"folder_id": FOLDER_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert FOLDER_A not in out, f"UUID still in label: {out!r}"
        assert "Project Triton Diligence Materials" in out

    @pytest.mark.asyncio
    async def test_folder_uuid_substituted_in_analyze_folder(
        self, isolated_db,
    ):
        await _seed_base(isolated_db)
        await _seed_folder(isolated_db)
        base = f"Analysing folder {FOLDER_A} — extract terms"
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_analyze_folder",
            args={"folder_id": FOLDER_A, "instruction": "extract terms"},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert FOLDER_A not in out
        assert "Project Triton Diligence Materials" in out
        # The "extract terms" tail should survive the substitution.
        assert "extract terms" in out


# =============================================================================
# File resolution
# =============================================================================


class TestFileResolution:
    @pytest.mark.asyncio
    async def test_file_uuid_substituted_for_fetch_file(self, isolated_db):
        await _seed_base(isolated_db)
        await _seed_file(isolated_db)
        base = f"Reading file {FILE_A}"
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_file",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert FILE_A not in out
        assert "Q4_Diligence_Pack.pdf" in out

    @pytest.mark.asyncio
    async def test_file_uuid_substituted_for_fetch_chunks(self, isolated_db):
        """vault_fetch_chunks label embeds the file_id alongside the
        query topic; both must survive the substitution."""
        await _seed_base(isolated_db)
        await _seed_file(isolated_db)
        base = f"Reading {FILE_A} for “LTM EBITDA growth margin”"
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_chunks",
            args={"file_id": FILE_A, "query": "LTM EBITDA growth margin"},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert FILE_A not in out
        assert "Q4_Diligence_Pack.pdf" in out
        assert "LTM EBITDA growth margin" in out

    @pytest.mark.asyncio
    async def test_file_uuid_substituted_for_document_extract(
        self, isolated_db,
    ):
        await _seed_base(isolated_db)
        await _seed_file(isolated_db)
        base = f"Extracting content from {FILE_A}"
        out = await enrich_display_label(
            base_label=base,
            tool_name="document_extract",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert FILE_A not in out
        assert "Q4_Diligence_Pack.pdf" in out


# =============================================================================
# Tenant + workspace isolation
# =============================================================================


class TestTenantIsolation:
    @pytest.mark.asyncio
    async def test_cross_tenant_lookup_does_not_resolve(self, isolated_db):
        """A file in tenant_a must NOT resolve when the caller is in
        tenant_b — the chip falls back to the UUID."""
        await _seed_base(isolated_db)
        await _seed_file(isolated_db, tenant_id=TENANT_A)
        base = f"Reading file {FILE_A}"
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_file",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_B,   # WRONG tenant — must not resolve
            workspace_id=None,
            cache={},
        )
        assert out == base, "Cross-tenant lookup must NOT resolve"

    @pytest.mark.asyncio
    async def test_cross_workspace_lookup_does_not_resolve(self, isolated_db):
        """A file in workspace_a must NOT resolve when the caller's
        scope is workspace_b — even though both belong to the same
        tenant."""
        await _seed_base(isolated_db)
        await _seed_file(isolated_db, workspace_id=WORKSPACE_A)
        base = f"Reading file {FILE_A}"
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_file",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_A,
            workspace_id=WORKSPACE_B,   # WRONG workspace
            cache={},
        )
        assert out == base, "Cross-workspace lookup must NOT resolve"


# =============================================================================
# Fallback behaviour
# =============================================================================


class TestFallback:
    @pytest.mark.asyncio
    async def test_missing_file_falls_back_to_uuid(self, isolated_db):
        await _seed_base(isolated_db)
        # No file seeded.
        base = f"Reading file {FILE_A}"
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_file",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert out == base, (
            f"Missing file should fall through to UUID label; got {out!r}"
        )

    @pytest.mark.asyncio
    async def test_non_uuid_arg_passes_through(self, isolated_db):
        """If the agent passes a name instead of a UUID (legacy call
        path or a typo), the enricher should not invent a lookup."""
        await _seed_base(isolated_db)
        await _seed_file(isolated_db)
        base = 'Reading file "Q4_Diligence_Pack.pdf"'
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_file",
            args={"file_id": "not-a-uuid"},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert out == base

    @pytest.mark.asyncio
    async def test_non_vault_tool_passes_through(self, isolated_db):
        """Tools other than the vault set don't trigger enrichment."""
        await _seed_base(isolated_db)
        base = "Searching the web for “closing conditions”"
        out = await enrich_display_label(
            base_label=base,
            tool_name="web_search",
            args={"query": "closing conditions"},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert out == base


# =============================================================================
# Tail-append path — chip is always specific even when template lacks placeholder
# 2026-05-11 fix for the legal-trial-prep case (and 86 other agents
# whose vault_fetch_folder template is generic).
# =============================================================================


class TestTailAppendForGenericTemplates:
    @pytest.mark.asyncio
    async def test_folder_name_appended_when_template_is_generic(self, isolated_db):
        """Template like ``Inventorying case folder + cross-referencing
        materials…`` has no ``{folder}`` placeholder, so the UUID
        never made it into the label. The enrichment must append the
        resolved folder name as context so the chip is still specific.
        """
        await _seed_base(isolated_db)
        await _seed_folder(
            isolated_db, folder_id=FOLDER_A,
            name="Cabrera v. Polaris case files",
        )
        out = await enrich_display_label(
            base_label="Inventorying case folder + cross-referencing materials…",
            tool_name="vault_fetch_folder",
            args={"folder_id": FOLDER_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        # Folder name appears as a quoted tail before the ellipsis.
        assert "Cabrera v. Polaris case files" in out
        assert out.endswith("…")
        # Original template body preserved.
        assert "Inventorying case folder + cross-referencing materials" in out

    @pytest.mark.asyncio
    async def test_file_name_appended_when_template_is_generic(self, isolated_db):
        await _seed_base(isolated_db)
        await _seed_file(
            isolated_db, file_id=FILE_A,
            filename="Cabrera_Deposition_Transcript.pdf",
        )
        out = await enrich_display_label(
            base_label="Reading trial-relevant content from file…",
            tool_name="vault_fetch_file",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert "Cabrera_Deposition_Transcript.pdf" in out
        assert out.endswith("…")

    @pytest.mark.asyncio
    async def test_no_double_append_when_already_present(self, isolated_db):
        """Idempotent — running enrichment twice on the same label
        must not append the name twice."""
        await _seed_base(isolated_db)
        await _seed_folder(
            isolated_db, folder_id=FOLDER_A, name="Project Triton",
        )
        first = await enrich_display_label(
            base_label="Inventorying case folder + cross-referencing materials…",
            tool_name="vault_fetch_folder",
            args={"folder_id": FOLDER_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        second = await enrich_display_label(
            base_label=first,
            tool_name="vault_fetch_folder",
            args={"folder_id": FOLDER_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        assert first == second
        # Exactly one occurrence of the folder name.
        assert first.count("Project Triton") == 1

    @pytest.mark.asyncio
    async def test_in_place_replace_preferred_when_template_has_uuid(self, isolated_db):
        """When the template DID include the UUID (good template), the
        in-place replace path runs and no tail append happens."""
        await _seed_base(isolated_db)
        await _seed_folder(
            isolated_db, folder_id=FOLDER_A, name="Q4 Diligence Pack",
        )
        out = await enrich_display_label(
            base_label=f"Reading folder {FOLDER_A}…",
            tool_name="vault_fetch_folder",
            args={"folder_id": FOLDER_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache={},
        )
        # Name in place, no separator dash.
        assert "“Q4 Diligence Pack”" in out
        assert " — " not in out


# =============================================================================
# Cache behaviour
# =============================================================================


class TestCache:
    @pytest.mark.asyncio
    async def test_cache_hits_on_second_lookup(self, isolated_db):
        """Same file_id looked up twice in one round hits the cache,
        not the DB. Verified by populating the cache directly with a
        custom name and confirming that's what we get back."""
        await _seed_base(isolated_db)
        await _seed_file(isolated_db, filename="Real_Filename.pdf")
        # Pre-populate cache with a different value to prove the
        # cache takes precedence over the DB.
        cache = {f"file:{FILE_A}": "Cached_Name.pdf"}
        base = f"Reading file {FILE_A}"
        out = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_file",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache=cache,
        )
        assert "Cached_Name.pdf" in out
        assert "Real_Filename.pdf" not in out

    @pytest.mark.asyncio
    async def test_cache_remembers_misses(self, isolated_db):
        """A failed lookup also populates the cache (as None) so we
        don't re-query the DB on repeat misses in the same round."""
        await _seed_base(isolated_db)
        cache: dict[str, str | None] = {}
        base = f"Reading file {FILE_A}"
        # First call — DB miss, caches None.
        await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_file",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache=cache,
        )
        assert cache.get(f"file:{FILE_A}") is None
        # Second call — cache hit (None), label still falls back to UUID.
        out2 = await enrich_display_label(
            base_label=base,
            tool_name="vault_fetch_file",
            args={"file_id": FILE_A},
            db=isolated_db,
            tenant_id=TENANT_A, workspace_id=WORKSPACE_A,
            cache=cache,
        )
        assert out2 == base
