"""Finishing item 4 — per-tenant feature flags.

Tests the resolver (cyrenza.feature_flags.is_flag_enabled), the cache
invalidation path, and the admin endpoints (list / upsert / delete).
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
import pytest_asyncio

from cyrenza import models as _models  # noqa: F401


class TestResolver:
    @pytest.mark.asyncio
    async def test_no_row_falls_back_to_global_default(self, db_session):
        """With no TenantFeatureFlagRow, resolver returns the global setting."""
        from cyrenza.feature_flags import invalidate_flag_cache, is_flag_enabled
        invalidate_flag_cache()

        # Settings default for artifact_synthesis_enabled is True.
        result = await is_flag_enabled(
            "artifact_synthesis_enabled",
            tenant_id="tenant-x",
            db=db_session,
        )
        assert result is True

    @pytest.mark.asyncio
    async def test_no_row_returns_false_when_global_default_false(self, db_session):
        """Global deadline_extraction_enabled defaults False."""
        from cyrenza.feature_flags import invalidate_flag_cache, is_flag_enabled
        invalidate_flag_cache()

        result = await is_flag_enabled(
            "deadline_extraction_enabled",
            tenant_id="tenant-x",
            db=db_session,
        )
        assert result is False

    @pytest.mark.asyncio
    async def test_tenant_row_enabled_true_overrides_global_false(self, db_session):
        """Tenant opt-in flips a globally-off flag to on for that tenant."""
        from cyrenza.feature_flags import invalidate_flag_cache, is_flag_enabled
        from cyrenza.models import TenantFeatureFlagRow
        invalidate_flag_cache()

        db_session.add(TenantFeatureFlagRow(
            tenant_id="tenant-canary",
            flag_name="deadline_extraction_enabled",
            enabled=True,
            scoped_agent_ids=[],
        ))
        await db_session.commit()

        assert await is_flag_enabled(
            "deadline_extraction_enabled",
            tenant_id="tenant-canary",
            db=db_session,
        ) is True
        # Other tenants still see global default (False).
        invalidate_flag_cache()  # drop cached "tenant-canary" so "tenant-other" doesn't hit it
        assert await is_flag_enabled(
            "deadline_extraction_enabled",
            tenant_id="tenant-other",
            db=db_session,
        ) is False

    @pytest.mark.asyncio
    async def test_tenant_row_enabled_false_overrides_global_true(self, db_session):
        """Tenant opt-OUT of a globally-on flag — kill switch per tenant."""
        from cyrenza.feature_flags import invalidate_flag_cache, is_flag_enabled
        from cyrenza.models import TenantFeatureFlagRow
        invalidate_flag_cache()

        db_session.add(TenantFeatureFlagRow(
            tenant_id="tenant-optout",
            flag_name="artifact_synthesis_enabled",
            enabled=False,
            scoped_agent_ids=[],
        ))
        await db_session.commit()

        assert await is_flag_enabled(
            "artifact_synthesis_enabled",
            tenant_id="tenant-optout",
            db=db_session,
        ) is False

    @pytest.mark.asyncio
    async def test_scoped_agent_ids_gates_per_agent(self, db_session):
        """Scoped list: True only for listed agent_ids."""
        from cyrenza.feature_flags import invalidate_flag_cache, is_flag_enabled
        from cyrenza.models import TenantFeatureFlagRow
        invalidate_flag_cache()

        db_session.add(TenantFeatureFlagRow(
            tenant_id="tenant-scoped",
            flag_name="deadline_extraction_enabled",
            enabled=True,
            scoped_agent_ids=["finance-agent", "legal-agent"],
        ))
        await db_session.commit()

        for (agent, expected) in [
            ("finance-agent", True),
            ("legal-agent", True),
            ("insurance-agent", False),
            (None, False),
        ]:
            invalidate_flag_cache()
            result = await is_flag_enabled(
                "deadline_extraction_enabled",
                tenant_id="tenant-scoped",
                agent_id=agent,
                db=db_session,
            )
            assert result is expected, (
                f"agent={agent!r} expected={expected} got={result}"
            )


class TestCache:
    @pytest.mark.asyncio
    async def test_cache_invalidation_on_write(self, db_session):
        """After invalidate_flag_cache, the next call re-reads the DB."""
        from cyrenza.feature_flags import invalidate_flag_cache, is_flag_enabled
        from cyrenza.models import TenantFeatureFlagRow
        invalidate_flag_cache()

        # Start with no row — result is global default (False).
        assert await is_flag_enabled(
            "deadline_extraction_enabled",
            tenant_id="tenant-toggle",
            db=db_session,
        ) is False

        # Insert a tenant row.
        db_session.add(TenantFeatureFlagRow(
            tenant_id="tenant-toggle",
            flag_name="deadline_extraction_enabled",
            enabled=True,
        ))
        await db_session.commit()

        # Without invalidation the cache still reports False.
        cached = await is_flag_enabled(
            "deadline_extraction_enabled",
            tenant_id="tenant-toggle",
            db=db_session,
        )
        assert cached is False

        # After invalidation we re-read and see True.
        invalidate_flag_cache(tenant_id="tenant-toggle", flag_name="deadline_extraction_enabled")
        fresh = await is_flag_enabled(
            "deadline_extraction_enabled",
            tenant_id="tenant-toggle",
            db=db_session,
        )
        assert fresh is True


class TestAdminEndpoints:
    @pytest.mark.asyncio
    async def test_non_admin_forbidden(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import list_tenant_flags

        auth = AuthContext(user_id="u1", tenant_id="t1", role="member")
        with pytest.raises(HTTPException) as exc:
            await list_tenant_flags(auth=auth, session=db_session)
        assert exc.value.status_code == 403

    @pytest.mark.asyncio
    async def test_upsert_creates_new_row(self, db_session):
        from unittest.mock import AsyncMock, MagicMock

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import upsert_tenant_flag

        req = MagicMock()
        req.json = AsyncMock(return_value={
            "enabled": True,
            "scoped_agent_ids": ["finance-agent"],
        })
        auth = AuthContext(user_id="admin-1", tenant_id="tenant-canary", role="admin")
        result = await upsert_tenant_flag(
            flag_name="artifact_synthesis_enabled",
            request=req, auth=auth, session=db_session,
        )
        assert result["enabled"] is True
        assert result["scoped_agent_ids"] == ["finance-agent"]
        assert result["flag_name"] == "artifact_synthesis_enabled"

    @pytest.mark.asyncio
    async def test_upsert_updates_existing_row(self, db_session):
        from unittest.mock import AsyncMock, MagicMock

        from cyrenza.app_deps import AuthContext
        from cyrenza.models import TenantFeatureFlagRow
        from cyrenza.routers.admin import upsert_tenant_flag

        # Pre-seed a row.
        existing = TenantFeatureFlagRow(
            tenant_id="tenant-canary",
            flag_name="deadline_extraction_enabled",
            enabled=True,
            scoped_agent_ids=[],
        )
        db_session.add(existing)
        await db_session.commit()

        req = MagicMock()
        req.json = AsyncMock(return_value={
            "enabled": False,
            "scoped_agent_ids": [],
        })
        auth = AuthContext(user_id="admin-1", tenant_id="tenant-canary", role="admin")
        result = await upsert_tenant_flag(
            flag_name="deadline_extraction_enabled",
            request=req, auth=auth, session=db_session,
        )
        assert result["id"] == existing.id  # same row, not a new one
        assert result["enabled"] is False

    @pytest.mark.asyncio
    async def test_delete_removes_override(self, db_session):
        from sqlalchemy import select

        from cyrenza.app_deps import AuthContext
        from cyrenza.models import TenantFeatureFlagRow
        from cyrenza.routers.admin import delete_tenant_flag

        row = TenantFeatureFlagRow(
            tenant_id="tenant-clear",
            flag_name="artifact_synthesis_enabled",
            enabled=True,
            scoped_agent_ids=[],
        )
        db_session.add(row)
        await db_session.commit()

        auth = AuthContext(user_id="admin-1", tenant_id="tenant-clear", role="admin")
        await delete_tenant_flag(
            flag_name="artifact_synthesis_enabled",
            auth=auth, session=db_session,
        )

        # Row is gone.
        stmt = select(TenantFeatureFlagRow).where(
            TenantFeatureFlagRow.tenant_id == "tenant-clear",
            TenantFeatureFlagRow.flag_name == "artifact_synthesis_enabled",
        )
        remaining = (await db_session.execute(stmt)).scalar_one_or_none()
        assert remaining is None

    @pytest.mark.asyncio
    async def test_delete_404_when_missing(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import delete_tenant_flag

        auth = AuthContext(user_id="admin-1", tenant_id="tenant-empty", role="admin")
        with pytest.raises(HTTPException) as exc:
            await delete_tenant_flag(
                flag_name="some_flag",
                auth=auth, session=db_session,
            )
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_list_returns_tenant_scoped_rows(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.models import TenantFeatureFlagRow
        from cyrenza.routers.admin import list_tenant_flags

        db_session.add_all([
            TenantFeatureFlagRow(
                tenant_id="tenant-A", flag_name="flag1", enabled=True,
            ),
            TenantFeatureFlagRow(
                tenant_id="tenant-A", flag_name="flag2", enabled=False,
            ),
            TenantFeatureFlagRow(
                tenant_id="tenant-B", flag_name="flag1", enabled=True,
            ),
        ])
        await db_session.commit()

        auth = AuthContext(user_id="admin-1", tenant_id="tenant-A", role="admin")
        payload = await list_tenant_flags(auth=auth, session=db_session)
        assert payload["count"] == 2
        names = {f["flag_name"] for f in payload["flags"]}
        assert names == {"flag1", "flag2"}


class TestCallSiteWiring:
    def test_create_artifact_uses_feature_flag_helper(self):
        from pathlib import Path
        src = Path("cyrenza/tools/create_artifact.py").read_text()
        assert "from cyrenza.feature_flags import is_flag_enabled" in src
        assert "synthesis_flag_on" in src

