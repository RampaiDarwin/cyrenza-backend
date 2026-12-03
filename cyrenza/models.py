"""
Request/response Pydantic models for the API.
Database ORM models for Postgres.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from cyrenza.db import Base

# Use JSON (works on both Postgres and SQLite) instead of postgresql.JSONB
JSONB = JSON

# =============================================================================
# Enums
# =============================================================================


class UserStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DEACTIVATED = "deactivated"


class UserRole(StrEnum):
    USER = "user"
    ADMIN = "admin"
    OWNER = "owner"
    SUPER_ADMIN = "super_admin"


class WorkspaceRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class ConversationStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ArtifactFormat(StrEnum):
    DOCX = "docx"
    PDF = "pdf"
    XLSX = "xlsx"
    PPTX = "pptx"
    CSV = "csv"
    JSON = "json"
    MARKDOWN = "markdown"
    HTML = "html"
    TXT = "txt"


class DocumentType(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    XLSX = "xlsx"
    CSV = "csv"
    TXT = "txt"
    MARKDOWN = "markdown"
    HTML = "html"
    JSON = "json"
    IMAGE = "image"


# =============================================================================
# ORM Models — Postgres tables
# =============================================================================


class TenantRow(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    plan: Mapped[str] = mapped_column(String(50), default="starter")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    auth0_org_id: Mapped[str | None] = mapped_column(
        String(255),
        unique=True,
        nullable=True,
    )
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str] = mapped_column(String(100), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    identity_provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=UserStatus.ACTIVE.value)
    role: Mapped[str] = mapped_column(String(20), default=UserRole.USER.value)
    profile: Mapped[dict] = mapped_column(JSONB, default=dict)
    preferences: Mapped[dict] = mapped_column(JSONB, default=dict)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("ix_users_email", func.lower(email), unique=True),
        Index(
            "ix_users_identity_provider_external_id",
            "identity_provider",
            "external_id",
            unique=True,
        ),
    )


class WorkspaceRow(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    is_personal: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("ix_workspaces_tenant_slug", "tenant_id", "slug", unique=True),
        Index(
            "ix_workspaces_personal_owner",
            "tenant_id",
            "owner_id",
            unique=True,
            postgresql_where=text("is_personal"),
            sqlite_where=text("is_personal = 1"),
        ),
    )


class WorkspaceMemberRow(Base):
    __tablename__ = "workspace_members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), default=WorkspaceRole.VIEWER.value)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index(
            "ix_wm_tenant_workspace_user",
            "tenant_id",
            "workspace_id",
            "user_id",
            unique=True,
        ),
    )


class PropertyRow(Base):
    """A CRE asset that may participate in multiple deals over time."""

    __tablename__ = "properties"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    property_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="active",
        server_default="active",
    )
    address_line_1: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line_2: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    gross_leasable_area: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 4),
        nullable=True,
    )
    area_unit: Mapped[str | None] = mapped_column(String(8), nullable=True)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="XXX",
        server_default="XXX",
    )
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "workspace_id",
            "property_code",
            name="uq_property_workspace_code",
        ),
        Index("ix_properties_workspace_status", "workspace_id", "status"),
        Index("ix_properties_tenant_asset_class", "tenant_id", "asset_class"),
    )


class LeaseRow(Base):
    """A workspace-owned lease identity that survives any one transaction.

    Deal-specific ``LeaseRecordRow`` rows remain extraction projections. This
    row is the durable subject used when Professional Work concerns a lease
    directly rather than a fabricated Deal.
    """

    __tablename__ = "leases"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    property_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=True,
    )
    lease_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    tenant_name: Mapped[str] = mapped_column(String(255), nullable=False)
    premises: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="active",
        server_default="active",
    )
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "lease_code",
            name="uq_lease_workspace_code",
        ),
        Index("ix_leases_workspace_status", "workspace_id", "status"),
        Index("ix_leases_property_tenant", "property_id", "tenant_name"),
    )


def _next_deal_revision(current: datetime | None) -> datetime:
    """The existing timestamp doubles as an optimistic write revision."""
    now = datetime.now(UTC)
    if current is None:
        return now
    previous = current.replace(tzinfo=UTC) if current.tzinfo is None else current.astimezone(UTC)
    return max(now, previous + timedelta(microseconds=1))


class DealRow(Base):
    """A CRE transaction or financing record anchored to a workspace."""

    __tablename__ = "deals"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    property_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=True,
    )
    deal_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    deal_type: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stage: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="intake",
        server_default="intake",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="active",
        server_default="active",
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="XXX",
        server_default="XXX",
    )
    headline_amount_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    headline_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6),
        nullable=True,
    )
    target_price: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6),
        nullable=True,
    )
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    target_close_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    assigned_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "workspace_id",
            "deal_code",
            name="uq_deal_workspace_code",
        ),
        Index("ix_deals_workspace_stage", "workspace_id", "stage"),
        Index("ix_deals_property_status", "property_id", "status"),
        Index("ix_deals_tenant_updated", "tenant_id", "updated_at"),
    )
    __mapper_args__ = {
        "version_id_col": updated_at,
        "version_id_generator": _next_deal_revision,
    }


class DealOriginRow(Base):
    """The commercial origination context for one Deal."""

    __tablename__ = "deal_origins"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(64), nullable=False)
    relationship: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("deal_id", name="uq_deal_origin_deal"),
        Index("ix_deal_origins_workspace_channel", "workspace_id", "channel"),
    )


class DealShareRow(Base):
    """Explicit read access to one matter and selected exact evidence versions."""

    __tablename__ = "deal_shares"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    deal_id: Mapped[str] = mapped_column(String(36), ForeignKey("deals.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    granted_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    evidence: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("tenant_id", "deal_id", "user_id", name="uq_deal_share_recipient"),)


class DealParticipantRow(Base):
    """A commercial party participating in a Deal, not a workspace permission."""

    __tablename__ = "deal_participants"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_deal_participants_deal_position", "deal_id", "position"),
        Index("ix_deal_participants_workspace_role", "workspace_id", "role"),
        Index("ix_deal_participants_name", "tenant_id", "name"),
    )


class DealCriticalDateRow(Base):
    """A typed commercial deadline or milestone belonging to one Deal."""

    __tablename__ = "deal_critical_dates"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    date_type: Mapped[str] = mapped_column(String(64), nullable=False)
    date_value: Mapped[date] = mapped_column("date", Date, nullable=False)
    label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_deal_critical_dates_deal_date", "deal_id", "date"),
        Index(
            "ix_deal_critical_dates_workspace_type_date",
            "workspace_id",
            "date_type",
            "date",
        ),
    )


class DealPropertyLinkRow(Base):
    """A Property participating in a Deal without inventing a Portfolio object."""

    __tablename__ = "deal_property_links"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    property_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="included_asset",
        server_default="included_asset",
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("deal_id", "property_id", name="uq_deal_property_link"),
        CheckConstraint(
            "(is_primary AND role = 'primary') OR (NOT is_primary AND role <> 'primary')",
            name="ck_deal_property_link_primary_role",
        ),
        Index(
            "uq_deal_property_links_primary",
            "deal_id",
            unique=True,
            postgresql_where=text("is_primary"),
            sqlite_where=text("is_primary = 1"),
        ),
        Index("ix_deal_property_links_deal_position", "deal_id", "position"),
        Index("ix_deal_property_links_property", "property_id", "deal_id"),
    )


class ProfessionalWorkRow(Base):
    """Workspace-owned authority for one bounded CRE assignment.

    ``deal_context_id`` is an optional compatibility/composition link. It is
    deliberately not the owner of this row; the typed subject links below are
    the things the instruction concerns.
    """

    __tablename__ = "professional_work"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_context_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    assignment_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="scoped",
        server_default="scoped",
    )
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    exclusions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    expected_outputs: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    responsibility_manifest: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    source_cutoff_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    owner_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewer_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    attention_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    legal_hold: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    retention_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("id", "tenant_id", "workspace_id", name="uq_work_owner_scope"),
        Index("ix_work_workspace_status", "workspace_id", "status", "updated_at"),
        Index("ix_work_workspace_assignment", "workspace_id", "assignment_type"),
        Index("ix_work_deal_context", "deal_context_id", "updated_at"),
        Index("ix_work_owner_due", "owner_user_id", "due_at"),
        Index("ix_work_reviewer_status", "reviewer_user_id", "status"),
    )


class ProfessionalWorkRevisionRow(Base):
    """Immutable scope and production contract at one Work version."""

    __tablename__ = "professional_work_revisions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    change_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="revision",
        server_default="revision",
    )
    change_summary: Mapped[str] = mapped_column(Text, nullable=False)
    supersedes_accepted_version: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    changed_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "professional_work_id",
            "version",
            name="uq_work_revision_version",
        ),
        Index("ix_work_revisions_work", "professional_work_id", "version"),
    )


class ProfessionalWorkSubjectRow(Base):
    """One typed CRE subject of independent Professional Work."""

    __tablename__ = "professional_work_subjects"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    subject_type: Mapped[str] = mapped_column(String(24), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="RESTRICT"),
        nullable=True,
    )
    property_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=True,
    )
    lease_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("leases.id", ondelete="RESTRICT"),
        nullable=True,
    )
    vault_file_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # A governed logical subject when the instruction concerns a working set
    # rather than one pre-existing Deal, Property, lease or Vault file. The
    # exact evidence remains represented by ProfessionalWorkEvidenceRow.
    subject_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="primary",
        server_default="primary",
    )
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN deal_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN property_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN lease_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN vault_file_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN subject_key IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_work_subject_one_target",
        ),
        UniqueConstraint(
            "professional_work_id",
            "subject_type",
            "deal_id",
            "property_id",
            "lease_id",
            "vault_file_id",
            "subject_key",
            name="uq_work_subject_target",
        ),
        Index("ix_work_subjects_work", "professional_work_id", "position"),
        Index("ix_work_subjects_deal", "deal_id", "professional_work_id"),
        Index("ix_work_subjects_property", "property_id", "professional_work_id"),
        Index("ix_work_subjects_lease", "lease_id", "professional_work_id"),
        Index("ix_work_subjects_file", "vault_file_id", "professional_work_id"),
    )


class ProfessionalWorkEvidenceRow(Base):
    """Exact Vault file version admitted to one body of Work."""

    __tablename__ = "professional_work_evidence"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    vault_file_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="RESTRICT"),
        nullable=False,
    )
    vault_file_version: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    role: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="supporting",
        server_default="supporting",
    )
    declared_document_kind: Mapped[str | None] = mapped_column(
        String(48),
        nullable=True,
    )
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    admitted_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    admitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "professional_work_id",
            "vault_file_id",
            "vault_file_version",
            name="uq_work_evidence_version",
        ),
        Index("ix_work_evidence_work", "professional_work_id", "admitted_at"),
        Index("ix_work_evidence_file", "vault_file_id", "professional_work_id"),
    )


class ProfessionalWorkDocumentInterpretationRunRow(Base):
    """Durable interpretation attempt for exact Work evidence."""

    __tablename__ = "professional_work_document_interpretation_runs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    work_evidence_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    structure_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("vault_document_structures.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="queued",
        server_default="queued",
    )
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        server_default="3",
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    outcome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    declared_document_kind: Mapped[str] = mapped_column(String(48), nullable=False)
    predicted_document_kind: Mapped[str | None] = mapped_column(String(48), nullable=True)
    classification_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification_candidates: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    classification_requires_confirmation: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    evidence_contract_kind: Mapped[str | None] = mapped_column(String(48), nullable=True)
    evidence_contract_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_work_interpretation_evidence",
            "work_evidence_id",
            "created_at",
        ),
        Index(
            "ix_work_interpretation_retry",
            "status",
            "next_retry_at",
            "started_at",
        ),
        Index(
            "ix_work_interpretation_outcome",
            "workspace_id",
            "outcome",
            "created_at",
        ),
    )


class ProfessionalWorkCandidateFactRow(Base):
    """A typed candidate separated from admitted Professional Work facts."""

    __tablename__ = "professional_work_candidate_facts"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    work_evidence_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    interpretation_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_document_interpretation_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_key: Mapped[str] = mapped_column(String(160), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    display_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[str] = mapped_column(String(24), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(24), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    period: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(40), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    alternatives: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    validation_findings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    admission_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="candidate",
        server_default="candidate",
    )
    admitted_fact_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("professional_work_facts.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_work_candidate_facts_run", "interpretation_run_id", "validation_status"),
        Index(
            "ix_work_candidate_facts_key",
            "professional_work_id",
            "canonical_key",
            "admission_status",
        ),
    )


class ProfessionalWorkCandidateFactSourceRow(Base):
    """Exact canonical-node source for a Work candidate fact."""

    __tablename__ = "professional_work_candidate_fact_sources"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_fact_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_candidate_facts.id", ondelete="CASCADE"),
        nullable=False,
    )
    work_evidence_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_node_id: Mapped[str] = mapped_column(String(120), nullable=False)
    source_locator: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    quoted_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_work_candidate_sources_fact", "candidate_fact_id"),
        Index("ix_work_candidate_sources_evidence", "work_evidence_id"),
    )


class ProfessionalWorkFactRow(Base):
    """A source-connected fact admitted to one bounded body of Work."""

    __tablename__ = "professional_work_facts"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_key: Mapped[str] = mapped_column(String(160), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    display_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[str] = mapped_column(String(24), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(24), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(40), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    supersedes_fact_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("professional_work_facts.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_work_facts_current",
            "professional_work_id",
            "canonical_key",
            "scope_type",
            "scope_id",
            "is_current",
        ),
    )


class ProfessionalWorkFactSourceRow(Base):
    """Exact source location retained by an admitted Work fact."""

    __tablename__ = "professional_work_fact_sources"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_fact_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_facts.id", ondelete="CASCADE"),
        nullable=False,
    )
    work_evidence_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_evidence.id", ondelete="RESTRICT"),
        nullable=False,
    )
    vault_file_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="RESTRICT"),
        nullable=False,
    )
    vault_file_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source_locator: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    quoted_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "professional_work_fact_id",
            "work_evidence_id",
            "source_hash",
            name="uq_work_fact_source",
        ),
        Index("ix_work_fact_sources_fact", "professional_work_fact_id"),
        Index("ix_work_fact_sources_file", "vault_file_id", "vault_file_version"),
    )


class ProfessionalWorkDocumentRelationshipRow(Base):
    """Authority relationship between exact documents admitted to Work."""

    __tablename__ = "professional_work_document_relationships"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_work_evidence_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    to_work_evidence_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="proposed",
        server_default="proposed",
    )
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    confirmed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "from_work_evidence_id",
            "to_work_evidence_id",
            "relationship_type",
            name="uq_work_document_relationship",
        ),
        Index(
            "ix_work_document_relationships_work",
            "professional_work_id",
            "status",
            "relationship_type",
        ),
    )


class ProfessionalWorkAcceptanceRow(Base):
    """Append-only client review decision over one immutable Work revision."""

    __tablename__ = "professional_work_acceptances"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    work_revision_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_revisions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    work_version: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    unresolved_material_matters: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    responsibility_manifest: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    reviewed_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewer_role: Mapped[str] = mapped_column(String(80), nullable=False)
    authority_source: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "professional_work_id",
            "work_version",
            "decision",
            name="uq_work_acceptance_version_decision",
        ),
        Index("ix_work_acceptances_work", "professional_work_id", "decided_at"),
        Index("ix_work_acceptances_revision", "work_revision_id"),
    )


class ProfessionalWorkEconomicsEventRow(Base):
    """Append-only assignment cost, capacity and commercial outcome event."""

    __tablename__ = "professional_work_economics_events"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    recorded_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "(amount IS NULL AND currency IS NULL) OR (amount IS NOT NULL AND currency IS NOT NULL)",
            name="ck_work_economics_amount_currency",
        ),
        Index(
            "ix_work_economics_work",
            "professional_work_id",
            "occurred_at",
        ),
        Index("ix_work_economics_type", "workspace_id", "event_type", "occurred_at"),
    )


class ProfessionalWorkExceptionRow(Base):
    """One durable Work exception with a constitutional responsibility owner."""

    __tablename__ = "professional_work_exceptions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_exception_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_production_exceptions.id", ondelete="SET NULL"),
        nullable=True,
    )
    exception_key: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    responsibility: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    blocking: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="open",
        server_default="open",
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    assigned_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "responsibility IN ('system_production', 'client_evidence', 'professional_judgment', 'authority')",
            name="ck_work_exception_responsibility",
        ),
        CheckConstraint(
            "status IN ('open', 'resolved', 'accepted')",
            name="ck_work_exception_status",
        ),
        UniqueConstraint(
            "professional_work_id",
            "exception_key",
            name="uq_work_exception_key",
        ),
        Index(
            "ix_work_exceptions_work",
            "professional_work_id",
            "status",
            "blocking",
        ),
        Index(
            "ix_work_exceptions_responsibility",
            "workspace_id",
            "responsibility",
            "status",
        ),
        Index("ix_work_exceptions_source", "source_exception_id"),
    )


class ProfessionalWorkOutputRow(Base):
    """One immutable produced artifact version belonging to Professional Work."""

    __tablename__ = "professional_work_outputs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    artifact_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    artifact_version: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    format: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    source_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    production_metadata: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    produced_by: Mapped[str] = mapped_column(String(32), nullable=False)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'in_review', 'accepted', 'returned')",
            name="ck_work_output_status",
        ),
        UniqueConstraint(
            "professional_work_id",
            "artifact_id",
            "artifact_version",
            name="uq_work_output_artifact_version",
        ),
        Index("ix_work_outputs_work", "professional_work_id", "created_at"),
        Index("ix_work_outputs_artifact", "artifact_id", "artifact_version"),
    )


class ProfessionalWorkOutputAcceptanceRow(Base):
    """Append-only client decision over one exact Professional Work output."""

    __tablename__ = "professional_work_output_acceptances"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_output_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work_outputs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewer_role: Mapped[str] = mapped_column(String(80), nullable=False)
    authority_source: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "professional_work_output_id",
            name="uq_work_output_acceptance",
        ),
        Index(
            "ix_work_output_acceptances_output",
            "professional_work_output_id",
        ),
    )


class ProfessionalWorkExternalReferenceRow(Base):
    """Stable typed link to a customer system without importing its ontology."""

    __tablename__ = "professional_work_external_references"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_system: Mapped[str] = mapped_column(String(64), nullable=False)
    object_type: Mapped[str] = mapped_column(String(64), nullable=False)
    external_id: Mapped[str] = mapped_column(String(512), nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "professional_work_id",
            "source_system",
            "object_type",
            "external_id",
            name="uq_work_external_reference",
        ),
        Index("ix_work_external_references_work", "professional_work_id"),
    )


class ProfessionalWorkComponentRow(Base):
    """Canonical Work ownership link for one native production component."""

    __tablename__ = "professional_work_components"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="CASCADE"),
        nullable=False,
    )
    component_type: Mapped[str] = mapped_column(String(40), nullable=False)
    work_document_interpretation_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "professional_work_document_interpretation_runs.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    document_interpretation_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_document_interpretation_runs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    tabular_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("tabular_tables.id", ondelete="RESTRICT"),
        nullable=True,
    )
    analysis_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_underwriting_runs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    valuation_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_valuation_runs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    diligence_issue_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_diligence_issues.id", ondelete="RESTRICT"),
        nullable=True,
    )
    deliverable_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_production_deliverables.id", ondelete="RESTRICT"),
        nullable=True,
    )
    work_output_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("professional_work_outputs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    role: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="primary",
        server_default="primary",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN work_document_interpretation_run_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN document_interpretation_run_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN tabular_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN analysis_run_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN valuation_run_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN diligence_issue_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN deliverable_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN work_output_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_work_component_one_target",
        ),
        Index("ix_work_components_work", "professional_work_id", "component_type"),
        Index(
            "ix_work_components_work_interpretation",
            "work_document_interpretation_run_id",
        ),
        Index("ix_work_components_interpretation", "document_interpretation_run_id"),
        Index("ix_work_components_tabular", "tabular_id"),
        Index("ix_work_components_analysis", "analysis_run_id"),
        Index("ix_work_components_valuation", "valuation_run_id"),
        Index("ix_work_components_issue", "diligence_issue_id"),
        Index("ix_work_components_deliverable", "deliverable_id"),
        Index("ix_work_components_output", "work_output_id"),
    )


class DealIntakeRow(Base):
    """Durable pre-Deal workspace for a package awaiting confirmation."""

    __tablename__ = "deal_intakes"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    evidence_mode: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="none",
        server_default="none",
    )
    proposal: Mapped[dict] = mapped_column(JSONB, default=dict)
    proposal_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    document_summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    attention_items: Mapped[list] = mapped_column(JSONB, default=list)
    processing_errors: Mapped[list] = mapped_column(JSONB, default=list)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    confirmed_deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "workspace_id",
            "created_by_user_id",
            "idempotency_key",
            name="uq_deal_intake_idempotency",
        ),
        Index("ix_deal_intakes_workspace_status", "workspace_id", "status"),
    )


class DealIntakeFileRow(Base):
    """One canonical Vault file selected into a pre-Deal intake."""

    __tablename__ = "deal_intake_files"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    intake_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_intakes.id", ondelete="CASCADE"),
        nullable=False,
    )
    vault_file_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_provider: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="local",
        server_default="local",
    )
    source_reference: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_path: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    document_kind: Mapped[str | None] = mapped_column(String(48), nullable=True)
    classification_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
    )
    is_duplicate: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    requires_confirmation: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    attention_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("intake_id", "vault_file_id", name="uq_deal_intake_file"),
        Index("ix_deal_intake_files_intake_kind", "intake_id", "document_kind"),
    )


class DealIntakeEventRow(Base):
    """Replayable event stream for a Deal intake."""

    __tablename__ = "deal_intake_events"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    intake_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_intakes.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("intake_id", "sequence", name="uq_deal_intake_event_sequence"),
        Index("ix_deal_intake_events_intake_sequence", "intake_id", "sequence"),
    )


class DealDocumentRow(Base):
    """CRE classification and review state for an exact Vault file version."""

    __tablename__ = "deal_documents"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    vault_file_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="CASCADE"),
        nullable=False,
    )
    document_kind: Mapped[str] = mapped_column(String(48), nullable=False)
    source_party: Mapped[str | None] = mapped_column(String(160), nullable=True)
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    extraction_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    relevance_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    relevance_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    relevance_reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    relevance_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    linked_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("deal_id", "vault_file_id", name="uq_deal_document_file"),
        Index("ix_deal_documents_deal_kind", "deal_id", "document_kind"),
        Index(
            "ix_deal_documents_review",
            "tenant_id",
            "extraction_status",
            "review_status",
        ),
    )


class FirmDocumentMappingRow(Base):
    """An explicitly activated Firm mapping from source headers to CRE fields."""

    __tablename__ = "firm_document_mappings"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    document_kind: Mapped[str] = mapped_column(String(48), nullable=False)
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    deal_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    asset_class: Mapped[str | None] = mapped_column(String(48), nullable=True)
    match_headers: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    field_mapping: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    activated_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    retired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "name",
            "version",
            name="uq_firm_document_mapping_version",
        ),
        Index(
            "ix_firm_document_mappings_lookup",
            "workspace_id",
            "document_kind",
            "table_name",
            "status",
        ),
    )


class DealDocumentExtractionRunRow(Base):
    """One durable measurement of a Deal-document extraction attempt."""

    __tablename__ = "deal_document_extraction_runs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    extractor: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    mapping_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    coverage: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    row_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    exception_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_document_extraction_runs_document",
            "deal_document_id",
            "created_at",
        ),
        Index(
            "ix_document_extraction_runs_deal_status",
            "deal_id",
            "status",
        ),
    )


class DealProductionExceptionRow(Base):
    """A durable exception with one constitutional responsibility owner."""

    __tablename__ = "deal_production_exceptions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    extraction_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_document_extraction_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    exception_key: Mapped[str] = mapped_column(String(200), nullable=False)
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    route: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="open",
        server_default="open",
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    assigned_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "route IN ('system_production', 'client_evidence', 'professional_judgment')",
            name="ck_deal_production_exception_route",
        ),
        UniqueConstraint(
            "deal_document_id",
            "exception_key",
            name="uq_deal_production_exception_key",
        ),
        Index(
            "ix_deal_production_exceptions_deal",
            "deal_id",
            "status",
            "route",
        ),
        Index(
            "ix_deal_production_exceptions_document",
            "deal_document_id",
            "status",
        ),
    )


class VaultDocumentStructureRow(Base):
    """Canonical, parser-independent structure for one exact Vault file version."""

    __tablename__ = "vault_document_structures"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    vault_file_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="CASCADE"),
        nullable=False,
    )
    representation_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    document_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    nodes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "vault_file_id",
            "representation_version",
            "source_hash",
            name="uq_vault_document_structure_version",
        ),
        Index(
            "ix_vault_document_structures_file",
            "vault_file_id",
            "updated_at",
        ),
    )


class DealDocumentInterpretationRunRow(Base):
    """Durable end-to-end processing attempt for one Deal document.

    The row is both the user-visible interpretation receipt and the durable
    queue boundary.  ``queued``/``retrying`` rows survive a process exit and
    are reclaimed by the scheduler; a worker owns the row only while it is in
    ``processing``.  The completed record therefore describes the exact
    specialist-table and general interpretation attempt that produced the
    current Deal evidence.
    """

    __tablename__ = "deal_document_interpretation_runs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    structure_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("vault_document_structures.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="queued",
        server_default="queued",
    )
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        server_default="3",
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    outcome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    declared_document_kind: Mapped[str] = mapped_column(String(48), nullable=False)
    predicted_document_kind: Mapped[str | None] = mapped_column(
        String(48),
        nullable=True,
    )
    classification_confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    classification_candidates: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    classification_requires_confirmation: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    evidence_contract_kind: Mapped[str | None] = mapped_column(
        String(48),
        nullable=True,
    )
    evidence_contract_version: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_document_interpretation_runs_document",
            "deal_document_id",
            "created_at",
        ),
        Index(
            "ix_document_interpretation_runs_outcome",
            "tenant_id",
            "outcome",
            "created_at",
        ),
        Index(
            "ix_document_interpretation_runs_retry",
            "status",
            "next_retry_at",
            "started_at",
        ),
    )


class DocumentCandidateFactRow(Base):
    """Typed evidence candidate kept separate from authoritative Deal facts."""

    __tablename__ = "document_candidate_facts"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    interpretation_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_document_interpretation_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_key: Mapped[str] = mapped_column(String(160), nullable=False)
    scope_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="deal",
        server_default="deal",
    )
    scope_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    display_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[str] = mapped_column(String(24), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(24), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    period: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(40), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    alternatives: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    validation_findings: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    admission_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="candidate",
        server_default="candidate",
    )
    admitted_field_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("extracted_fields.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_document_candidate_facts_run",
            "interpretation_run_id",
            "validation_status",
        ),
        Index(
            "ix_document_candidate_facts_deal_key",
            "deal_id",
            "canonical_key",
            "admission_status",
        ),
    )


class DocumentCandidateFactSourceRow(Base):
    """Verified canonical-node location supporting a candidate fact."""

    __tablename__ = "document_candidate_fact_sources"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_fact_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("document_candidate_facts.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_node_id: Mapped[str] = mapped_column(String(120), nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    table_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    row_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    column_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    cell_range: Mapped[str | None] = mapped_column(String(48), nullable=True)
    bounding_box: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    source_locator: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    quoted_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_candidate_fact_sources_fact", "candidate_fact_id"),
        Index("ix_candidate_fact_sources_document", "deal_document_id"),
    )


class DealDocumentRelationshipRow(Base):
    """Proposed or confirmed authority relationship between Deal documents."""

    __tablename__ = "deal_document_relationships"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    to_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="proposed",
        server_default="proposed",
    )
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    confirmed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "from_document_id",
            "to_document_id",
            "relationship_type",
            name="uq_deal_document_relationship",
        ),
        Index(
            "ix_deal_document_relationships_deal",
            "deal_id",
            "status",
            "relationship_type",
        ),
    )


class ExtractedFieldRow(Base):
    """A versioned structured CRE value produced from one or more sources."""

    __tablename__ = "extracted_fields"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_key: Mapped[str] = mapped_column(String(160), nullable=False)
    scope_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="deal",
        server_default="deal",
    )
    scope_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    display_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[str] = mapped_column(String(24), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(24), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    extraction_method: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="model",
        server_default="model",
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    supersedes_field_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("extracted_fields.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_extracted_fields_deal_key_current",
            "deal_id",
            "canonical_key",
            "is_current",
        ),
        Index(
            "ix_extracted_fields_review",
            "tenant_id",
            "review_status",
            "created_at",
        ),
    )


class ExtractedFieldSourceRow(Base):
    """Precise evidence location supporting an extracted field value."""

    __tablename__ = "extracted_field_sources"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    extracted_field_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("extracted_fields.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    table_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    row_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    column_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    cell_range: Mapped[str | None] = mapped_column(String(48), nullable=True)
    bounding_box: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    source_locator: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    quoted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_field_sources_field", "extracted_field_id"),
        Index("ix_field_sources_document", "deal_document_id"),
    )


class DealVarianceRow(Base):
    """A source conflict or exception that must be resolved for a deal."""

    __tablename__ = "deal_variances"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_document_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=True,
    )
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    canonical_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    left_field_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("extracted_fields.id", ondelete="SET NULL"),
        nullable=True,
    )
    right_field_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("extracted_fields.id", ondelete="SET NULL"),
        nullable=True,
    )
    left_label: Mapped[str] = mapped_column(String(160), nullable=False)
    right_label: Mapped[str] = mapped_column(String(160), nullable=False)
    left_value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    right_value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    difference_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6),
        nullable=True,
    )
    difference_percent: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 6),
        nullable=True,
    )
    financial_impact: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6),
        nullable=True,
    )
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    materiality: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unassessed",
        server_default="unassessed",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="open",
        server_default="open",
    )
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_deal_variances_deal_status", "deal_id", "status"),
        Index("ix_deal_variances_source", "source_document_id"),
        Index(
            "ix_deal_variances_materiality",
            "tenant_id",
            "materiality",
            "status",
        ),
    )


class DealDiligenceIssueRow(Base):
    """A decision-relevant CRE diligence issue, not merely a data mismatch."""

    __tablename__ = "deal_diligence_issues"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_variance_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_variances.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="open",
        server_default="open",
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    impact: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    owner_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["professional_work_id", "tenant_id", "workspace_id"],
            ["professional_work.id", "professional_work.tenant_id", "professional_work.workspace_id"],
            name="fk_deal_diligence_issues_work_scope",
            ondelete="RESTRICT",
        ),
        Index("ix_deal_diligence_issues_work_owner", "professional_work_id"),
        UniqueConstraint(
            "deal_id",
            "source_variance_id",
            name="uq_deal_issue_source_variance",
        ),
        Index("ix_deal_issues_deal_status", "deal_id", "status"),
        Index(
            "ix_deal_issues_tenant_severity",
            "tenant_id",
            "severity",
            "status",
        ),
        Index("ix_deal_issues_owner_status", "owner_user_id", "status"),
    )


class RentRollEntryRow(Base):
    """One normalized occupied, vacant, future or holdover rent-roll record."""

    __tablename__ = "rent_roll_entries"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    record_key: Mapped[str] = mapped_column(String(160), nullable=False)
    suite: Mapped[str | None] = mapped_column(String(80), nullable=True)
    tenant_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    guarantor_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    occupancy_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="occupied",
        server_default="occupied",
    )
    rentable_area: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    area_unit: Mapped[str | None] = mapped_column(String(8), nullable=True)
    lease_commencement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    rent_commencement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    lease_expiration_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    base_rent_monthly: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    base_rent_annual: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    market_rent_monthly: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    recovery_structure: Mapped[str | None] = mapped_column(String(32), nullable=True)
    escalation_terms: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    security_deposit: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    concessions: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    arrears: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    additional_income: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    option_summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_locator: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    raw_values: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    validation_findings: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "deal_document_id",
            "record_key",
            name="uq_rent_roll_document_record",
        ),
        Index("ix_rent_roll_deal_status", "deal_id", "occupancy_status"),
        Index("ix_rent_roll_deal_validation", "deal_id", "validation_status"),
        Index("ix_rent_roll_deal_review", "deal_id", "review_status"),
    )


class OperatingStatementLineRow(Base):
    """A normalized T-12, historical, budget or pro-forma statement line."""

    __tablename__ = "operating_statement_lines"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    record_key: Mapped[str] = mapped_column(String(160), nullable=False)
    statement_basis: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="actual",
        server_default="actual",
    )
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    line_item: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_category: Mapped[str] = mapped_column(String(80), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(24, 6), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    is_recurring: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    normalization_adjustment: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6),
        nullable=True,
    )
    normalized_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6),
        nullable=True,
    )
    normalization_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_locator: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    raw_values: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    validation_findings: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "deal_document_id",
            "record_key",
            name="uq_operating_statement_document_record",
        ),
        Index(
            "ix_operating_statement_deal_period",
            "deal_id",
            "period_end",
            "normalized_category",
        ),
        Index(
            "ix_operating_statement_deal_validation",
            "deal_id",
            "validation_status",
        ),
        Index("ix_operating_statement_deal_review", "deal_id", "review_status"),
    )


class LeaseRecordRow(Base):
    """A base lease, amendment or consolidated current-effective lease record."""

    __tablename__ = "lease_records"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    record_key: Mapped[str] = mapped_column(String(160), nullable=False)
    record_type: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str] = mapped_column(String(255), nullable=False)
    guarantor_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    suite: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rentable_area: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    area_unit: Mapped[str | None] = mapped_column(String(8), nullable=True)
    execution_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    commencement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    rent_commencement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiration_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    base_rent_schedule: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    recovery_structure: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recovery_terms: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    options: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    critical_rights: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    security_deposit: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    concessions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    use_clause: Mapped[str | None] = mapped_column(Text, nullable=True)
    amendment_sequence: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    supersedes_record_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("lease_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    source_locator: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    raw_values: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    validation_findings: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "deal_document_id",
            "record_key",
            name="uq_lease_document_record",
        ),
        Index("ix_lease_records_deal_tenant", "deal_id", "tenant_name"),
        Index("ix_lease_records_deal_current", "deal_id", "is_current"),
        Index("ix_lease_records_deal_validation", "deal_id", "validation_status"),
        Index("ix_lease_records_deal_review", "deal_id", "review_status"),
    )


class DealReviewTableRow(Base):
    """One validated row in a transaction- or asset-native CRE Review table."""

    __tablename__ = "deal_review_table_rows"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    deal_document_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_documents.id", ondelete="CASCADE"),
        nullable=True,
    )
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    record_key: Mapped[str] = mapped_column(String(160), nullable=False)
    values: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_locator: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    raw_values: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    validation_findings: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "deal_id",
            "table_name",
            "record_key",
            name="uq_deal_review_table_record",
        ),
        Index(
            "ix_deal_review_rows_table_status",
            "deal_id",
            "table_name",
            "review_status",
        ),
        Index(
            "ix_deal_review_rows_table_validation",
            "deal_id",
            "table_name",
            "validation_status",
        ),
        Index(
            "ix_deal_review_rows_document",
            "deal_document_id",
            "table_name",
        ),
    )


class TabularTableRow(Base):
    """One saved professional Tabular Review inside a CRE Deal."""

    __tablename__ = "tabular_tables"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    purpose: Mapped[str | None] = mapped_column(Text, nullable=True)
    table_kind: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="flexible",
        server_default="flexible",
    )
    row_subject_type: Mapped[str] = mapped_column(String(32), nullable=False)
    native_structure_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_strategy: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="selected",
        server_default="selected",
    )
    context_sources: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    view_config: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    template_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("firm_tabular_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    owner_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id"),
        nullable=False,
    )
    accepted_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    acceptance_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    acceptance_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["professional_work_id", "tenant_id", "workspace_id"],
            ["professional_work.id", "professional_work.tenant_id", "professional_work.workspace_id"],
            name="fk_tabular_tables_work_scope",
            ondelete="RESTRICT",
        ),
        Index("ix_tabular_tables_work_owner", "professional_work_id"),
        Index("ix_tabular_tables_deal_status", "deal_id", "status", "updated_at"),
        Index("ix_tabular_tables_workspace_type", "workspace_id", "table_kind"),
    )


class TabularColumnRow(Base):
    """A typed prompt, manual field, or deterministic calculation column."""

    __tablename__ = "tabular_columns"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tabular_tables.id", ondelete="CASCADE"),
        nullable=False,
    )
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    instruction: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[str] = mapped_column(String(32), nullable=False, default="text", server_default="text")
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    format_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    dependency_column_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    calculation: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    conditions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("tabular_id", "key", name="uq_tabular_column_review_key"),
        UniqueConstraint("tabular_id", "position", name="uq_tabular_column_review_position"),
        Index("ix_tabular_columns_review_position", "tabular_id", "position"),
    )


class TabularSubjectRow(Base):
    """One document, entity, lease, tenant, period, bid, or other reviewed subject."""

    __tablename__ = "tabular_subjects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tabular_tables.id", ondelete="CASCADE"),
        nullable=False,
    )
    record_key: Mapped[str] = mapped_column(String(160), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    assigned_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    flag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("tabular_id", "record_key", name="uq_tabular_subject_review_key"),
        Index("ix_tabular_subjects_review_position", "tabular_id", "position"),
        Index("ix_tabular_subjects_review_status", "tabular_id", "review_status"),
    )


class TabularSubjectSourceRow(Base):
    """One of potentially many Deal documents supporting a Tabular row."""

    __tablename__ = "tabular_subject_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_tables.id", ondelete="CASCADE"), nullable=False
    )
    row_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_subjects.id", ondelete="CASCADE"), nullable=False
    )
    deal_document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("deal_documents.id", ondelete="RESTRICT"), nullable=False
    )
    source_role: Mapped[str] = mapped_column(String(24), nullable=False, default="primary", server_default="primary")
    source_locator: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("row_id", "deal_document_id", name="uq_tabular_row_document"),
        Index("ix_tabular_row_sources_row_position", "row_id", "position"),
    )


class TabularCellRow(Base):
    """One source-linked answer and its professional review state."""

    __tablename__ = "tabular_cells"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_tables.id", ondelete="CASCADE"), nullable=False
    )
    row_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_subjects.id", ondelete="CASCADE"), nullable=False
    )
    column_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_columns.id", ondelete="CASCADE"), nullable=False
    )
    value: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    display_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="empty",
        server_default="empty",
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unreviewed",
        server_default="unreviewed",
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    basis: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance_sources: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    flag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    assigned_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    promoted_field_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("extracted_fields.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("row_id", "column_id", name="uq_tabular_cell_row_column"),
        Index("ix_tabular_cells_review_status", "tabular_id", "review_status"),
        Index("ix_tabular_cells_review_execution", "tabular_id", "execution_status"),
    )


class TabularCellSourceRow(Base):
    """Exact evidence location supporting one Tabular cell."""

    __tablename__ = "tabular_cell_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_tables.id", ondelete="CASCADE"), nullable=False
    )
    cell_id: Mapped[str] = mapped_column(String(36), ForeignKey("tabular_cells.id", ondelete="CASCADE"), nullable=False)
    deal_document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("deal_documents.id", ondelete="RESTRICT"), nullable=False
    )
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    table_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    row_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    column_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    cell_range: Mapped[str | None] = mapped_column(String(48), nullable=True)
    bounding_box: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    source_locator: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    quoted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_tabular_cell_sources_cell", "cell_id"),
        Index("ix_tabular_cell_sources_document", "deal_document_id"),
    )


class TabularCellRevisionRow(Base):
    """Immutable value history for a corrected or rerun cell."""

    __tablename__ = "tabular_cell_revisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_tables.id", ondelete="CASCADE"), nullable=False
    )
    cell_id: Mapped[str] = mapped_column(String(36), ForeignKey("tabular_cells.id", ondelete="CASCADE"), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_value: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    value: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    changed_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("cell_id", "revision_number", name="uq_tabular_cell_revision"),
        Index("ix_tabular_cell_revisions_cell", "cell_id", "revision_number"),
    )


class TabularCommentRow(Base):
    """Resolvable professional discussion attached to a review, row, column, or cell."""

    __tablename__ = "tabular_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_tables.id", ondelete="CASCADE"), nullable=False
    )
    row_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tabular_subjects.id", ondelete="CASCADE"), nullable=True
    )
    column_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tabular_columns.id", ondelete="CASCADE"), nullable=True
    )
    cell_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tabular_cells.id", ondelete="CASCADE"), nullable=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open", server_default="open")
    created_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (Index("ix_tabular_comments_review_status", "tabular_id", "status"),)


class TabularActivityRow(Base):
    """Immutable professional and structural activity within a Tabular Review."""

    __tablename__ = "tabular_activity"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_tables.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    activity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_tabular_activity_review_created", "tabular_id", "created_at"),
        Index("ix_tabular_activity_actor", "workspace_id", "actor_user_id"),
    )


class TabularRunRow(Base):
    """Durable, idempotent execution over selected rows and columns."""

    __tablename__ = "tabular_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_tables.id", ondelete="CASCADE"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", server_default="queued")
    target_column_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    target_row_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    total_cells: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    completed_cells: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    failed_cells: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    skipped_cells: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # A Tabular run is a durable queue item. The lease is a fencing boundary:
    # only the current owner/generation may persist progress, and an expired
    # owner can be reclaimed after process death.
    lease_owner_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    lease_generation: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        server_default="3",
    )
    created_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("tabular_id", "idempotency_key", name="uq_tabular_run_idempotency"),
        Index("ix_tabular_runs_review_status", "tabular_id", "status", "created_at"),
        Index("ix_tabular_runs_recovery", "status", "lease_expires_at", "created_at"),
    )


class TabularRunEventRow(Base):
    """Replayable event for real-time Tabular execution."""

    __tablename__ = "tabular_run_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    tabular_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tabular_tables.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("tabular_runs.id", ondelete="CASCADE"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("run_id", "sequence", name="uq_tabular_run_event_sequence"),
        Index("ix_tabular_run_events_run_sequence", "run_id", "sequence"),
    )


class FirmTabularTemplateRow(Base):
    """A reusable firm-managed CRE Tabular Review definition."""

    __tablename__ = "firm_tabular_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    purpose: Mapped[str | None] = mapped_column(Text, nullable=True)
    row_subject_type: Mapped[str] = mapped_column(String(32), nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_strategy: Mapped[str] = mapped_column(
        String(32), nullable=False, default="selected", server_default="selected"
    )
    column_definitions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("workspace_id", "name", "version", name="uq_firm_tabular_template_version"),
        Index("ix_firm_tabular_templates_workspace_active", "workspace_id", "is_active"),
    )


class DealValuationRunRow(Base):
    """One deterministic valuation analysis over admitted facts and explicit assumptions."""

    __tablename__ = "deal_valuation_runs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="completed",
        server_default="completed",
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    valuation_date: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    methods: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    source_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    assumptions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    market_evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    method_results: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    conclusion: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    warnings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["professional_work_id", "tenant_id", "workspace_id"],
            ["professional_work.id", "professional_work.tenant_id", "professional_work.workspace_id"],
            name="fk_deal_valuation_runs_work_scope",
            ondelete="RESTRICT",
        ),
        Index("ix_deal_valuation_runs_work_owner", "professional_work_id"),
        UniqueConstraint(
            "professional_work_id",
            "input_hash",
            name="uq_deal_valuation_work_input",
        ),
        Index("ix_deal_valuation_runs_deal", "deal_id", "created_at"),
        Index("ix_deal_valuation_runs_review", "tenant_id", "review_status"),
        Index("ix_deal_valuation_runs_work", "professional_work_id", "created_at"),
    )


class DealUnderwritingRunRow(Base):
    """One auditable underwriting execution over a verified deal snapshot."""

    __tablename__ = "deal_underwriting_runs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="running",
        server_default="running",
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    source_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    assumptions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    readiness: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    warnings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    variance_override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_artifact_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    production_deliverable_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_production_deliverables.id", ondelete="SET NULL"),
        nullable=True,
    )
    production_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    policy_evaluation_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id"),
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["professional_work_id", "tenant_id", "workspace_id"],
            ["professional_work.id", "professional_work.tenant_id", "professional_work.workspace_id"],
            name="fk_deal_underwriting_runs_work_scope",
            ondelete="RESTRICT",
        ),
        Index("ix_deal_underwriting_runs_work_owner", "professional_work_id"),
        Index("ix_underwriting_runs_deal_created", "deal_id", "created_at"),
        Index("ix_underwriting_runs_tenant_status", "tenant_id", "status"),
        Index("ix_underwriting_runs_deal_review", "deal_id", "review_status"),
    )


class DealUnderwritingScenarioRow(Base):
    """A deterministic base, downside, or upside case within one run."""

    __tablename__ = "deal_underwriting_scenarios"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    underwriting_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_underwriting_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    scenario_name: Mapped[str] = mapped_column(String(32), nullable=False)
    assumptions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "underwriting_run_id",
            "scenario_name",
            name="uq_underwriting_run_scenario",
        ),
        Index("ix_underwriting_scenarios_deal", "deal_id", "scenario_name"),
    )


class DealDecisionPackageRow(Base):
    """A governed Deal decision package pinned to its authority policy."""

    __tablename__ = "deal_decision_packages"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    underwriting_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_underwriting_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_gate_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="final",
        server_default="final",
    )
    authority_policy_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("firm_policy_versions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    authority_rule_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("firm_policy_rules.id", ondelete="RESTRICT"),
        nullable=True,
    )
    authority_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    supporting_deal_document_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    supporting_deliverable_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    recommendation: Mapped[str] = mapped_column(String(24), nullable=False)
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    investment_thesis: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    key_risks: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    conditions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    memo_artifact_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    underwriting_memo_artifact_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    production_deliverable_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_production_deliverables.id", ondelete="SET NULL"),
        nullable=True,
    )
    production_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    policy_evaluation_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id"),
        nullable=False,
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    finalized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "deal_id",
            "underwriting_run_id",
            "decision_gate_type",
            name="uq_decision_package_run_gate",
        ),
        Index("ix_decision_packages_deal_created", "deal_id", "created_at"),
        Index("ix_decision_packages_tenant_status", "tenant_id", "status"),
    )


class DealApprovalCheckpointRow(Base):
    """One named human approval checkpoint for an IC package."""

    __tablename__ = "deal_approval_checkpoints"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    decision_package_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_decision_packages.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    authority_checkpoint_code: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    required_role: Mapped[str | None] = mapped_column(String(80), nullable=True)
    assigned_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    conditions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    decided_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "decision_package_id",
            "sequence",
            name="uq_decision_package_checkpoint_sequence",
        ),
        Index("ix_approval_checkpoints_package", "decision_package_id", "status"),
        Index("ix_approval_checkpoints_assignee", "assigned_user_id", "status"),
    )


class DealInvestmentDecisionRow(Base):
    """The final authorized investment decision and its conditions."""

    __tablename__ = "deal_investment_decisions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    decision_package_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_decision_packages.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    underwriting_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_underwriting_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_gate_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="final",
        server_default="final",
    )
    authority_policy_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("firm_policy_versions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    authority_rule_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("firm_policy_rules.id", ondelete="RESTRICT"),
        nullable=True,
    )
    authority_mode: Mapped[str | None] = mapped_column(String(40), nullable=True)
    authority_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    authority_participant_user_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    recorded_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    conditions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    decided_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id"),
        nullable=False,
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_investment_decisions_deal", "deal_id", "decided_at"),
        Index("ix_investment_decisions_tenant", "tenant_id", "decision"),
    )


class DealUnderwritingPrecedentRow(Base):
    """Immutable CRE precedent snapshot created from a final IC decision."""

    __tablename__ = "deal_underwriting_precedents"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    property_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="SET NULL"),
        nullable=True,
    )
    underwriting_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_underwriting_runs.id"),
        nullable=False,
    )
    decision_package_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_decision_packages.id"),
        nullable=False,
    )
    investment_decision_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_investment_decisions.id"),
        nullable=False,
        unique=True,
    )
    model_artifact_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    memo_artifact_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    property_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    asset_class: Mapped[str | None] = mapped_column(String(40), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    gross_leasable_area: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 4),
        nullable=True,
    )
    area_unit: Mapped[str | None] = mapped_column(String(8), nullable=True)
    deal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    deal_type: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    purchase_price: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 6),
        nullable=True,
    )
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    recommendation: Mapped[str] = mapped_column(String(24), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    conditions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    investment_thesis: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    key_risks: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    assumptions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    base_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    downside_metrics: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    upside_metrics: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    source_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_underwriting_precedents_workspace_decided",
            "workspace_id",
            "decided_at",
        ),
        Index(
            "ix_underwriting_precedents_tenant_asset_decision",
            "tenant_id",
            "asset_class",
            "decision",
        ),
        Index(
            "ix_underwriting_precedents_tenant_location",
            "tenant_id",
            "country_code",
            "region",
            "city",
        ),
    )


class FirmIntelligenceRecordRow(Base):
    """Structured, evidence-linked CRE knowledge retained by the firm."""

    __tablename__ = "firm_intelligence_records"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    record_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_links: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    tags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    asset_class: Mapped[str | None] = mapped_column(String(40), nullable=True)
    deal_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    effective_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_firm_intelligence_workspace_type",
            "workspace_id",
            "record_type",
            "effective_at",
        ),
        Index(
            "ix_firm_intelligence_tenant_asset",
            "tenant_id",
            "asset_class",
            "deal_type",
        ),
        Index("ix_firm_intelligence_deal", "deal_id", "record_type"),
    )


class DealProductionDeliverableRow(Base):
    """A bounded professional CRE work product that Cyrenza may deliver."""

    __tablename__ = "deal_production_deliverables"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    property_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="SET NULL"),
        nullable=True,
    )
    deliverable_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    evidence_class: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="controlled_proof",
        server_default="controlled_proof",
    )
    evaluation_mode: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="controlled_fixture",
        server_default="controlled_fixture",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    exclusions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    responsibility_boundary: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    acceptance_requirements: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    source_cutoff_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    responsible_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["professional_work_id", "tenant_id", "workspace_id"],
            ["professional_work.id", "professional_work.tenant_id", "professional_work.workspace_id"],
            name="fk_deal_production_deliverables_work_scope",
            ondelete="RESTRICT",
        ),
        Index("ix_deal_production_deliverables_work_owner", "professional_work_id"),
        Index("ix_prod_deliverables_deal_status", "deal_id", "status"),
        Index("ix_prod_deliverables_owner_due", "responsible_user_id", "due_at"),
        Index("ix_prod_deliverables_property", "property_id", "created_at"),
    )


class ProductionDeliverableVersionRow(Base):
    """An immutable source/output snapshot for one deliverable revision."""

    __tablename__ = "production_deliverable_versions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deliverable_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_production_deliverables.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    artifact_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    policy_version_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    production_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    produced_by: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="cyrenza",
        server_default="cyrenza",
    )
    manual_production_intervention_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("deliverable_id", "version", name="uq_prod_deliverable_version"),
        Index("ix_prod_versions_deliverable_status", "deliverable_id", "status"),
        Index("ix_prod_versions_artifact", "artifact_id"),
    )


class DeliverableEvaluationRow(Base):
    """One extraction, structure, calculation, policy, or judgment gate."""

    __tablename__ = "deliverable_evaluations"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deliverable_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    evaluation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    evaluator_type: Mapped[str] = mapped_column(String(24), nullable=False)
    evaluator_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="running",
        server_default="running",
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_deliv_evaluations_version", "deliverable_version_id", "evaluation_type"),
        Index("ix_deliv_evaluations_status", "tenant_id", "status"),
    )


class EvaluationFindingRow(Base):
    """A severity-classified defect, uncertainty, or policy exception."""

    __tablename__ = "evaluation_findings"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deliverable_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    evaluation_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deliverable_evaluations.id", ondelete="SET NULL"),
        nullable=True,
    )
    severity: Mapped[str] = mapped_column(String(2), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="open",
        server_default="open",
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    affected_object_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    affected_object_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    affected_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_links: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    economic_impact: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    detected_by: Mapped[str] = mapped_column(String(24), nullable=False)
    was_escalated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    escaped_delivery: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    root_cause: Mapped[str | None] = mapped_column(String(120), nullable=True)
    preventability: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_eval_findings_version_status", "deliverable_version_id", "status"),
        Index("ix_eval_findings_severity_escape", "tenant_id", "severity", "escaped_delivery"),
        Index("ix_eval_findings_assignee", "assigned_user_id", "status"),
    )


class HumanReviewSessionRow(Base):
    """Measured customer professional-review time for one deliverable version."""

    __tablename__ = "human_review_sessions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deliverable_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    reviewer_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewer_role: Mapped[str] = mapped_column(String(80), nullable=False)
    review_layer: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="active",
        server_default="active",
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    active_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    paused_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    active_seconds: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    cost_rate_per_hour: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 4),
        nullable=True,
    )
    cost_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    senior_escalation_required: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_human_review_version", "deliverable_version_id", "status"),
        Index("ix_human_review_reviewer", "reviewer_user_id", "started_at"),
    )


class ProductionCorrectionRow(Base):
    """A human or deterministic correction to a produced professional output."""

    __tablename__ = "production_corrections"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deliverable_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    finding_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("evaluation_findings.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    previous_value: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    corrected_value: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    root_cause: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prevention_candidate: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_prod_corrections_version", "deliverable_version_id", "created_at"),
        Index("ix_prod_corrections_finding", "finding_id"),
    )


class DeliverableAcceptanceRow(Base):
    """One human acceptance decision over a specific immutable version."""

    __tablename__ = "deliverable_acceptances"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deliverable_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    unresolved_findings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    responsibility_manifest: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    accepted_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    accepted_by_role: Mapped[str] = mapped_column(String(80), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_deliv_acceptances_version", "deliverable_version_id", "decided_at"),
        Index("ix_deliv_acceptances_tenant_decision", "tenant_id", "decision"),
    )


class ProductionLearningEventRow(Base):
    """A typed link from production feedback to its native CRE source object."""

    __tablename__ = "production_learning_events"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    property_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="SET NULL"),
        nullable=True,
    )
    deliverable_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_object_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_object_id: Mapped[str] = mapped_column(String(64), nullable=False)
    client_scope: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="client_only",
        server_default="client_only",
    )
    generalized_use_allowed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_links: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_prod_learning_deal_event", "deal_id", "event_type", "created_at"),
        Index("ix_prod_learning_property", "property_id", "created_at"),
        Index("ix_prod_learning_source", "source_object_type", "source_object_id"),
    )


class ProductionRoleCostRateRow(Base):
    """Customer workspace role rate used only for review-cost measurement."""

    __tablename__ = "production_role_cost_rates"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    role_name: Mapped[str] = mapped_column(String(80), nullable=False)
    hourly_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "role_name",
            "effective_from",
            name="uq_prod_role_cost_effective",
        ),
        Index(
            "ix_prod_role_cost_workspace",
            "workspace_id",
            "role_name",
        ),
    )


class FirmPolicySetRow(Base):
    """A named collection of deterministic institutional CRE standards."""

    __tablename__ = "firm_policy_sets"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="active",
        server_default="active",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_firm_policy_set_name"),
        Index("ix_firm_policy_sets_workspace_status", "workspace_id", "status"),
    )


class FirmPolicyVersionRow(Base):
    """An immutable, effective-dated version of a Firm Policy set."""

    __tablename__ = "firm_policy_versions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    policy_set_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("firm_policy_sets.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    effective_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    effective_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    activated_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("policy_set_id", "version", name="uq_firm_policy_version"),
        Index("ix_firm_policy_versions_active", "workspace_id", "status", "effective_from"),
    )


class FirmPolicyRuleRow(Base):
    """One safely interpreted rule; never arbitrary customer code."""

    __tablename__ = "firm_policy_rules"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    policy_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("firm_policy_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    rule_code: Mapped[str] = mapped_column(String(80), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    definition: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    failure_message: Mapped[str] = mapped_column(Text, nullable=False)
    exception_permitted: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    required_approval_role: Mapped[str | None] = mapped_column(String(80), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("policy_version_id", "rule_code", name="uq_firm_policy_rule_code"),
        Index("ix_firm_policy_rules_version_position", "policy_version_id", "position"),
    )


class FirmStandardCandidateRow(Base):
    """A reviewed proposal from firm experience; never an active Standard itself."""

    __tablename__ = "firm_standard_candidates"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_object_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    proposed_rule: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="proposed",
        server_default="proposed",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    promoted_policy_set_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("firm_policy_sets.id", ondelete="SET NULL"),
        nullable=True,
    )
    promoted_policy_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("firm_policy_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    promoted_policy_rule_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("firm_policy_rules.id", ondelete="SET NULL"),
        nullable=True,
    )
    promoted_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    promoted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_standard_candidates_workspace_status", "workspace_id", "status", "updated_at"),
        Index("ix_standard_candidates_source", "source_type", "source_object_id"),
        Index("ix_standard_candidates_deal", "deal_id", "created_at"),
    )


class DealPolicyEvaluationRow(Base):
    """A Deal evaluation pinned to exact policy, evidence, and analysis state."""

    __tablename__ = "deal_policy_evaluations"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    policy_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("firm_policy_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    underwriting_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_underwriting_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_package_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_decision_packages.id", ondelete="SET NULL"),
        nullable=True,
    )
    deliverable_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    context_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    results: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    evaluated_by: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="policy_engine",
        server_default="policy_engine",
    )
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_deal_policy_eval_deal", "deal_id", "evaluated_at"),
        Index("ix_deal_policy_eval_run", "underwriting_run_id", "status"),
        Index("ix_deal_policy_eval_package", "decision_package_id", "status"),
    )


class DealPolicyExceptionRow(Base):
    """A governed human exception to one failed Firm Policy rule."""

    __tablename__ = "deal_policy_exceptions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    policy_evaluation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_policy_evaluations.id", ondelete="CASCADE"),
        nullable=False,
    )
    policy_rule_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("firm_policy_rules.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    requested_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    decided_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "policy_evaluation_id",
            "policy_rule_id",
            name="uq_deal_policy_exception_rule",
        ),
        Index("ix_deal_policy_exceptions_status", "workspace_id", "status"),
    )


class PropertyPerformancePeriodRow(Base):
    """A governed reporting period of actual Property performance."""

    __tablename__ = "property_performance_periods"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    property_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    period_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    actual_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    budget_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    business_plan_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    operating_statement: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    rent_roll_summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    debt_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    valuation_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    capex_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_links: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    approved_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "property_id",
            "period_start",
            "period_end",
            "period_type",
            name="uq_property_performance_period",
        ),
        Index("ix_property_performance_timeline", "property_id", "period_end"),
        Index("ix_property_performance_status", "workspace_id", "status"),
    )


class PropertyCovenantDefinitionRow(Base):
    """An effective-dated deterministic debt covenant for a Property."""

    __tablename__ = "property_covenant_definitions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    property_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    covenant_type: Mapped[str] = mapped_column(String(40), nullable=False)
    metric_path: Mapped[str] = mapped_column(String(255), nullable=False)
    operator: Mapped[str] = mapped_column(String(8), nullable=False)
    threshold: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(24), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    cure_terms: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_links: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="active",
        server_default="active",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (Index("ix_property_covenants_effective", "property_id", "effective_from", "effective_to"),)


class PropertyCovenantResultRow(Base):
    """One covenant test against an exact approved performance period."""

    __tablename__ = "property_covenant_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    property_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="CASCADE"),
        nullable=False,
    )
    performance_period_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("property_performance_periods.id", ondelete="CASCADE"),
        nullable=False,
    )
    covenant_definition_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("property_covenant_definitions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    actual_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    threshold: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    operator: Mapped[str] = mapped_column(String(8), nullable=False)
    headroom: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    tested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "performance_period_id",
            "covenant_definition_id",
            name="uq_property_covenant_result",
        ),
        Index("ix_property_covenant_breaches", "property_id", "status", "tested_at"),
    )


class PropertyAssetEventRow(Base):
    """A material lease, capital, valuation, financing, or physical event."""

    __tablename__ = "property_asset_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    property_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    economic_impact: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_links: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (Index("ix_property_asset_events_timeline", "property_id", "effective_date"),)


class PropertyBusinessPlanMilestoneRow(Base):
    """A measurable approved business-plan commitment and its actual result."""

    __tablename__ = "property_business_plan_milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    property_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="CASCADE"),
        nullable=False,
    )
    originating_deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    target: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    actual: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_links: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (Index("ix_property_milestones_due", "property_id", "status", "target_date"),)


class PropertySurveillanceReviewRow(Base):
    """A deterministic actual-vs-plan Property review prepared for acceptance."""

    __tablename__ = "property_surveillance_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    property_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="CASCADE"),
        nullable=False,
    )
    professional_work_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    performance_period_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("property_performance_periods.id", ondelete="RESTRICT"),
        nullable=False,
    )
    baseline_deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="RESTRICT"),
        nullable=False,
    )
    baseline_underwriting_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deal_underwriting_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    comparison: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    exceptions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    covenant_result_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    requires_reunderwriting: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    recommended_deal_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    production_deliverable_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deal_production_deliverables.id", ondelete="SET NULL"),
        nullable=True,
    )
    production_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("production_deliverable_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    triggered_deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "performance_period_id",
            "baseline_underwriting_run_id",
            name="uq_property_surveillance_baseline",
        ),
        Index("ix_property_surveillance_timeline", "property_id", "created_at"),
        Index("ix_property_surveillance_trigger", "workspace_id", "requires_reunderwriting"),
    )


class PropertyLifecycleDealLinkRow(Base):
    """A typed lifecycle link without rewriting the original transaction."""

    __tablename__ = "property_lifecycle_deal_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    property_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("properties.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="RESTRICT"),
        nullable=False,
    )
    to_deal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=False,
    )
    surveillance_review_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("property_surveillance_reviews.id", ondelete="SET NULL"),
        nullable=True,
    )
    link_type: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("from_deal_id", "to_deal_id", name="uq_property_lifecycle_deal_link"),
        Index("ix_property_lifecycle_links", "property_id", "created_at"),
    )


class CollectionRow(Base):
    """Optional private continuity for Assistant conversations and material.

    A Collection is not a Deal or a shared workspace. The optional Deal link
    records a genuine commercial subject without requiring one for CRE work.
    """

    __tablename__ = "collections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    deal_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("deals.id", ondelete="SET NULL"), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_collections_owner_updated", "tenant_id", "owner_id", "updated_at"),
    )


class ConversationRow(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    collection_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("collections.id", ondelete="SET NULL"), nullable=True, index=True,
    )
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=ConversationStatus.ACTIVE.value)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("ix_conv_tenant_workspace_user", "tenant_id", "workspace_id", "user_id"),
        Index("ix_conv_tenant_workspace_status", "tenant_id", "workspace_id", "status"),
    )


class NativeContextRow(Base):
    """Authorized host-object association, not a second owner of work.

    Captured content lives in screened, versioned Vault evidence. The host
    object hash and target are lookup hints only; they grant no access.
    """

    __tablename__ = "assistant_native_contexts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False)
    host: Mapped[str] = mapped_column(String(16), nullable=False)
    object_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(255), nullable=False)
    result_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    result_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    current_capture_file_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=True,
    )
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    external_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "owner_id", "host", "object_key_hash", "target_id", name="uq_native_context_target"),
        UniqueConstraint("id", "tenant_id", "owner_id", name="uq_native_context_scope"),
        Index("ix_native_context_conversation", "tenant_id", "conversation_id"),
        Index("ix_native_context_capture", "current_capture_file_id"),
    )


class NativeEditRow(Base):
    """Idempotent compare-before-write and read-back receipt for one target."""

    __tablename__ = "assistant_native_edits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False)
    context_id: Mapped[str] = mapped_column(String(36), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    base_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    base_capture_file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=False,
    )
    result_basis: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    operation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    after_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="planned", server_default="planned", nullable=False)
    observed_file_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["context_id", "tenant_id", "owner_id"],
            ["assistant_native_contexts.id", "assistant_native_contexts.tenant_id", "assistant_native_contexts.owner_id"],
            name="fk_native_edit_context_scope", ondelete="RESTRICT",
        ),
        UniqueConstraint("context_id", "idempotency_key", name="uq_native_edit_idempotency"),
        Index("ix_native_edit_owner", "tenant_id", "owner_id"),
        Index("ix_native_edit_base_capture", "base_capture_file_id"),
        Index("ix_native_edit_observed", "observed_file_id"),
    )


class MessageRow(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("conversations.id"), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tool_calls: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    tool_results: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # 2026-05-19 — resolved inline-citation list for this assistant
    # turn. One entry per emitted [PROV:…] / [WEB:…] / [FACT:…]
    # marker, in the same shape the streaming ``citation_delta`` and
    # ``message_delta.citations`` payloads carry: ``{ordinal,
    # marker_id, kind, source_type, chunk_id, source_file_id, page,
    # filename, section_path, preview, orphan?}``. Lets a conversation
    # reload paint the citation drawer without re-streaming.
    citations: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    thinking_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    thinking_tokens: Mapped[int] = mapped_column(Integer, default=0)
    stop_reason: Mapped[str] = mapped_column(String(20), default="end_turn", server_default="end_turn")
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    attachments: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    # Phase 2 — turn-level idempotency. sha256(conv|role|seq|tenant|
    # content_hash[:32])[:32]. NULL on legacy rows; the unique partial
    # index excludes NULLs so backfill is not required. Populated by
    # ``_persist`` on every insert; an IntegrityError is caught and
    # resolved by re-selecting the existing row.
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_msg_conversation_sequence", "conversation_id", "sequence"),
        Index(
            "ux_messages_idempotency_key",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )


class UserActionRequestRow(Base):
    """A durable, authenticated boundary for an action reserved to a user.

    The assistant may create a request, but it cannot resolve one. Resolution
    is recorded only when the next authenticated request carries the exact
    action identifier and a permitted option (or an allowed free-form answer).
    """

    __tablename__ = "user_action_requests"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    # The assistant message is persisted at the end of a streaming turn, so
    # this is an audit correlation identifier rather than an immediate FK.
    message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
    )
    authority_work_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("professional_work.id", ondelete="SET NULL"),
        nullable=True,
    )
    action_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    default_option_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    allow_freeform: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    request_payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    target: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    selected_option_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_user_action_requests_conversation",
            "conversation_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_user_action_requests_authority_work",
            "authority_work_id",
            "status",
            "created_at",
        ),
    )


class VaultFileRow(Base):
    __tablename__ = "vault_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    document_type: Mapped[str] = mapped_column(String(20), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Storage/trust state. Only ``ready`` is user-visible.
    # pending -> quarantined -> ready
    #                     \-> rejected
    # pending may also become failed when durable storage fails.
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="ready",
        server_default="ready",
    )
    security_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    security_scan_engine: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    security_scan_error: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )
    security_scanned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Phase 7 vault-remediation (Tranche 1 H5 + Tranche 2 M3): MIME detected
    # from magic bytes at upload; drives Content-Type on download.
    content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Phase 7 vault-remediation (Tranche 2 M6): pin the backend used at
    # upload so env-var flips don't orphan reads.
    storage_backend: Mapped[str | None] = mapped_column(String(16), nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    is_indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    # Phase 4 — explicit indexing state the frontend can surface.
    # Values include quarantined, pending, processing, indexed, failed, unsupported.
    # `is_indexed` is kept for backwards-compat and is True iff indexing_status == "indexed".
    indexing_status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )
    indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    indexing_error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    # Tranche 4: typed FK to vault_folders. NULL = workspace root
    # (single, explicit meaning — no more ambiguity with "did the
    # folder fail to resolve?"). The legacy ``folder`` text column was
    # dropped by migration 023; every read path now uses ``folder_id``.
    folder_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("vault_folders.id", ondelete="RESTRICT"),
        nullable=True,
    )
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    # Versioning
    version: Mapped[int] = mapped_column(Integer, default=1)
    parent_file_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True)
    # Soft delete
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    deleted_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Access control
    access_level: Mapped[str] = mapped_column(
        String(20),
        default="workspace",
    )  # workspace | restricted | confidential
    allowed_users: Mapped[list] = mapped_column(JSONB, default=list)
    # Document date extraction. List of dicts:
    #   [{date: "2026-08-31", iso_date: "...", action: "contract
    #     termination", confidence: 0.85, source_snippet: "..."}, ...]
    # Populated during ingestion when document-date extraction is enabled.
    extracted_deadlines: Mapped[list | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    # A file may be scoped to a CRE deal, asset, property, or project.
    # NULL keeps it visible to workspace-wide Vault queries.
    entity_type: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )
    entity_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        # Tranche 4: legacy ``ix_vault_workspace_folder`` (on text column)
        # was dropped by migration 023; the new index lives on
        # ``(workspace_id, folder_id)`` and is created in the migration
        # because it's a partial index (PG only) referencing
        # deleted_at IS NULL.
        # Phase 7 vault-remediation (Tranche 1 B2): reconciler's hot query
        # scans by (status, created_at) to find old PENDING rows.
        Index("ix_vault_files_status_created", "status", "created_at"),
        # Capability 1 (migration 057): compound index for workspace
        # listings on large tenants. The pre-existing single-column
        # tenant_id index triggered a full-table scan when filtering
        # by (tenant_id, workspace_id) together, which is the shape
        # of every workspace-scoped file list.
        Index("ix_vault_files_tenant_workspace", "tenant_id", "workspace_id"),
        # T-AE Phase 1 P1.1 — entity-scoped vault queries.
        Index(
            "ix_vault_files_tenant_entity",
            "tenant_id",
            "entity_type",
            "entity_id",
            postgresql_where=text("entity_type IS NOT NULL"),
        ),
    )


class CollectionFileRow(Base):
    """One exact Vault version deliberately introduced into a Collection."""

    __tablename__ = "collection_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    collection_id: Mapped[str] = mapped_column(String(36), ForeignKey("collections.id", ondelete="CASCADE"), nullable=False)
    vault_file_id: Mapped[str] = mapped_column(String(36), ForeignKey("vault_files.id", ondelete="CASCADE"), nullable=False)
    added_by_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("collection_id", "vault_file_id", name="uq_collection_file_version"),
        Index("ix_collection_files_scope", "tenant_id", "collection_id", "created_at"),
    )


class VaultDocumentPageRow(Base):
    """Current page-level OCR and layout state for a trusted Vault file."""

    __tablename__ = "vault_document_pages"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    vault_file_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="CASCADE"),
        nullable=False,
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    processing_state: Mapped[str] = mapped_column(String(24), nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(40), nullable=False)
    extraction_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="reader-v3",
        server_default="reader-v3",
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[float | None] = mapped_column(Float, nullable=True)
    height: Mapped[float | None] = mapped_column(Float, nullable=True)
    rotation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rotation_applied: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0,
        server_default="0",
    )
    is_truncated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    warnings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    text_length: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    layout_regions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "vault_file_id",
            "page_number",
            name="uq_vault_document_page_number",
        ),
        Index(
            "ix_vault_document_pages_state",
            "tenant_id",
            "processing_state",
            "updated_at",
        ),
    )


class VaultFolderRow(Base):
    """First-class folder entity (Tranche 4).

    Replaces the dual ``document_type='folder'`` / implicit text-path
    model. Every folder lives here; every file references one (or none,
    meaning workspace root) via :attr:`VaultFileRow.folder_id`.

    The ``path`` column is materialised on write — kept consistent with
    the parent chain by :func:`cyrenza.vault.folders.materialise_path`.
    Reads use it as the canonical breadcrumb without recursing through
    parent_id at query time.
    """

    __tablename__ = "vault_folders"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
        index=True,
    )
    parent_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("vault_folders.id", ondelete="RESTRICT"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    # Materialised path with '/' separators. Always kept consistent with
    # parent_id by the helper layer; never edited directly.
    path: Mapped[str] = mapped_column(String(2000), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(36), nullable=False)
    # ACL mirrors VaultFileRow's vocabulary so future folder-level
    # permission enforcement can reuse the same code path.
    access_level: Mapped[str] = mapped_column(String(20), default="workspace")
    allowed_users: Mapped[list] = mapped_column(JSONB, default=list)
    # Stable identity for system-created Property and Deal folders. Display
    # names cannot be identifiers because separate CRE records may share them.
    entity_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    deleted_by: Mapped[str | None] = mapped_column(String(36), nullable=True)

    __table_args__ = (
        Index(
            "ix_vault_folders_workspace_parent",
            "workspace_id",
            "parent_id",
        ),
        Index(
            "ix_vault_folders_workspace_path",
            "workspace_id",
            "path",
        ),
        Index(
            "ux_vault_folders_workspace_entity",
            "workspace_id",
            "entity_type",
            "entity_id",
            unique=True,
            postgresql_where=text("entity_type IS NOT NULL AND entity_id IS NOT NULL AND deleted_at IS NULL"),
            sqlite_where=text("entity_type IS NOT NULL AND entity_id IS NOT NULL AND deleted_at IS NULL"),
        ),
    )


class VaultFolderImportRow(Base):
    """One durable, idempotent upload of a nested local folder tree."""

    __tablename__ = "vault_folder_imports"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    root_folder_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("vault_folders.id", ondelete="RESTRICT"),
        nullable=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    manifest_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_label: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    total_files: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_files: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    failed_files: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "created_by_user_id",
            "idempotency_key",
            name="uq_vault_folder_import_idempotency",
        ),
        Index(
            "ix_vault_folder_imports_workspace_status",
            "workspace_id",
            "status",
            "updated_at",
        ),
    )


class VaultFolderImportItemRow(Base):
    """Durable result for one relative path inside a folder import."""

    __tablename__ = "vault_folder_import_items"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
    )
    import_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vault_folder_imports.id", ondelete="CASCADE"),
        nullable=False,
    )
    relative_path: Mapped[str] = mapped_column(String(2000), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    folder_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("vault_folders.id", ondelete="RESTRICT"),
        nullable=True,
    )
    vault_file_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="SET NULL"),
        nullable=True,
    )
    pending_ingestion_id: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True,
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "import_id",
            "relative_path",
            name="uq_vault_folder_import_path",
        ),
        Index("ix_vault_folder_import_items_status", "import_id", "status", "position"),
        Index("ix_vault_folder_import_items_file", "vault_file_id"),
    )


class ArtifactRow(Base):
    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    conversation_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("conversations.id"),
        nullable=True,
        index=True,
    )
    workspace_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=True,
        index=True,
    )
    deal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("deals.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    format: Mapped[str] = mapped_column(String(20), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    download_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    preview_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    # Phase 1 — artifact synthesis instrumentation. All nullable for
    # backwards compat with artifacts produced by the legacy renderer path.
    artifact_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audience: Mapped[str | None] = mapped_column(String(32), nullable=True)
    synthesis_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    synthesis_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    synthesis_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Versioning
    version: Mapped[int] = mapped_column(Integer, default=1)
    parent_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True)
    # Soft delete
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Tranche 10 — reviewer (10A). Default ``not_reviewed`` so legacy
    # artifacts created before T10 keep a meaningful status.
    review_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="not_reviewed",
        default="not_reviewed",
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # JSONB list of issue dicts:
    #   [{severity, location, description, suggested_fix, code?}, ...]
    review_issues: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    review_retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
        default=0,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ArtifactProvenanceRow(Base):
    """One ``[PROV:...]`` marker resolution per row (Tranche 10 10B).

    Populated by :mod:`cyrenza.tools.artifact_synthesis.synthesizer`
    after the synthesis LLM returns the structured output. The
    renderers read this table to turn inline markers into clickable
    citations (PDF superscript, DOCX footnote, HTML anchor, Markdown
    footnote).
    """

    __tablename__ = "artifact_provenance"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    artifact_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        index=True,
    )
    # The marker emitted by the synthesizer. Format:
    # ``<chunk_id>:<source_file_id>:<page>``. The marker_id is what
    # appears inline as ``[PROV:...]``.
    marker_id: Mapped[str] = mapped_column(String(64), nullable=False)
    chunk_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_file_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    quoted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_range: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Render order — preserves the order the markers appeared in the
    # synthesised text so the FE drawer reads top-to-bottom.
    ordinal: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
        default=0,
    )
    # Phase A4 — PROV resolution validation outcome for this marker.
    # ``resolved`` = chunk exists in Weaviate + source_id matches.
    # ``chunk_not_found`` / ``source_mismatch`` = fabricated or mismatched
    # citation (also surfaced as a ``major`` review issue on the parent
    # ArtifactRow). ``validation_skipped`` = Weaviate unavailable at
    # synthesis time (infrastructure failure; not a fabrication).
    # Pre-migration-032 rows default to ``validation_skipped`` so the
    # column is meaningful on historical data.
    resolution_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="validation_skipped",
        default="validation_skipped",
    )
    # Remediation Phase 3 — source-type-specific payload.
    # * Vault rows: NULL (all the metadata they need is already in
    #   the dedicated columns above).
    # * Web rows: ``{url, title, domain, url_hash, accessed_at,
    #   published_at, snippet}``. Renderers read this to build the
    #   "Web Sources" appendix; the JSONB shape lets us evolve the
    #   payload without further migrations.
    provenance_detail: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_artifact_provenance_artifact_marker",
            "artifact_id",
            "marker_id",
        ),
        Index(
            "ix_artifact_provenance_resolution",
            "tenant_id",
            "resolution_status",
        ),
    )


class UsageEventRow(Base):
    __tablename__ = "usage_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    workspace_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    model_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    # Billing channel for product cost attribution.
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_usage_tenant_created", "tenant_id", "created_at"),
        Index(
            "ix_usage_tenant_source_created",
            "tenant_id",
            "source",
            "created_at",
        ),
    )


class TenantQuotaRow(Base):
    __tablename__ = "tenant_quotas"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), unique=True, nullable=False, index=True
    )
    monthly_token_limit: Mapped[int] = mapped_column(Integer, default=10_000_000)
    current_usage: Mapped[int] = mapped_column(Integer, default=0)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Tranche 4: per-tenant overrides for upload throughput. Defaults
    # come from cyrenza.config.Settings (upload_rate_limit_rpm,
    # vault_bulk_upload_max, upload_bytes_per_min_user). NULL means
    # "use the default"; a value here wins.
    upload_rpm_override: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    bulk_max_override: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    upload_bytes_per_min_override: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    # Legacy artifact-corpus settings retained during convergence. Completed
    # artifacts are not Firm Intelligence and auto-indexing is permanently off.
    # Deliberately published institutional records use their governed store.
    #   * ``firm_knowledge_retention_days``: TTL for firm-generated
    #     chunks. Hard-deleted from Weaviate + Postgres on expiry.
    #   * ``firm_knowledge_discoverable_by``: governs who can surface
    #     a prior artifact through Firm Intelligence. ``tenant_wide`` (anyone in
    #     the tenant), ``workspace_only`` (same workspace), or
    #     ``creator_only`` (originating user).
    firm_knowledge_auto_index: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
        default=False,
    )
    firm_knowledge_retention_days: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="365",
        default=365,
    )
    firm_knowledge_discoverable_by: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="workspace_only",
        default="workspace_only",
    )
    # Phase A5 — per-tenant daily LLM-spend ceiling in USD. The pre-flight
    # check raises HTTP 402 once rolling-24h spend hits this value. NULL
    # means use the global default (``settings.tenant_daily_spend_usd_default``).
    # An operator can raise or lower this per tenant via the admin
    # ``PATCH /v1/admin/tenants/{id}/spend-limit`` endpoint.
    daily_spend_usd_limit: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class UploadByteLedgerRow(Base):
    """Persistent audit trail behind the byte-budget rate limiter (Tranche 5).

    Redis is the hot path for grant/refund. This table is the audit
    trail and the cross-restart fallback (if Redis is wiped, the
    sliding window can be reconstructed from rows where
    ``reserved_at >= now() - 60s``).

    Status transitions:
      pending  → committed   (upload succeeded, bytes_committed set)
      pending  → refunded    (upload failed, settled_at set)
      pending  → expired     (sweeper found a >5min orphan reservation)
    """

    __tablename__ = "upload_byte_ledger"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        index=True,
    )
    bytes_reserved: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bytes_committed: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    file_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="pending",
    )
    reserved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "ix_byte_ledger_user_reserved",
            "user_id",
            "reserved_at",
        ),
        Index(
            "ix_byte_ledger_tenant_reserved",
            "tenant_id",
            "reserved_at",
        ),
    )


class ToolInvocationAuditRow(Base):
    """Per-invocation record for internal evidence and production machinery.

    Written by :mod:`cyrenza.tools.tool_audit` immediately after each
    call to artifact rendering, Vault retrieval, market retrieval and other
    low-level services invoked behind authoritative Assistant domain actions.
    Purely observability — never referenced by business logic. The
    scheduler sweep drops rows older than 48h.

    ``input_summary`` is a small JSON blob with the tool-specific
    fields we want on replay (not the raw input). Example shapes:

    * ``create_artifact``:
      ``{"artifact_type": "talent_review", "audience": "board",
         "synthesis_used": true, "synthesis_attempts": 2,
         "final_bytes": 48392, "word_count": 3914, "outcome": "ok"}``
    * ``vault_search``:
      ``{"query": "<first 120 chars>", "top_k": 10, "hits": 7}``
    """

    __tablename__ = "tool_invocation_audit"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True,
        index=True,
    )
    message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tool_name: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    input_summary: Mapped[dict] = mapped_column(JSONB, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    # "ok" | "soft_fail" | "hard_fail"
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_tool_audit_conv_tool",
            "conversation_id",
            "tool_name",
        ),
        Index(
            "ix_tool_audit_agent_tool_created",
            "agent_id",
            "tool_name",
            "created_at",
        ),
    )


class ApiKeyRow(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    key_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    # Tracks which algorithm produced key_hash so the auth path can
    # dispatch verification. ``bcrypt`` for keys minted since PR-I7,
    # ``sha256`` for anything older (migration 045 backfilled the column).
    key_hash_algo: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="sha256",
        server_default="sha256",
    )
    name: Mapped[str] = mapped_column(String(100), default="")
    scopes: Mapped[list] = mapped_column(JSONB, default=list)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC) + timedelta(days=90),
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    rotated_from_key_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("api_keys.id", ondelete="SET NULL"),
        nullable=True,
    )
    replaced_by_key_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("api_keys.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PendingIngestionRow(Base):
    __tablename__ = "pending_ingestions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    file_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    document_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, processing, completed, failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # `last_error` is the summary; `last_error_detail` carries the full trace.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Worker filters `WHERE status IN ('pending','retrying') AND
    # (next_retry_at IS NULL OR next_retry_at <= now())`.
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    lease_owner_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    lease_generation: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        # Worker's ready-to-run scan.
        Index("ix_pending_ingestion_retry", "status", "next_retry_at"),
        Index(
            "ix_pending_ingestion_recovery",
            "status",
            "lease_expires_at",
            "created_at",
        ),
    )


class FolderClassificationRow(Base):
    """Phase H.2 (2026-05-16) — admin-tagged folder defaults.

    An admin can pin a folder so every new upload into it inherits
    the configured ``firm_knowledge_class`` BEFORE the auto-classifier
    runs (skipping the LLM call entirely for trusted folders) and
    every already-ingested file in the folder can be re-tagged in one
    operation via the admin re-tag endpoint.

    Use case: a partner uploads 10 years of legacy memos into a single
    "Firm Memos / Archives" folder. The admin tags the folder
    ``firm_authored_legacy`` once; every new file dropped there +
    every existing file gets the tag without a per-file LLM call.

    Multi-tenant safety: ``(tenant_id, folder_id)`` is the natural
    key. The folder_id references the VaultFolderRow primary key
    (string UUID); we use a soft FK (no SQL constraint) so an
    admin can re-attach a tag if the folder is deleted + re-created.
    """

    __tablename__ = "folder_classifications"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    folder_id: Mapped[str] = mapped_column(String(36), nullable=False)
    # Defaults applied to every new upload into this folder. Both
    # match the enums in ``cyrenza.knowledge.policies``.
    firm_knowledge_class: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )
    # Optional — when set, overrides ingestion's default
    # provenance_source so a folder of bulk-uploaded Deal documents
    # can register as ``connector_sync`` even though they came in
    # via the upload endpoint.
    provenance_source: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )
    # Who tagged the folder + when, for audit.
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        # One classification per (tenant, folder) pair — re-tag is an
        # UPDATE, not an INSERT.
        Index(
            "ux_folder_classifications_tenant_folder",
            "tenant_id",
            "folder_id",
            unique=True,
        ),
    )


class DocumentEntityMentionRow(Base):
    """Tier C1 — entity-graph adjacency list.

    One row per ``(document_id, entity_text)`` pair. Populated during
    vault ingestion by ``cyrenza.knowledge.document_graph.extract_and_store_entities``
    using a Haiku-tier classifier. Backs the "every document that
    mentions Acme Corp" query pattern for legal discovery agents.

    Normalised: ``entity_text`` is lowercase + punctuation-stripped
    for exact-match lookup. ``entity_text_display`` preserves the
    original surface form for the UI.

    ACL is enforced at query time via the joined
    :class:`VaultFileRow` + ``apply_vault_acl``; no workspace_id on
    this row so one tenant can still surface entities across
    workspaces the user has access to.
    """

    __tablename__ = "document_entity_mentions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        index=True,
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vault_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entity_text: Mapped[str] = mapped_column(
        String(300),
        nullable=False,
    )
    entity_text_display: Mapped[str] = mapped_column(
        String(300),
        nullable=False,
    )
    # One of: person | organization | property | tenant | sponsor | lender | contract.
    entity_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="other",
    )
    confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.7,
    )
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        # Query 1: "docs mentioning entity X" — most common path.
        Index(
            "ix_document_entity_mentions_lookup",
            "tenant_id",
            "entity_text",
        ),
        # Query 2: "entities in doc Y" — inverse lookup.
        Index(
            "ix_document_entity_mentions_inverse",
            "document_id",
            "tenant_id",
        ),
        # Dedup guard — re-ingestion shouldn't produce duplicates.
        UniqueConstraint(
            "document_id",
            "entity_text",
            "entity_type",
            name="uq_document_entity_mentions_triple",
        ),
    )


class MemoryRow(Base):
    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)  # Provenance only — not used for filtering
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    memory_type: Mapped[str] = mapped_column(
        String(30), default="fact"
    )  # entity, decision, numeric_fact, preference, task_status, user_correction (T8)
    importance: Mapped[float] = mapped_column(Float, default=0.5)
    entities: Mapped[list] = mapped_column(JSONB, default=list)  # ["XYZ Corp", "John Smith"] — normalized entity names
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Private Assistant correction context.
    # * ``scope`` gates visibility across conversations / workspaces.
    #   The only admitted value is ``conversation``. Personal presentation
    #   preferences live on UserRow.preferences; Deal facts live in Deal
    #   state; institutional knowledge lives in Firm Intelligence.
    # * ``trigger`` names the source that created this memory:
    #   'extraction' (automatic conversation extractor), 'user_correction'
    #   (Loop C correction detector), 'consolidation' (entity
    #   consolidation job), 'remember_tool' (agent invoked the
    #   ``remember`` tool voluntarily).
    # * ``auto_generated`` — True when written by a pipeline hook
    #   (extraction / correction_detector) vs. an explicit agent/tool
    #   action. Used by admin surfaces to sort and by ranking.
    scope: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="conversation",
        default="conversation",
    )
    trigger: Mapped[str | None] = mapped_column(String(32), nullable=True)
    auto_generated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
        default=False,
    )
    # Agent-network-effects PR-1 (migration 055): loose pointer to the
    # AgentConsultationRow this memory summarises. No FK constraint —
    # consultation rows may be purged ahead of memory rows during GDPR
    # cascades, and a dangling pointer here is harmless (the recall path
    # tolerates missing consultation rows).
    consultation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # "from_agent:to_agent". Indexed partially (WHERE scope='consultation')
    # so the pair-scoped recall stays a point lookup even once
    # consultation memories accumulate.
    consultation_pair_key: Mapped[str | None] = mapped_column(
        String(160),
        nullable=True,
    )
    # A memory may be scoped to a CRE deal, asset, property, or project.
    # NULL keeps it visible to workspace-wide recall.
    entity_type: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )
    entity_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "scope = 'conversation'",
            name="ck_memories_private_conversation_scope",
        ),
        Index("ix_memories_tenant_user", "tenant_id", "user_id"),
        Index("ix_memories_tenant_agent", "tenant_id", "agent_id"),
        Index("ix_memories_tenant_scope", "tenant_id", "scope"),
        Index(
            "ix_memories_tenant_consultation",
            "tenant_id",
            "consultation_pair_key",
            postgresql_where=text("scope = 'consultation'"),
        ),
        # T-AE Phase 1 P1.1 — entity-scoped recall.
        Index(
            "ix_memories_tenant_entity",
            "tenant_id",
            "entity_type",
            "entity_id",
            postgresql_where=text("entity_type IS NOT NULL"),
        ),
    )


class AgentConsultationRow(Base):
    """Structured record of one delegate_to_agent call.

    Agent-network-effects PR-1 (migration 055). Each consultation writes
    one row with the full envelope — sub_question, context_summary,
    expected_answer_shape, answer_text, confidence, caveats,
    sources (receiver's PROV/WEB/FACT markers), timing, status.

    Separate from MemoryRow because the schema is rich enough to deserve
    its own table and provenance (ArtifactProvenanceRow.source_file_id)
    needs a stable FK target. A consultation-scoped MemoryRow gets
    written alongside this row for semantic recall of past exchanges —
    the AgentConsultationRow is the authoritative structured record;
    the MemoryRow is its recall surface.
    """

    __tablename__ = "agent_consultations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    workspace_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    from_agent: Mapped[str] = mapped_column(String(100), nullable=False)
    to_agent: Mapped[str] = mapped_column(String(100), nullable=False)
    sub_question: Mapped[str] = mapped_column(Text, nullable=False)
    context_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_answer_shape: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="analysis",
        default="analysis",
    )
    deadline_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="", default="")
    confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        server_default="0.5",
        default=0.5,
    )
    caveats_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # Receiver's own marker records (PROV/WEB/FACT) captured verbatim.
    # Transitive citation surfacing in _provenance_text.py reads this to
    # promote receiver sources into the caller's artifact appendices.
    sources_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    tokens_used: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
        default=0,
    )
    duration_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
        default=0,
    )
    # completed | timeout | failed. String not enum so new states don't
    # cost a migration.
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="completed",
        default="completed",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        # Hot path for build_consultation_context: last N for this pair.
        Index(
            "ix_agent_consultations_tenant_pair",
            "tenant_id",
            "from_agent",
            "to_agent",
            "created_at",
        ),
        Index(
            "ix_agent_consultations_tenant_conversation",
            "tenant_id",
            "conversation_id",
        ),
    )


class InvitationRow(Base):
    __tablename__ = "invitations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="member")
    invited_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    token: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    provider_invitation_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, accepted, expired, cancelled
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_invitations_tenant_email", "tenant_id", "email"),
        Index("ix_invitations_token", "token", unique=True),
    )


class ActivityLogRow(Base):
    __tablename__ = "activity_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    actor_email: Mapped[str] = mapped_column(String(255), default="")
    action: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # user.invited, role.changed, settings.updated, etc.
    resource_type: Mapped[str] = mapped_column(String(50), default="")  # user, workspace, agent, settings
    resource_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Phase 7 vault-remediation (Tranche 3 L2): immutable entries survive
    # GDPR purges (e.g. the purge itself gets logged immutably so there's
    # an auditable record of the deletion action).
    immutable: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # PR5.F1 — set when the daily retention job archives a row. Live
    # rows have ``archived_at IS NULL``; rows older than the
    # retention window are deleted only when mutable. Immutable rows
    # are marked archived here and retain their original content.
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index("ix_activity_tenant_created", "tenant_id", "created_at"),
        Index("ix_activity_tenant_action", "tenant_id", "action"),
        Index("ix_activity_log_immutable", "tenant_id", "immutable"),
        Index("ix_activity_log_archived_at", "archived_at"),
    )


class SecurityAuditEventRow(Base):
    """Append-only, hash-chained record of security-significant actions."""

    __tablename__ = "security_audit_events"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    actor_id: Mapped[str] = mapped_column(String(255), nullable=False)
    actor_email: Mapped[str] = mapped_column(String(255), default="")
    principal_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="human",
    )
    credential_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), default="")
    resource_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_security_audit_tenant_created", "tenant_id", "created_at"),
        Index("ix_security_audit_credential", "credential_id", "created_at"),
        Index("ix_security_audit_event_type", "tenant_id", "event_type"),
    )


class ArtifactTemplateRow(Base):
    """Tenant-level templates for branded artifact generation."""

    __tablename__ = "artifact_templates"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(20), nullable=False)  # docx | pdf | xlsx
    template_config: Mapped[dict] = mapped_column(JSONB, default=dict)
    # template_config: {logo_url, header_image, footer_text, font_family,
    #                   primary_color, secondary_color, margins, cover_page}
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (Index("ix_templates_tenant_format", "tenant_id", "format"),)


# Streaming response persistence


class TenantTrustOverrideRow(Base):
    """Firm-specific trust tier for a web evidence domain."""

    __tablename__ = "tenant_trust_overrides"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    tier: Mapped[int] = mapped_column(Integer, nullable=False)
    set_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_tenant_trust_override_tenant_domain",
            "tenant_id",
            "domain",
            unique=True,
        ),
    )


class WallRow(Base):
    """A tenant security barrier between two sets of CRE deals."""

    __tablename__ = "walls"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    entity_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="deal",
        server_default="deal",
    )
    side_a_user_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    side_a_entity_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    side_b_user_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    side_b_entity_ids: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="true",
        default=True,
    )
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_walls_tenant_active", "tenant_id", "active"),
        Index("ix_walls_tenant_entity_type", "tenant_id", "entity_type"),
    )


class StreamingMessageSnapshotRow(Base):
    """Incremental persistence for in-flight assistant turns.

    Backend support for the FE's "tab closed mid-stream, reload, see what
    was there" recovery path. Without this row, the assistant's turn is
    only persisted to ``MessageRow`` at end-of-turn — closing the tab
    during a 60-second turn would lose everything sent so far (Redis SSE
    accumulator holds it for 1 hour, but a hard tab close + later reload
    after Redis TTL expires would lose state entirely).

    Lifecycle:

    1. First content emission → INSERT row with ``status='streaming'``.
    2. Throttled (every ~5s OR ~500 new chars) → UPDATE ``content`` +
       ``updated_at``.
    3. End of turn → UPDATE ``status='completed'``, ``final_committed_at``,
       and final content.
    4. Mid-turn cancellation / crash (best-effort) → UPDATE
       ``status='interrupted'``.

    A separate table (rather than columns on ``MessageRow``) keeps the
    hot ``messages`` table's read semantics unchanged — every existing
    query that reads ``MessageRow`` continues to see only completed
    turns. The snapshot is checkpoint state, not a substitute for the
    canonical message row.
    """

    __tablename__ = "streaming_message_snapshots"

    # The SSE stream_id is the natural primary key — one row per
    # streaming turn, addressable by the same id the FE uses to resume.
    stream_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    message_id: Mapped[str] = mapped_column(String(36), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
        server_default="",
    )
    tool_calls: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    thinking_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    # streaming | completed | interrupted
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="streaming",
        server_default="streaming",
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
    final_committed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index("ix_streaming_msg_snap_tenant", "tenant_id"),
        Index("ix_streaming_msg_snap_conv", "conversation_id"),
        Index(
            "ix_streaming_msg_snap_status_updated",
            "status",
            "updated_at",
        ),
    )


class TenantTemplateOverrideRow(Base):
    __tablename__ = "tenant_template_overrides"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    artifact_type: Mapped[str] = mapped_column(String(64), nullable=False)
    # When set, override_sections is a list of dicts with the same keys as
    # SectionSpec: {heading, min_words, required, guidance} — plus an
    # optional `boilerplate` field for required standing text and an
    # optional `remove: true` marker (only honoured when replace_sections
    # is False, i.e. patch mode).
    override_sections: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    override_type_guidance: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_domain_guidance: Mapped[str | None] = mapped_column(Text, nullable=True)
    # bluebook | oscola | aglc | apa | chicago | firm-custom
    citation_convention: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # True → override_sections REPLACES base sections. False → PATCH by
    # heading (add new, update matching, drop where `remove: true`).
    replace_sections: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_tto_tenant_type",
            "tenant_id",
            "artifact_type",
            unique=True,
        ),
    )


class FirmHouseStyleRow(Base):
    __tablename__ = "firm_house_style"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        unique=True,
        index=True,
    )
    # Defined-term preferences and drafting conventions. Free-form dict —
    # keys used by the renderer and prompt builder as house-style cues.
    # Example: {"numeric_format": "three (3) business days",
    #           "defined_term": "Contract"}
    drafting_conventions: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Per-artifact_type boilerplate text appended to type_guidance. The
    # LLM emits it as part of the document (e.g. standard disclaimer on
    # every opinion_letter). Example: {"opinion_letter": "This opinion is
    # subject to the qualifications set forth herein..."}
    boilerplate_disclaimers: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Rename-at-render-time. Section heading → display label. Example:
    # {"Risks": "Key Considerations", "Risk Factors": "Key Considerations"}
    section_label_aliases: Mapped[dict] = mapped_column(JSONB, default=dict)
    preferred_heading_depth: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
    )
    preferred_voice: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="third_person_formal",
    )
    # Admin-authored "firm favours X over Y" entries, directly curated
    # by a tenant admin and injected into system prompts. Free-form JSONB
    # list of dicts — each entry is
    # {topic: str, position: str, rationale: str | None}.
    preferred_positions: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class GdprPurgeLockRow(Base):
    """One row per in-progress GDPR purge. Upload endpoint rejects with
    423 Locked while a row exists; `lease_expires_at` is the safety valve
    for purge processes that crash without releasing (reconciler sweeps).
    """

    __tablename__ = "gdpr_purge_locks"

    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_token: Mapped[str] = mapped_column(String(36), nullable=False, default="", server_default="")
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    lease_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    started_by_user_id: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    __table_args__ = (Index("ix_gdpr_purge_locks_expires", "lease_expires_at"),)


class TenantEmbeddingBudgetRow(Base):
    """Per-firm daily token cap for Vault embedding operations.
    Scheduler resets `tokens_used_today` at UTC midnight; `reset_at_utc`
    tracks the last reset for idempotency.

    """

    __tablename__ = "tenant_embedding_budgets"

    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        primary_key=True,
    )
    tokens_used_today: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    # Default 5 M tokens/day ≈ $0.50 on text-embedding-3-small. Operators
    # bump this via SQL for heavier workloads.
    daily_cap_tokens: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5_000_000,
        server_default="5000000",
    )
    reset_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


# =============================================================================
# Connectors & Adapters
# =============================================================================


class ConnectorConfigRow(Base):
    """Configuration for a connected external data source."""

    __tablename__ = "connector_configs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id"),
        nullable=False,
        index=True,
    )
    connector_type: Mapped[str] = mapped_column(String(50), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), default="")
    # Pre-PR-F1 — single-KEK Fernet ciphertext over the credentials
    # dict. Rows with key_version IS NULL still use this shape and
    # the legacy decrypt path. PR-F1 onward writes envelope-encrypted
    # ciphertext (Fernet(DEK).encrypt(json(creds))) here, with the
    # DEK wrapped in dek_wrapped at key_version.
    credentials_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # PR-F1 — envelope encryption: per-row data encryption key
    # wrapped with the active KEK. NULL = legacy single-KEK row.
    dek_wrapped: Mapped[str | None] = mapped_column(Text, nullable=True)
    # PR-F1 — KEK version that wraps dek_wrapped. NULL = legacy row.
    # Rotation re-wraps the DEK and bumps this column without
    # touching credentials_encrypted.
    key_version: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        index=True,
    )
    sync_schedule: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_sync_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    next_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    sync_count: Mapped[int] = mapped_column(Integer, default=0)
    verification_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unverified",
        server_default="unverified",
    )
    verification_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    verification_report: Mapped[dict] = mapped_column(JSONB, default=dict)
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_connector_tenant_ws_type", "tenant_id", "workspace_id", "connector_type", unique=True),
        Index("ix_connector_active_next", "is_active", "next_sync_at"),
    )


class ConnectorSyncLogRow(Base):
    """Audit log of connector sync operations."""

    __tablename__ = "connector_sync_logs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    connector_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("connector_configs.id"),
        nullable=False,
        index=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    files_synced: Mapped[int] = mapped_column(Integer, default=0)
    files_failed: Mapped[int] = mapped_column(Integer, default=0)
    total_bytes: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    __table_args__ = (Index("ix_sync_log_connector_created", "connector_id", "created_at"),)


# =============================================================================
# Pydantic API Models
# =============================================================================


class InlineFile(BaseModel):
    """A file sent inline with the chat request (base64-encoded)."""

    filename: str = Field(..., min_length=1, max_length=500)
    content_type: str = Field(..., min_length=1)
    content_base64: str = Field(..., min_length=1)
    size_bytes: int = Field(0, ge=0)


class ProfessionalWorkSelection(BaseModel):
    """Internal selection passed from an authorized public result context.

    These identifiers are navigation context, not new Deal facts.  The
    authoritative values continue to live in the native Tabular, Analysis,
    diligence, production and evidence records.
    """

    model_config = ConfigDict(extra="forbid")

    kind: Literal[
        "tabular_cell",
        "tabular_row",
        "tabular_column",
        "analysis_input",
        "analysis_result",
        "diligence_issue",
        "deliverable_version",
        "source_evidence",
    ]
    ids: list[str] = Field(..., min_length=1, max_length=500)


class ProfessionalWorkContext(BaseModel):
    """Internal production authority resolved by the API, never user input."""

    model_config = ConfigDict(extra="forbid")

    professional_work_id: str = Field(..., min_length=1, max_length=36)
    surface: Literal["assistant", "tabular"]
    component_id: str | None = Field(None, max_length=36)
    selection: ProfessionalWorkSelection | None = None


class AssistantTabularSelection(BaseModel):
    """Optional visible selection within one Tabular result."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["tabular_cell", "tabular_row", "tabular_column"]
    ids: list[str] = Field(..., min_length=1, max_length=500)


class AssistantTabularContext(BaseModel):
    """The table currently in view; internal Work ownership is resolved."""

    model_config = ConfigDict(extra="forbid")

    tabular_id: str = Field(..., min_length=1, max_length=36)
    selection: AssistantTabularSelection | None = None


class NativeContextReference(BaseModel):
    """A lookup and revision precondition, never host-supplied authority."""

    model_config = ConfigDict(extra="forbid")
    context_id: str = Field(min_length=1, max_length=36)
    connector_id: str = Field(min_length=1, max_length=36)
    object_id: str = Field(min_length=1, max_length=1500)
    target_id: str = Field(min_length=1, max_length=255)
    expected_revision: int = Field(ge=1)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field("", max_length=100_000)
    conversation_id: str | None = None
    workspace_id: str = Field(..., min_length=1)
    collection_id: str | None = Field(default=None, max_length=36)
    stream: bool = True
    vault_file_ids: list[str] = Field(default_factory=list)
    vault_folder_ids: list[str] = Field(default_factory=list)
    inline_files: list[InlineFile] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    # Optional CRE deal context for Home conversations.
    deal_id: str | None = Field(None, max_length=36)
    # Optional focus in a Tabular result. The API resolves its internal
    # evidence/version/authority owner after authentication.
    tabular_context: AssistantTabularContext | None = None
    native_contexts: list[NativeContextReference] = Field(default_factory=list, max_length=5)

    _execution_context: ProfessionalWorkContext | None = PrivateAttr(
        default=None,
    )
    # Set only by authenticated channel admission; never accepted from API JSON.
    _email_origin: dict[str, str] | None = PrivateAttr(default=None)

    # 2026-05-11 — structured-decision choice response. Carried when
    # the user clicked an option from a ChoicePicker rendered after
    # a `choice` SSE event in the prior turn. Lets the pipeline
    # branch on (choice_id, option_id) without parsing free text.
    # See `cyrenza/pipeline/events.py::choice_event` for the
    # emit side.
    choice_response: ChoiceResponse | None = None


class ChoiceResponse(BaseModel):
    """User's pick from a ChoicePicker rendered after a `choice` SSE
    event. Mirrors the FE store's submitChoice() payload so the
    pipeline can branch on the structured pick instead of parsing
    free text.
    """

    choice_id: str
    option_id: str
    freeform_text: str | None = None


class AssistantPresentationColumnOut(BaseModel):
    """One bounded column in an Assistant collection or comparison."""

    key: str
    label: str
    align: Literal["left", "right"] | None = None


class AssistantPresentationReferenceOut(BaseModel):
    """An authoritative resource that can be opened from a result row.

    Customer-facing references identify the result itself. Internal authority
    owners never cross this boundary.
    """

    kind: Literal[
        "vault_file",
        "deal",
        "artifact",
        "firm_standard",
        "deal_precedent",
        "performance_learning",
        "tabular",
    ]
    id: str
    title: str
    href: str | None = None


class AssistantPresentationRowOut(BaseModel):
    """One bounded row in an Assistant presentation."""

    id: str | None = None
    href: str | None = None
    reference: AssistantPresentationReferenceOut | None = None
    values: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class AssistantPresentationMetricOut(BaseModel):
    """One bounded professional result, never a free-form tool payload."""

    key: str
    label: str
    value: str | int | float | bool | None
    unit: str | None = None
    value_kind: (
        Literal[
            "fact",
            "assumption",
            "calculation",
            "standard",
            "precedent",
            "interpretation",
        ]
        | None
    ) = None
    reference: AssistantPresentationReferenceOut | None = None


class AssistantPresentationAttentionOut(BaseModel):
    """One material item that the professional may need to inspect."""

    id: str | None = None
    title: str
    detail: str | None = None
    severity: Literal["information", "material", "blocking"] = "material"
    status: str | None = None
    reference: AssistantPresentationReferenceOut | None = None


class AssistantPresentationOut(BaseModel):
    """The only structured tool result admitted to the customer wire."""

    presentation_id: str | None = None
    kind: Literal[
        "collection",
        "comparison",
        "schedule",
        "analysis",
        "document",
        "resource",
        "attention",
    ]
    title: str
    summary: str | None = None
    columns: list[AssistantPresentationColumnOut] = Field(default_factory=list)
    rows: list[AssistantPresentationRowOut] = Field(default_factory=list)
    reference: AssistantPresentationReferenceOut | None = None
    metrics: list[AssistantPresentationMetricOut] = Field(default_factory=list)
    attention: list[AssistantPresentationAttentionOut] = Field(default_factory=list)
    empty_message: str | None = None


class AssistantDocumentOut(BaseModel):
    """One produced document using an authenticated local download route."""

    artifact_id: str
    title: str
    format: str
    filename: str
    download_url: str
    size_bytes: int = Field(ge=0)
    artifact_type: str | None = None
    actions: list[Literal["save_to_vault", "connect_to_deal"]] = Field(
        default_factory=list,
    )


class AssistantResultOut(BaseModel):
    """One finished result shared by live, recovered and reloaded turns."""

    result_id: str
    kind: Literal["presentation", "document"]
    presentation: AssistantPresentationOut | None = None
    document: AssistantDocumentOut | None = None

    @model_validator(mode="after")
    def validate_payload_for_kind(self):
        if self.kind == "presentation":
            if self.presentation is None or self.document is not None:
                raise ValueError("Presentation results require only presentation")
        elif self.document is None or self.presentation is not None:
            raise ValueError("Document results require only document")
        return self


class AssistantWarningOut(BaseModel):
    """One user-meaningful warning restored with an Assistant response."""

    type: str
    message: str
    severity: str = "warning"


class AssistantMessageMetadataOut(BaseModel):
    """Terminal response state; never model, tool or orchestration telemetry."""

    stop_reason: str | None = None
    partial: bool | None = None
    recoverable: bool | None = None
    error: str | None = None
    stale: bool | None = None
    stale_reason: str | None = None
    safety_warnings: list[AssistantWarningOut] = Field(default_factory=list)
    duration_ms: int | None = Field(default=None, ge=0)
    work_notes: list[str] | None = None


class AssistantCitationOut(BaseModel):
    """One bounded source reference shared by live and restored responses."""

    ordinal: int
    marker_id: str
    kind: Literal["prov", "web", "fact"]
    source_type: str
    handle: str | None = None
    page: int | None = None
    filename: str | None = None
    section_path: str | None = None
    preview: str | None = None
    url: str | None = None
    url_hash: str | None = None
    domain: str | None = None
    title: str | None = None
    accessed_date: str | None = None
    published_at: str | None = None
    trust_tier: Literal[1, 2, 3, 4] | None = None
    fact_id: str | None = None
    source_id: str | None = None
    kind_subtype: str | None = None
    orphan: bool | None = None


class ChatResponse(BaseModel):
    """Completed non-streaming Assistant turn.

    This is the collected form of the same public events emitted over SSE.
    Private tools, agents and internal production owners are never returned.
    """

    conversation_id: str
    message_id: str
    content: str
    results: list[AssistantResultOut] = Field(default_factory=list)
    citations: list[AssistantCitationOut] = Field(default_factory=list)
    user_actions: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[AssistantWarningOut] = Field(default_factory=list)
    stop_reason: str | None = None
    metadata: AssistantMessageMetadataOut | None = None
    # Set when the non-streaming pipeline ended in a fatal error (e.g. all LLM
    # providers failed / quota exhausted) and produced no content. Mirrors the
    # streaming path's `error` SSE so the sync path never silently returns an
    # empty 200. None on success.
    error: str | None = None


class AssistantStreamStateOut(BaseModel):
    """Customer-visible snapshot used when an SSE turn must be recovered."""

    stream_id: str
    conversation_id: str
    message_id: str
    status: Literal["streaming", "completed", "interrupted"]
    content: str
    results: list[AssistantResultOut]
    started_at: datetime
    updated_at: datetime
    final_committed_at: datetime | None = None
    metadata: AssistantMessageMetadataOut | None = None


class UsageInfo(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    model: str = ""


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str | None = None
    deal_id: str | None = None
    collection_id: str | None = None
    tabular_id: str | None = None
    is_pinned: bool = False
    is_archived: bool = False
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class PendingUserActionOut(BaseModel):
    """One unresolved, authenticated action required from the user.

    Conversation reloads return this record so a clarification, evidence
    request, or reserved-authority handoff cannot disappear with the SSE
    connection that first announced it.
    """

    choice_id: str
    prompt_text: str
    options: list[dict[str, Any]] = Field(default_factory=list)
    default_option_id: str | None = None
    allow_freeform: bool = False
    timeout_seconds: int | None = None
    action_kind: str
    reason: str
    required_document_kinds: list[str] = Field(default_factory=list)
    accepted_extensions: list[str] = Field(default_factory=list)
    multiple: bool = True
    target: dict[str, Any] = Field(default_factory=dict)
    message_id: str | None = None
    requested_at: datetime


class ConversationDetail(BaseModel):
    conversation_id: str
    title: str | None = None
    deal_id: str | None = None
    collection_id: str | None = None
    tabular_id: str | None = None
    is_pinned: bool = False
    is_archived: bool = False
    messages: list[MessageOut]
    pending_user_action: PendingUserActionOut | None = None
    total_messages: int = 0
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    message_id: str
    role: Literal["user", "assistant"]
    content: str
    results: list[AssistantResultOut] = Field(default_factory=list)
    attachments: dict[str, Any] | None = None
    # 2026-05-20 — first-class citations array (same shape as the
    # streaming ``citation_delta`` payload + ``message_delta.citations``).
    # Lets the FE rebuild the footnote drawer on conversation reload
    # without re-streaming. Empty list when the assistant message
    # carried no resolved markers (user / system / legacy rows).
    citations: list[AssistantCitationOut] = Field(default_factory=list)
    metadata: AssistantMessageMetadataOut | None = None
    created_at: datetime


class VaultDealLinkInfo(BaseModel):
    """One CRE relationship attached to a canonical Vault file."""

    deal_document_id: str
    deal_id: str
    deal_name: str
    deal_type: str
    property_id: str | None = None
    property_name: str | None = None
    document_kind: str
    source_party: str | None = None
    as_of_date: date | None = None
    effective_date: date | None = None
    is_primary: bool = False
    extraction_status: str
    review_status: str


class VaultProcessingIssue(BaseModel):
    """A professional-facing failure, never raw scanner/provider output."""

    code: Literal["encrypted_document", "embedded_content", "unsafe_document", "processing_failed"]
    message: str
    recovery: Literal["replace", "retry", "contact_support"]


class VaultFileInfo(BaseModel):
    file_id: str
    filename: str
    document_type: str
    size_bytes: int
    # Tranche 4: ``folder_id`` is the canonical identifier; ``folder``
    # (text path) is kept for one release as a backwards-compat field
    # that the response builder fills from the folder row's ``path``.
    # Frontends should switch to ``folder_id`` and resolve display
    # path via the folder list endpoint.
    folder_id: str | None = None
    folder: str | None = None  # deprecated: derived from folder_id's path
    is_indexed: bool = False
    # Phase 4 — explicit indexing status for the frontend.
    # Values: pending | processing | indexed | failed | unsupported
    indexing_status: str = "pending"
    security_status: str = "pending"
    security_scanned_at: datetime | None = None
    indexed_at: datetime | None = None
    error_message: str | None = None
    processing_issue: VaultProcessingIssue | None = None
    # Access control — frontend renders icons based on these
    access_level: str = "workspace"  # workspace | restricted | confidential
    allowed_users: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    entity_type: str | None = None
    entity_id: str | None = None
    deal_links: list[VaultDealLinkInfo] = Field(default_factory=list)
    created_at: datetime


class VaultFileListResponse(BaseModel):
    """Paginated response for GET /v1/vault/files."""

    files: list[VaultFileInfo]
    next_cursor: str | None = None
    has_more: bool = False


class FolderInfo(BaseModel):
    """Folder shape returned by /v1/vault/folders endpoints (Tranche 4)."""

    id: str
    name: str
    path: str  # materialised, '/' separator
    parent_id: str | None = None
    parent: str | None = None  # deprecated alias of parent_id
    workspace_id: str
    file_count: int = 0
    subfolder_count: int = 0
    owner_id: str
    access_level: str = "workspace"
    created_at: datetime | None = None


class FolderMutationResponse(BaseModel):
    id: str
    name: str
    path: str
    parent_id: str | None = None
    workspace_id: str


class VaultBreadcrumbInfo(BaseModel):
    folder_id: str
    name: str


class FolderDetailResponse(FolderInfo):
    updated_at: datetime | None = None
    breadcrumbs: list[VaultBreadcrumbInfo] = Field(default_factory=list)


class VaultFileDetailResponse(BaseModel):
    file_id: str
    filename: str
    document_type: str
    content_type: str | None = None
    size_bytes: int
    folder_id: str | None = None
    folder: str | None = None
    workspace_id: str
    owner_id: str
    status: str
    indexing_status: str
    indexed_at: datetime | None = None
    error_message: str | None = None
    security_status: str = "pending"
    processing_issue: VaultProcessingIssue | None = None
    access_level: str
    allowed_users: list[str] = Field(default_factory=list)
    version: int
    is_latest: bool
    metadata: dict[str, Any] = Field(default_factory=dict)
    entity_type: str | None = None
    entity_id: str | None = None
    created_at: datetime
    updated_at: datetime
    deal_links: list[VaultDealLinkInfo] = Field(default_factory=list)


class VaultFileMutationResponse(BaseModel):
    file_id: str
    filename: str
    folder_id: str | None = None
    folder: str | None = None
    workspace_id: str


class VaultFileAccessResponse(BaseModel):
    file_id: str
    access_level: str
    allowed_users: list[str] = Field(default_factory=list)


class VaultTrashFileResponse(BaseModel):
    file_id: str
    filename: str
    size_bytes: int
    folder_id: str | None = None
    folder: str | None = None
    deleted_at: datetime
    deleted_by: str | None = None
    purge_at: datetime


class VaultTrashFolderResponse(BaseModel):
    folder_id: str
    name: str
    path: str
    parent_id: str | None = None
    deleted_at: datetime
    deleted_by: str | None = None
    purge_at: datetime
    retained_folder_count: int = 1
    retained_file_count: int = 0


class VaultFileRestoreResponse(BaseModel):
    status: str
    message: str | None = None
    file_id: str | None = None
    folder_id: str | None = None
    restored_to_root: bool = False


class VaultFolderRestoreResponse(BaseModel):
    status: str
    message: str | None = None
    folder_id: str | None = None
    restored_folder_count: int = 0
    restored_file_count: int = 0
    restored_to_root: bool = False


class VaultReindexResponse(BaseModel):
    file_id: str
    pending_id: str
    indexing_status: str
    message: str


class VaultFileVersionResponse(BaseModel):
    file_id: str
    filename: str
    version: int
    is_latest: bool
    size_bytes: int
    created_at: datetime
    content_hash: str | None = None


class VaultUploadResponse(BaseModel):
    """Public upload result; internal object-storage paths never cross the API."""

    file_id: str
    filename: str
    document_type: str
    size_bytes: int
    folder_id: str | None = None
    folder: str | None = None
    created_at: datetime | None = None
    deal_id: str | None = None
    deal_document_id: str | None = None
    document_kind: str | None = None
    security_status: str


class VaultBulkUploadItemResponse(BaseModel):
    file_id: str
    filename: str
    document_type: str
    size_bytes: int
    status: str


class VaultBulkUploadErrorResponse(BaseModel):
    filename: str
    error: Any


class VaultBulkUploadResponse(BaseModel):
    uploaded: int
    failed: int
    results: list[VaultBulkUploadItemResponse]
    errors: list[VaultBulkUploadErrorResponse]


class VaultFolderImportItemResponse(BaseModel):
    item_id: str
    relative_path: str
    filename: str
    status: str
    size_bytes: int | None = None
    folder_id: str | None = None
    vault_file_id: str | None = None
    pending_ingestion_id: str | None = None
    error: str | None = None


class VaultFolderImportResponse(BaseModel):
    import_id: str
    workspace_id: str
    root_folder_id: str | None = None
    status: str
    total_files: int
    uploaded_files: int
    failed_files: int
    can_retry: bool
    created_at: datetime
    completed_at: datetime | None = None
    items: list[VaultFolderImportItemResponse]


class VaultSignedURLResponse(BaseModel):
    file_id: str
    signed_url: str
    token: str
    expires_at: int
    ttl_seconds: int


class FolderCreateRequest(BaseModel):
    """POST /v1/vault/folders body. Strict — no extra fields allowed."""

    model_config = ConfigDict(extra="forbid")
    workspace_id: str
    name: str
    parent_id: str | None = None


class FolderListResponse(BaseModel):
    folders: list[FolderInfo]


class FolderUpdateRequest(BaseModel):
    """PATCH /v1/vault/folders/{id} body."""

    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    parent_id: str | None = None  # explicit null moves to root


class UsageSummaryResponse(BaseModel):
    tenant_id: str
    period_start: datetime
    period_end: datetime
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    total_events: int = 0
    by_agent: dict[str, int] = Field(default_factory=dict)
    by_model: dict[str, int] = Field(default_factory=dict)
    # Cost transparency (2026-05-11) — surface the tenant's
    # monthly quota so the FE can render a usage bar with soft
    # warnings at 80% / 95%. Without these, the user only sees
    # raw tokens-used and has no way to know "how close to the
    # cap am I?". When no quota row exists, `monthly_token_limit`
    # is 0 and `usage_percent` is 0.0; FE renders an
    # "unlimited / no quota set" state.
    monthly_token_limit: int = 0
    usage_percent: float = 0.0
    # The threshold tier — drives the FE warning color + copy.
    # "ok" (<80%) | "warning" (80-95%) | "critical" (≥95%) |
    # "exceeded" (≥100%) | "no_quota" (no row).
    usage_tier: str = "no_quota"


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "4.0.0"
    agents_loaded: int = 0
    environment: str = ""


# Forward ref resolution
ConversationDetail.model_rebuild()
ChatResponse.model_rebuild()
