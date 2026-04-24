"""
Request/response Pydantic models for the API.
Database ORM models for Postgres.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)

# Use JSON (works on both Postgres and SQLite) instead of postgresql.JSONB
JSONB = JSON
from sqlalchemy.orm import Mapped, mapped_column

from cyrenza.db import Base


# =============================================================================
# Enums
# =============================================================================

class UserStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DEACTIVATED = "deactivated"


class UserRole(str, Enum):
    USER = "user"
    ADMIN = "admin"
    SUPER_ADMIN = "super_admin"


class WorkspaceRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class ConversationStatus(str, Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ArtifactFormat(str, Enum):
    DOCX = "docx"
    PDF = "pdf"
    XLSX = "xlsx"
    PPTX = "pptx"
    CSV = "csv"
    JSON = "json"
    MARKDOWN = "markdown"
    HTML = "html"
    TXT = "txt"


class DocumentType(str, Enum):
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
    enabled_industries: Mapped[list] = mapped_column(JSONB, default=list)  # ["finance", "legal"] — empty = all
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    # T-AE Phase 0 P0.5 — provider-override config for "Bring Your Own
    # VPC inference". When NULL the tenant uses the platform's shared
    # LLM providers (Anthropic / OpenAI / Google). When present, the
    # LLM call path routes through the tenant-specified endpoint first
    # before falling back to the shared chain. Unlocks federal + top-5
    # legal conversations where SaaS inference is not acceptable.
    #
    # Schema (enforced by TenantProviderOverride pydantic model in
    # cyrenza.llm.tenant_provider_override):
    #   {
    #     "provider": "azure_openai" | "anthropic_bedrock" |
    #                 "vertex_ai" | "openai" | "anthropic",
    #     "endpoint_url": "https://...",
    #     "credential_ref": "secret://tenant-{id}/llm-api-key",
    #     "model_id_map": {"claude-opus-4-6": "gpt-5.4-turbo", ...},
    #     "fallback_to_shared": true | false
    #   }
    provider_override_config: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_users_tenant_email", "tenant_id", "email", unique=True),
    )


class WorkspaceRow(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    industry: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_personal: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_workspaces_tenant_slug", "tenant_id", "slug", unique=True),
    )


class WorkspaceMemberRow(Base):
    __tablename__ = "workspace_members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), default=WorkspaceRole.VIEWER.value)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_wm_workspace_user", "workspace_id", "user_id", unique=True),
    )


class ConversationRow(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=ConversationStatus.ACTIVE.value)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_conv_tenant_workspace_user", "tenant_id", "workspace_id", "user_id"),
        Index("ix_conv_tenant_workspace_status", "tenant_id", "workspace_id", "status"),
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
    # Phase 7 vault-remediation (Tranche 1 B2): two-phase commit status.
    # `pending` = row written, storage write not yet confirmed.
    # `ready`   = blob is durable; all user-facing reads filter on this.
    # `failed`  = storage write failed; reconciler will sweep.
    # Existing rows default to `ready` so the read path stays live after the
    # migration without a manual backfill.
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ready", server_default="ready",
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
    # Values: "pending" | "processing" | "indexed" | "failed" | "unsupported"
    # `is_indexed` is kept for backwards-compat and is True iff indexing_status == "indexed".
    indexing_status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False,
    )
    indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    indexing_error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    # Tranche 4: typed FK to vault_folders. NULL = workspace root
    # (single, explicit meaning — no more ambiguity with "did the
    # folder fail to resolve?"). The legacy ``folder`` text column was
    # dropped by migration 023; every read path now uses ``folder_id``.
    folder_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("vault_folders.id", ondelete="RESTRICT"),
        nullable=True,
    )
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    # Versioning
    version: Mapped[int] = mapped_column(Integer, default=1)
    parent_file_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True)
    # Soft delete
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    deleted_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Access control
    access_level: Mapped[str] = mapped_column(
        String(20), default="workspace",
    )  # workspace | restricted | confidential
    allowed_users: Mapped[list] = mapped_column(JSONB, default=list)
    # Tranche 9 — deadline extraction. List of dicts:
    #   [{date: "2026-08-31", iso_date: "...", action: "contract
    #     termination", confidence: 0.85, source_snippet: "..."}, ...]
    # Populated by the Haiku classifier during ingestion; separately the
    # classifier creates ``agent_watchers`` rows so the user gets 14/7/1
    # day alerts.
    extracted_deadlines: Mapped[list | None] = mapped_column(
        JSONB, nullable=True,
    )
    # T-AE Phase 1 P1.1 — vertical-specific entity scoping.
    # (entity_type, entity_id) tie a file to a MATTER (legal), DEAL
    # (finance), ASSET (CRE), POLICY/CLAIM/TREATY (insurance),
    # LISTING/TRANSACTION (residential), ENGAGEMENT (consulting),
    # WORKFLOW (business), CAMPAIGN (marketing), or PROJECT
    # (engineering). NULL = unscoped (visible to any workspace
    # query). Populated at upload time per-industry; honoured by
    # apply_vault_acl (cyrenza/vault/acl.py) and the wall system
    # (P1.2, migration 067). Indexed partially via
    # ix_vault_files_tenant_entity — migration 066.
    entity_type: Mapped[str | None] = mapped_column(
        String(32), nullable=True,
    )
    entity_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True,
    )
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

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
            "tenant_id", "entity_type", "entity_id",
            postgresql_where=text("entity_type IS NOT NULL"),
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
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id"), nullable=False, index=True,
    )
    parent_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("vault_folders.id", ondelete="RESTRICT"),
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
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    deleted_by: Mapped[str | None] = mapped_column(String(36), nullable=True)

    __table_args__ = (
        Index(
            "ix_vault_folders_workspace_parent", "workspace_id", "parent_id",
        ),
        Index(
            "ix_vault_folders_workspace_path", "workspace_id", "path",
        ),
    )


class ArtifactRow(Base):
    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("conversations.id"), nullable=False, index=True)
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
        DateTime(timezone=True), nullable=True,
    )
    # Tranche 10 — reviewer (10A). Default ``not_reviewed`` so legacy
    # artifacts created before T10 keep a meaningful status.
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False,
        server_default="not_reviewed", default="not_reviewed",
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # JSONB list of issue dicts:
    #   [{severity, location, description, suggested_fix, code?}, ...]
    review_issues: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    review_retry_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0,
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
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    artifact_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("artifacts.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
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
        Integer, nullable=False, server_default="0", default=0,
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
        String(32), nullable=False,
        server_default="validation_skipped", default="validation_skipped",
    )
    # Remediation Phase 3 — source-type-specific payload.
    # * Vault rows: NULL (all the metadata they need is already in
    #   the dedicated columns above).
    # * Web rows: ``{url, title, domain, url_hash, accessed_at,
    #   published_at, snippet}``. Renderers read this to build the
    #   "Web Sources" appendix; the JSONB shape lets us evolve the
    #   payload without further migrations.
    provenance_detail: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_artifact_provenance_artifact_marker",
            "artifact_id", "marker_id",
        ),
        Index(
            "ix_artifact_provenance_resolution",
            "tenant_id", "resolution_status",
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_usage_tenant_created", "tenant_id", "created_at"),
    )


class TenantQuotaRow(Base):
    __tablename__ = "tenant_quotas"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), unique=True, nullable=False, index=True)
    monthly_token_limit: Mapped[int] = mapped_column(Integer, default=10_000_000)
    current_usage: Mapped[int] = mapped_column(Integer, default=0)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Tranche 4: per-tenant overrides for upload throughput. Defaults
    # come from cyrenza.config.Settings (upload_rate_limit_rpm,
    # vault_bulk_upload_max, upload_bytes_per_min_user). NULL means
    # "use the default"; a value here wins.
    upload_rpm_override: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    bulk_max_override: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    upload_bytes_per_min_override: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True,
    )
    # Tranche 7 additions:
    # * Per-tenant routing-guardrail thresholds. JSON blob with any
    #   subset of: fanout_soft_limit, fanout_hard_limit,
    #   loop_soft_warn, loop_hard_ceiling. Falls back to the
    #   Tranche 6 module constants when a key is missing.
    routing_thresholds: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    # * Per-tenant override for the delegate_agent hop ceiling.
    #   NULL => use settings.delegation_max_depth (default 2).
    delegation_max_depth_override: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    # Tranche 8 — firm-knowledge moat (Loop A, always on):
    #   * ``firm_knowledge_auto_index``: every finalized artifact is
    #     re-indexed into the tenant's RAG corpus tagged
    #     ``source_type='firm_generated'`` so future agents can cite it.
    #     Default ON (migration 029). Tenants can opt out via admin
    #     settings — the column stays because retention + discoverability
    #     still need a row.
    #   * ``firm_knowledge_retention_days``: TTL for firm-generated
    #     chunks. Hard-deleted from Weaviate + Postgres on expiry.
    #   * ``firm_knowledge_discoverable_by``: governs who can surface
    #     a prior artifact via rag_query. ``tenant_wide`` (anyone in
    #     the tenant), ``workspace_only`` (same workspace), or
    #     ``creator_only`` (originating user).
    firm_knowledge_auto_index: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true", default=True,
    )
    firm_knowledge_retention_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="365", default=365,
    )
    firm_knowledge_discoverable_by: Mapped[str] = mapped_column(
        String(32), nullable=False,
        server_default="tenant_wide", default="tenant_wide",
    )
    # Phase A5 — per-tenant daily LLM-spend ceiling in USD. The pre-flight
    # check raises HTTP 402 once rolling-24h spend hits this value. NULL
    # means use the global default (``settings.tenant_daily_spend_usd_default``).
    # An operator can raise or lower this per tenant via the admin
    # ``PATCH /v1/admin/tenants/{id}/spend-limit`` endpoint.
    daily_spend_usd_limit: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class TenantPromptOverrideRow(Base):
    """Per-tenant prompt override (Tranche 8 — Loop B).

    Clustering nightly edits (``cyrenza/learning/edit_clustering.py``)
    produces override candidates: "this firm prefers X over Y" or
    "this firm always includes Z". Admins approve candidates; approved
    rows are injected into matching agents' system prompts by
    :func:`cyrenza.pipeline.prompt.build_system_prompt`.

    ``agent_id_pattern``:
      * NULL / ``"*"``     — applies to every agent in the tenant.
      * ``"legal:*"``     — applies to every agent in an industry.
      * ``"legal:contract_review"`` — applies to one specific agent.

    ``status`` lifecycle: ``candidate`` → ``live`` (admin approves) OR
    ``rejected`` (admin declines) OR ``archived`` (superseded /
    invalidated). Only ``live`` rows participate in prompt assembly.

    ``pattern`` describes what the cluster observed (e.g. "edits
    replaced 'shall' with 'must' in 7 contract-review outputs"). The
    actual text to add/prepend sits in ``override_text``.
    """
    __tablename__ = "tenant_prompt_overrides"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"),
        nullable=False, index=True,
    )
    agent_id_pattern: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pattern: Mapped[str] = mapped_column(String(500), nullable=False)
    override_text: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="0.5", default=0.5,
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False,
        server_default="candidate", default="candidate",
    )
    supporting_edit_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0,
    )
    source_cluster_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    rejected_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), onupdate=func.now(), nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_tenant_prompt_overrides_tenant_status",
            "tenant_id", "status",
        ),
        Index(
            "ix_tenant_prompt_overrides_cluster",
            "source_cluster_id",
        ),
    )


class ShadowTestRow(Base):
    """A/B test wrapping a candidate set of prompt overrides (PR6).

    Created by an admin via ``POST /v1/admin/shadow-tests``. While
    ``status='active'``, every chat turn for the same
    ``(tenant_id, agent_id)`` runs the live response on the
    ``baseline_overrides`` and (background-only, never user-visible)
    re-runs on the ``candidate_overrides``. The diff between the two
    is recorded on :class:`ShadowDiffRow` and the admin reviews them
    before promoting the candidate to live or abandoning it.

    Lifecycle: ``active`` → ``promoted`` (admin accepts;
    candidate_overrides become the new live
    TenantPromptOverrideRow set) OR ``abandoned`` (admin rejects).
    """
    __tablename__ = "shadow_tests"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    # JSONB list of {"agent_id_pattern": ..., "override_text": ...} dicts
    # captured at test-creation time so the test is reproducible even
    # if live overrides change underfoot.
    baseline_overrides: Mapped[list] = mapped_column(JSONB, default=list)
    candidate_overrides: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False,
        server_default="active", default="active",
    )
    sample_size_target: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="50", default=50,
    )
    samples_recorded: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0,
    )
    created_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    ended_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    ended_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    __table_args__ = (
        Index(
            "ix_shadow_tests_tenant_agent_status",
            "tenant_id", "agent_id", "status",
        ),
    )


class TenantRoutingThresholdRow(Base):
    """Per-tenant override of routing decision thresholds (PR7).

    The router reads this row first; falls through to
    ``settings.routing_*_threshold`` when no row exists. NULL columns
    fall through individually — a tenant can override only
    ``relative_margin`` without touching the others.
    """
    __tablename__ = "tenant_routing_thresholds"

    tenant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    high_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    medium_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    noisy_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    relative_margin: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class RoutingThresholdProposalRow(Base):
    """Append-only proposal queue from the routing tuner (PR7).

    Populated by the weekly job. Admins approve / reject; approval
    writes the matching :class:`TenantRoutingThresholdRow`.
    Lifecycle: ``pending`` → ``approved`` | ``rejected``.
    """
    __tablename__ = "routing_threshold_proposals"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    # Shape: {"high_threshold": -0.02, "medium_threshold": null, ...}.
    # Only keys with non-null deltas are present; admin can edit
    # before approving.
    proposed_deltas: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Shape: {"window_days": 7, "audit_count": 1234, "metrics": {...},
    # "sample_audits": [{"stream_id": ..., "tier": ...}, ...]}.
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False,
        server_default="pending", default="pending",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    decided_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    decision_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    __table_args__ = (
        Index(
            "ix_routing_threshold_proposals_tenant_status",
            "tenant_id", "status",
        ),
    )


class ShadowDiffRow(Base):
    """One dual-emit observation under a shadow test (PR6).

    The structural diff score is a composite of:
      * Token-level Jaccard distance between baseline and candidate
        outputs (text divergence).
      * Length ratio.
      * Tool-call sequence match (Jaccard over tool ids invoked).
      * Citation presence parity.

    See :func:`cyrenza.learning.shadow_tester.compute_structural_diff`
    for the exact formula.
    """
    __tablename__ = "shadow_diffs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    shadow_test_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shadow_tests.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    baseline_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    structural_diff_score: Mapped[float] = mapped_column(Float, nullable=False)
    tool_call_diff: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        Index("ix_shadow_diffs_test_created", "shadow_test_id", "created_at"),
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
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    bytes_reserved: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bytes_committed: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True,
    )
    file_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending",
    )
    reserved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    __table_args__ = (
        Index(
            "ix_byte_ledger_user_reserved", "user_id", "reserved_at",
        ),
        Index(
            "ix_byte_ledger_tenant_reserved", "tenant_id", "reserved_at",
        ),
    )


class PiiRedactionTestFixtureRow(Base):
    """Seeded fixture set for the PII redaction end-to-end test suite
    (Tranche 7). Populated by migration 025. Tests load every row,
    feed ``raw`` through the redactor, and assert the output matches
    ``expected_redacted``.

    Schema is data — adding a new PII shape is a migration, not a
    test-file edit. Keeps the fixture catalogue part of the schema
    audit trail."""
    __tablename__ = "pii_redaction_test_fixtures"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    pii_kind: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True,
    )
    # ``raw`` is the input we feed to the redactor.
    raw: Mapped[str] = mapped_column(String(1000), nullable=False)
    # ``expected_redacted`` is what the redactor must return.
    expected_redacted: Mapped[str] = mapped_column(
        String(1000), nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )


class ToolInvocationAuditRow(Base):
    """Per-invocation record for high-risk agent tools (Tranche 6).

    Written by :mod:`cyrenza.tools.tool_audit` immediately after each
    call to ``create_artifact`` / ``vault_search`` / ``vault_fetch_file`` /
    ``vault_fetch_chunks`` / ``vault_fetch_folder`` / ``rag_query`` /
    ``batch_process`` / ``vault_analyze_folder`` / ``delegate_agent``.
    Purely observability — never referenced by business logic. The
    scheduler sweep drops rows older than 48h.

    ``input_summary`` is a small JSON blob with the tool-specific
    fields we want on replay (not the raw input). Example shapes:

    * ``create_artifact``:
      ``{"artifact_type": "talent_review", "audience": "board",
         "synthesis_used": true, "synthesis_attempts": 2,
         "final_bytes": 48392, "word_count": 3914, "outcome": "ok"}``
    * ``vault_fetch_folder``:
      ``{"folder_id": "...", "file_count": 347,
         "routing_redirected": true}``
    * ``rag_query``:
      ``{"query": "<first 120 chars>", "top_k": 10, "hits": 7}``
    """
    __tablename__ = "tool_invocation_audit"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True,
    )
    message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tool_name: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True,
    )
    input_summary: Mapped[dict] = mapped_column(JSONB, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    # "ok" | "soft_fail" | "hard_fail" | "redirected_to_batch"
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_tool_audit_conv_tool",
            "conversation_id", "tool_name",
        ),
        Index(
            "ix_tool_audit_agent_tool_created",
            "agent_id", "tool_name", "created_at",
        ),
    )


class FailureRateDailyRow(Base):
    """Per-day rollup of tool-invocation outcomes (Phase B1).

    ``tool_invocation_audit`` is bounded to 48h retention (the scheduler
    sweeps it on a 5-min cadence). To compute 7-day failure-rate
    windows, we aggregate audit rows into a per-(tenant, agent, tool,
    date) summary before they are swept.

    The rollup job (``_run_failure_rate_rollup`` in
    ``cyrenza.scheduler.runner``) upserts into this table every 60 min
    **before** the audit-sweep pass in the same tick, so no row is ever
    lost in the gap.

    One row per (tenant_id, agent_id, tool_name, date) UTC bucket —
    enforced by the unique constraint so reruns are idempotent.
    """
    __tablename__ = "failure_rate_daily"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    agent_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, index=True,
    )
    tool_name: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True,
    )
    # UTC date bucket. We use Date (not DateTime) so the unique
    # constraint works correctly across timezone conversions.
    date: Mapped[datetime] = mapped_column(
        Date, nullable=False, index=True,
    )
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ok: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    soft_fail: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hard_fail: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    redirected: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    delegation_depth_exceeded: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        server_default=func.now(), onupdate=func.now(),
    )

    __table_args__ = (
        # Idempotency guard for the rollup job. A nullable agent_id
        # means the uniqueness check treats NULL as distinct on
        # PostgreSQL; the rollup groups by COALESCE(agent_id, '') to
        # avoid duplicate "null-agent" rows.
        UniqueConstraint(
            "tenant_id", "agent_id", "tool_name", "date",
            name="uq_failure_rate_daily",
        ),
        Index(
            "ix_failure_rate_daily_tenant_date",
            "tenant_id", "date",
        ),
        Index(
            "ix_failure_rate_daily_tool_date",
            "tool_name", "date",
        ),
    )


class AgentBehaviorBaselineRow(Base):
    """Trailing-14d behavioural baseline per agent (Phase B3).

    The weekly ``_run_agent_baseline_recompute`` job rebuilds these
    rows from ``tool_invocation_audit`` + ``artifacts``. The daily
    ``_run_agent_drift_check`` reads them and compares against the
    last-24h values to raise :class:`AgentBehaviorDriftAlertRow`
    when behaviour has shifted meaningfully.

    Agents with < ``MIN_SAMPLES`` audit rows in the window are
    skipped (the baseline is unreliable and would trigger spurious
    alerts on low-volume agents).

    Signals captured:
      * tool-call distribution
      * failure rate
      * artifact success rate
      * retry rate (fraction of artifacts that needed a synthesis
        retry — i.e. ``review_retry_count > 0``). Spikes signal
        upstream synthesis or model-provider quality regression
        before the customer notices.

    Signals intentionally NOT captured here (v2 follow-up):
      * thinking-vs-visible token ratio — the pipeline emits this
        as a histogram metric (``THINKING_VISIBLE_RATIO``), but we
        don't persist samples to the DB. Adding it needs a
        ``pipeline_metric_samples`` table or an in-memory
        aggregator flushed to DB on shutdown.
      * end-to-end pipeline duration — same situation; the
        ``PIPELINE_DURATION`` histogram is only observable through
        Prometheus.
    """
    __tablename__ = "agent_behavior_baseline"

    agent_id: Mapped[str] = mapped_column(
        String(100), primary_key=True,
    )
    # Tool-call distribution: {tool_name: fraction_of_calls}. Fractions
    # sum to 1.0 over the window's audit rows for this agent.
    tool_mix_json: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict,
    )
    failure_rate_pct: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0,
    )
    artifact_success_rate_pct: Mapped[float] = mapped_column(
        Float, nullable=False, default=100.0,
    )
    # Fraction of artifacts (0-100) where review_retry_count > 0.
    # Nullable so legacy baselines pre-v2 read as "unknown" rather
    # than "0% retry" (which would suggest a false-clean baseline).
    retry_rate_pct: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    sample_size: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    window_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=14,
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False, server_default=func.now(), index=True,
    )


class AgentBehaviorDriftAlertRow(Base):
    """A single behavioural-drift signal (Phase B3).

    One row per (agent_id, metric_name) dedup window. The drift job
    reuses the most recent unacknowledged alert for a metric rather
    than creating new ones on every tick — otherwise a persistent
    regression would spam the /admin/metrics/drift view.
    """
    __tablename__ = "agent_behavior_drift_alerts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    agent_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True,
    )
    # NULL = platform-wide drift (aggregated across tenants). Scoped
    # alerts can be added in a future refinement.
    tenant_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True,
    )
    # ``tool_mix:<tool_name>`` | ``failure_rate`` | ``artifact_success_rate``
    metric_name: Mapped[str] = mapped_column(
        String(64), nullable=False,
    )
    baseline_value: Mapped[float] = mapped_column(Float, nullable=False)
    current_value: Mapped[float] = mapped_column(Float, nullable=False)
    delta_pct: Mapped[float] = mapped_column(Float, nullable=False)
    # ``warning`` | ``critical``
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False, server_default=func.now(), index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        server_default=func.now(), onupdate=func.now(),
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    acknowledged_by: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )

    __table_args__ = (
        Index(
            "ix_drift_alerts_agent_metric",
            "agent_id", "metric_name",
        ),
        Index(
            "ix_drift_alerts_unack",
            "agent_id", "metric_name", "acknowledged_at",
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
        String(16), nullable=False, default="sha256", server_default="sha256",
    )
    name: Mapped[str] = mapped_column(String(100), default="")
    scopes: Mapped[list] = mapped_column(JSONB, default=list)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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
    # Phase 4 — richer instrumentation. `last_error` stays for backwards compat
    # (short, summarised message); `last_error_detail` carries the full trace.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Phase 7 vault-remediation (Tranche 3 M7): exponential backoff.
    # Worker filters `WHERE status IN ('pending','retrying') AND
    # (next_retry_at IS NULL OR next_retry_at <= now())`.
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    retry_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        # Phase 7 vault-remediation (Tranche 3 M7): worker's ready-to-run scan.
        Index("ix_pending_ingestion_retry", "status", "next_retry_at"),
    )


class FirmKnowledgeIngestRow(Base):
    """Durable queue for firm-knowledge auto-ingest (Remediation
    Phase 6 / B10).

    Artifacts that complete synthesis are enqueued here instead of
    dispatched via ``asyncio.create_task``. The scheduler drains due
    rows on a 60s tick, calls ``cyrenza.knowledge.ingest.ingest_artifact``,
    and advances the row through ``processing`` → ``completed`` /
    ``retrying`` / ``failed``. Retries use the webhook-dispatch
    backoff (10s, 60s, 300s) up to ``max_attempts`` before the row
    lands in the DLQ (status = ``failed``).

    Payload carries everything ``ingest_artifact`` needs; no FK to
    ``artifacts`` so an artifact delete doesn't orphan an in-flight
    queue row (the ingest simply fails on the lookup and retries
    drain into the DLQ).
    """
    __tablename__ = "firm_knowledge_ingest_queue"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    artifact_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    # One of: pending | processing | completed | retrying | failed
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending",
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3",
    )
    # Next scheduled attempt. Worker filters ``WHERE status IN
    # ('pending','retrying') AND (next_retry_at IS NULL OR
    # next_retry_at <= now())`` — same shape PendingIngestionRow
    # uses so the ops mental model is uniform.
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    # Full payload hand-off to ``ingest_artifact``. Shape:
    # ``{title, content, artifact_type, audience, format, ...}``.
    # Stored as JSONB so new fields land without another migration.
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), onupdate=func.now(), nullable=False,
    )

    __table_args__ = (
        # Worker's ready-to-run scan — equivalent to PendingIngestionRow's
        # index. Partial-index-on-active-statuses is a follow-up once
        # the queue has enough historical rows to justify one.
        Index("ix_firm_knowledge_ingest_retry", "status", "next_retry_at"),
    )


class BatchRunRow(Base):
    """Tier A2 — durable record of a batch_process invocation.

    Mirrors :class:`FirmKnowledgeIngestRow`'s queue shape so the
    scheduler's existing drain pattern can recover runs whose
    producer crashed mid-pipeline. The tool itself drives the
    happy-path execution (preserving agent-call semantics — tool call
    still returns full results in one round); the scheduler's tick
    is the safety net for pod restarts + cancellations that leave a
    row stuck in ``processing``.

    The per-doc checkpoint lives in :class:`BatchExtractionRow`. On
    retry the worker reads those rows and skips already-extracted
    docs so a 95/100 crash resumes the remaining 5 instead of
    re-running all 100.

    Not FK'd to ``artifacts`` — a batch can complete without producing
    an artifact (agent passed ``generate_spreadsheet=false``), and an
    artifact delete shouldn't orphan an in-flight run.
    """
    __tablename__ = "batch_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    # Nullable — an admin-triggered batch may have no conversation
    # context (e.g. a backfill run).
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True,
    )
    # SSE stream key so a FE can subscribe to progress events
    # separately from the chat stream (Tier A2 resume endpoint).
    stream_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
        default=lambda: str(uuid.uuid4()),
    )
    # One of: pending | processing | completed | retrying | failed.
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending",
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3",
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    # Tool-call args verbatim (file_ids, instruction, flags) so the
    # worker can reconstruct the run on retry.
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Agent context captured at enqueue time — prompt + industry +
    # display name. Needed by the worker to recreate the extraction
    # framework without re-entering the agentic loop.
    agent_context: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Final ToolResult.data when status='completed', NULL otherwise.
    # Read by the status endpoint for polling-based clients.
    result_data: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), onupdate=func.now(), nullable=False,
    )

    __table_args__ = (
        Index("ix_batch_runs_retry", "status", "next_retry_at"),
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
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("vault_files.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    entity_text: Mapped[str] = mapped_column(
        String(300), nullable=False,
    )
    entity_text_display: Mapped[str] = mapped_column(
        String(300), nullable=False,
    )
    # One of: person | org | contract | matter | jurisdiction | other.
    entity_type: Mapped[str] = mapped_column(
        String(30), nullable=False, default="other",
    )
    confidence: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.7,
    )
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        # Query 1: "docs mentioning entity X" — most common path.
        Index(
            "ix_document_entity_mentions_lookup",
            "tenant_id", "entity_text",
        ),
        # Query 2: "entities in doc Y" — inverse lookup.
        Index(
            "ix_document_entity_mentions_inverse",
            "document_id", "tenant_id",
        ),
        # Dedup guard — re-ingestion shouldn't produce duplicates.
        UniqueConstraint(
            "document_id", "entity_text", "entity_type",
            name="uq_document_entity_mentions_triple",
        ),
    )


class BatchExtractionRow(Base):
    """Tier A2 — per-document checkpoint inside a ``batch_runs`` row.

    One row per (batch_run_id, file_id). Written as each extraction
    completes (success or terminal failure); on resume, the worker
    reads these rows and skips already-processed docs.

    Unique ``(batch_run_id, file_id)`` constraint makes the resume
    write idempotent — a crash between "result returned" and "row
    committed" leaves no duplicate on the retry.
    """
    __tablename__ = "batch_extractions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    batch_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("batch_runs.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    category_id: Mapped[str] = mapped_column(String(100), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    # Extracted data or NULL on terminal failure.
    extracted_data: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    confidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    risk_assessment: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    # None when schema was empty (not applicable) — see
    # DocumentResult.completeness_score contract.
    completeness_score: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    content_truncated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false",
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_time_ms: Mapped[float] = mapped_column(
        Float, default=0.0, server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        # Resume lookup: "which files have I already done for this run?"
        Index(
            "uq_batch_extractions_run_file",
            "batch_run_id", "file_id", unique=True,
        ),
    )


class CorpusRunRow(Base):
    """Tier E1 — parent row for a ``vault_analyze_corpus`` invocation.

    Mirrors :class:`BatchRunRow`'s queue shape, but corpus runs:

    * Don't auto-retry (``max_attempts = 1``) — they're too
      expensive to silently re-run on a transient error.
    * Track child ``BatchRunRow.id``s (one per cluster) on
      ``cluster_batch_run_ids`` so the drill-down tool + UI can
      navigate into per-cluster results.
    * Record corpus-specific metadata: cluster count, approved
      budget, total spend.

    Status sequence (happy path):

        pending → clustering → mapping → reducing → completed

    Terminal states: ``completed``, ``failed``, ``rejected`` (admission).
    The SSE stream on ``stream_id`` carries live phase events; this
    row is the durable source of truth for status + final payload.
    """
    __tablename__ = "corpus_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True,
    )
    # SSE key for ``/v1/batches/{stream_id}/events`` (Tier E4).
    stream_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
        default=lambda: str(uuid.uuid4()),
    )
    # One of: pending | clustering | mapping | reducing | completed | failed | rejected
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending",
    )
    # Corpus runs don't auto-retry — too expensive.
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1",
    )
    # Tool-call args verbatim (file_ids, instruction, clustering_mode).
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Agent context at dispatch time (agent_name, agent_industry,
    # agent_prompt). The scheduler-recovery path rehydrates from this.
    agent_context: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Populated after clustering.
    cluster_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
    )
    # Child ``BatchRunRow.id``s for per-cluster drill-down navigation.
    cluster_batch_run_ids: Mapped[list] = mapped_column(
        JSONB, default=list,
    )
    # Final ``CorpusResult`` serialised (plan_summary, aggregate,
    # cluster narratives, etc). Read by ``GET /v1/batches/{id}``
    # polling fallback.
    result_data: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
    )
    # Tier E5 — approved corpus budget that this run was admitted
    # against. None when no override was needed.
    budget_usd_approved: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    # Cumulative spend tracked as clusters complete. Informational
    # only — the admission gate still reads ``TenantQuotaRow`` +
    # approvals for the hard cap.
    budget_usd_spent: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), onupdate=func.now(), nullable=False,
    )

    __table_args__ = (
        # Admin + UI scans: "what's running for this tenant?"
        Index("ix_corpus_runs_status", "tenant_id", "status"),
    )


class CorpusBudgetApprovalRow(Base):
    """Tier E5 — per-run LLM-spend approval for corpus-scale batches.

    A 10K–100K document corpus run projects thousands of dollars in
    LLM spend, which the default daily-spend cap ($50/tenant) rejects
    many times over. This row is the admin's explicit "yes, this one
    corpus run may spend up to $X" that the admission gate honours
    in place of the daily cap.

    Lifecycle:

    * Admin posts ``POST /v1/admin/corpus-budgets`` with a
      tenant_id + budget_usd. Row lands ``status='active'`` with a
      7-day default expiry.
    * First ``vault_analyze_corpus`` call from that tenant consumes
      the row — admission gate flips ``status='consumed'`` and writes
      ``consumed_at``. The row can't be used twice.
    * Admin can ``DELETE`` a pending row to revoke — flips
      ``status='revoked'``.
    * After expiry, the admission path treats the row as inactive
      (no explicit status flip needed; a background sweeper handles
      eventual cleanup).

    ``corpus_run_id`` is nullable: when set, the approval matches
    exactly one run; when ``NULL``, any next corpus run from that
    tenant consumes it. Most admin flows use the nullable form because
    the corpus_run_id isn't known until the tool call lands.
    """
    __tablename__ = "corpus_budget_approvals"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    # When set, limits consumption to that specific corpus run. NULL
    # allows the next corpus run from the tenant to pick it up.
    corpus_run_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )
    budget_usd: Mapped[float] = mapped_column(Float, nullable=False)
    approved_by_user_id: Mapped[str] = mapped_column(
        String(36), nullable=False,
    )
    # One of: active | consumed | expired | revoked.
    status: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active",
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), onupdate=func.now(), nullable=False,
    )

    __table_args__ = (
        # Admission-path scan: "do I have an active approval for
        # this tenant that hasn't expired?"
        Index(
            "ix_corpus_budget_approvals_active",
            "tenant_id", "status", "expires_at",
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
    memory_type: Mapped[str] = mapped_column(String(30), default="fact")  # entity, decision, numeric_fact, preference, task_status, user_correction (T8)
    importance: Mapped[float] = mapped_column(Float, default=0.5)
    entities: Mapped[list] = mapped_column(JSONB, default=list)  # ["XYZ Corp", "John Smith"] — normalized entity names
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Tranche 8 — memory scope + provenance (Loop C).
    # * ``scope`` gates visibility across conversations / workspaces.
    #   Values: 'conversation' | 'workspace' | 'tenant'. Workspace is
    #   the default (matches the pre-T8 visibility semantics).
    # * ``trigger`` names the source that created this memory:
    #   'extraction' (automatic conversation extractor), 'user_correction'
    #   (Loop C correction detector), 'consolidation' (entity
    #   consolidation job), 'remember_tool' (agent invoked the
    #   ``remember`` tool voluntarily).
    # * ``auto_generated`` — True when written by a pipeline hook
    #   (extraction / correction_detector) vs. an explicit agent/tool
    #   action. Used by admin surfaces to sort and by ranking.
    scope: Mapped[str] = mapped_column(
        String(16), nullable=False,
        server_default="workspace", default="workspace",
    )
    trigger: Mapped[str | None] = mapped_column(String(32), nullable=True)
    auto_generated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False,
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
        String(160), nullable=True,
    )
    # T-AE Phase 1 P1.1 — vertical-specific entity scoping.
    # (entity_type, entity_id) tie a memory to a MATTER (legal), DEAL
    # (finance), ASSET (CRE), POLICY/CLAIM/TREATY (insurance),
    # LISTING/TRANSACTION (residential), ENGAGEMENT (consulting),
    # WORKFLOW (business), CAMPAIGN (marketing), or PROJECT
    # (engineering). NULL = unscoped (visible to any recall).
    # Populated per-industry via cyrenza.memory.store.store_memory.
    # Indexed partially (WHERE entity_type IS NOT NULL) via
    # ix_memories_tenant_entity — migration 066.
    entity_type: Mapped[str | None] = mapped_column(
        String(32), nullable=True,
    )
    entity_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True,
    )

    __table_args__ = (
        Index("ix_memories_tenant_user", "tenant_id", "user_id"),
        Index("ix_memories_tenant_agent", "tenant_id", "agent_id"),
        Index("ix_memories_tenant_scope", "tenant_id", "scope"),
        Index(
            "ix_memories_tenant_consultation",
            "tenant_id", "consultation_pair_key",
            postgresql_where=text("scope = 'consultation'"),
        ),
        # T-AE Phase 1 P1.1 — entity-scoped recall.
        Index(
            "ix_memories_tenant_entity",
            "tenant_id", "entity_type", "entity_id",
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
        String(32), nullable=False, server_default="analysis", default="analysis",
    )
    deadline_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="", default="")
    confidence: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="0.5", default=0.5,
    )
    caveats_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # Receiver's own marker records (PROV/WEB/FACT) captured verbatim.
    # Transitive citation surfacing in _provenance_text.py reads this to
    # promote receiver sources into the caller's artifact appendices.
    sources_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    tokens_used: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0,
    )
    duration_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0,
    )
    # completed | timeout | failed. String not enum so new states don't
    # cost a migration.
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="completed", default="completed",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        # Hot path for build_consultation_context: last N for this pair.
        Index(
            "ix_agent_consultations_tenant_pair",
            "tenant_id", "from_agent", "to_agent", "created_at",
        ),
        Index(
            "ix_agent_consultations_tenant_conversation",
            "tenant_id", "conversation_id",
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
    action: Mapped[str] = mapped_column(String(50), nullable=False)  # user.invited, role.changed, settings.updated, etc.
    resource_type: Mapped[str] = mapped_column(String(50), default="")  # user, workspace, agent, settings
    resource_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Phase 7 vault-remediation (Tranche 3 L2): immutable entries survive
    # GDPR purges (e.g. the purge itself gets logged immutably so there's
    # an auditable record of the deletion action).
    immutable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # PR5.F1 — set when the daily retention job archives a row. Live
    # rows have ``archived_at IS NULL``; rows older than the
    # retention window are deleted (or moved to activity_log_archive
    # when ``immutable=true``).
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    __table_args__ = (
        Index("ix_activity_tenant_created", "tenant_id", "created_at"),
        Index("ix_activity_tenant_action", "tenant_id", "action"),
        Index("ix_activity_log_immutable", "tenant_id", "immutable"),
        Index("ix_activity_log_archived_at", "archived_at"),
    )


class ScheduledRunRow(Base):
    __tablename__ = "scheduled_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    cron_expression: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g., "0 8 * * 1"
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentEvalRunRow(Base):
    """One scored judge run for (agent_id, prompt) at ``run_at``.

    Tranche 9 9A. Populated by the weekly eval suite. One row per
    (agent, prompt_hash, run_at) tuple. The scheduler walks these
    weekly and updates the regression_flag when the composite score
    drops ≥ X stdev below the rolling 8-week baseline.
    """
    __tablename__ = "agent_eval_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True,
    )
    agent_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True,
    )
    dataset_version: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_tags: Mapped[list] = mapped_column(JSONB, default=list)
    response_text_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    response_chars: Mapped[int] = mapped_column(Integer, default=0)
    # scores = {depth, citation_density, domain_vocab, factual, structural, ...}
    scores: Mapped[dict] = mapped_column(JSONB, default=dict)
    composite_score: Mapped[float] = mapped_column(Float, nullable=False)
    judge_model: Mapped[str] = mapped_column(String(64), nullable=False)
    # Plan-3 Item #5 — per-judge breakdown when the cross-family
    # ensemble runs. Shape: list[dict] where each entry is
    # {model_id, scores, composite, parse_issue}. NULL on rows
    # written before migration 055 (back-compat, no backfill).
    judge_models: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    agent_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    regression_flag: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False,
    )
    regression_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    # T-AE Phase 0 P0.6 — delegate_agent A/B instrumentation. Records
    # which branch produced this score: True (delegation enabled),
    # False (delegation disabled via ContextVar kill-switch), or NULL
    # (back-compat for rows written before migration 065).
    use_delegation: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True,
    )
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (
        Index("ix_agent_eval_runs_agent_run_at", "agent_id", "run_at"),
        Index("ix_agent_eval_runs_dataset", "dataset_version"),
        # PR5.F2 — composite index for tenant-scoped regression
        # detection. Without this, _compute_regression's tenant-filter
        # would force a full-table scan on every prompt's baseline
        # window.
        Index(
            "ix_agent_eval_runs_tenant_agent_prompt_run_at",
            "tenant_id", "agent_id", "prompt_hash", "run_at",
        ),
        # T-AE Phase 0 P0.6 — supports the A/B aggregation query
        # in cyrenza.eval.reports.compute_delegation_ab_delta.
        Index(
            "ix_agent_eval_runs_agent_delegation_run_at",
            "agent_id", "use_delegation", "run_at",
        ),
    )


class AgentSmokeRunRow(Base):
    """Per-prompt nightly smoke result (Phase C).

    The nightly smoke runner executes each dataset's ``smoke_test``-
    tagged prompt subset and records assertion outcomes here. One row
    per (agent, prompt_hash, run_at). Unlike :class:`AgentEvalRunRow`
    (judge-scored quality signal), this table carries boolean
    assertion flags — did the agent respond, call expected tools,
    produce the expected artifact type, resolve PROV markers.

    Separate from ``agent_eval_runs`` to keep the trend aggregation
    clean: smoke assertions aren't a quality score and shouldn't
    pollute the regression detection baseline.
    """

    __tablename__ = "agent_smoke_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True,
    )
    agent_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True,
    )
    dataset_version: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_tags: Mapped[list] = mapped_column(JSONB, default=list)
    responded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False,
    )
    tools_called_ok: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False,
    )
    artifact_type_ok: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False,
    )
    prov_resolved_ok: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False,
    )
    failure_detail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    response_chars: Mapped[int] = mapped_column(Integer, default=0)
    agent_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        Index("ix_agent_smoke_runs_agent_run_at", "agent_id", "run_at"),
    )


class ArtifactSmokeRunRow(Base):
    """One row per (artifact_type, nightly-run) — 115-type smoke (Phase C).

    The nightly artifact-type smoke runner iterates every registered
    template_spec, feeds deterministic synthetic findings into the
    renderer, and asserts: renderer didn't raise, integrity gate
    passed, reviewer parsed. One row per type per run.
    """

    __tablename__ = "artifact_smoke_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    artifact_type: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True,
    )
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    integrity_ok: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False,
    )
    reviewer_parseable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False,
    )
    measured_bytes: Mapped[int] = mapped_column(Integer, default=0)
    measured_words: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        Index("ix_artifact_smoke_runs_type_run_at", "artifact_type", "run_at"),
    )


class AgentWatcherRow(Base):
    """A subscription — "fire when condition X" (Tranche 9 9B).

    ``watcher_type`` ∈ {topic_change, document_event, deadline, market_data}.

    Composes with saved Workflows: when ``config`` carries a
    ``workflow_id``, the engine invokes that workflow on fire.
    Otherwise the firing just produces a WatcherFiringRow + notifies.
    """
    __tablename__ = "agent_watchers"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    watcher_type: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True,
    )
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    schedule_cron: Mapped[str | None] = mapped_column(String(64), nullable=True)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true", default=True,
    )
    last_fired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    last_state_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fire_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), onupdate=func.now(), nullable=False,
    )

    __table_args__ = (
        Index("ix_agent_watchers_tenant_active", "tenant_id", "active"),
        Index("ix_agent_watchers_user", "user_id"),
    )


class WatcherFiringRow(Base):
    """One audit row per watcher firing (Tranche 9 9B).

    The stream layer uses this table to power a notifications panel —
    unacked firings render as notifications; acked / dismissed slide
    off the list.
    """
    __tablename__ = "watcher_firings"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    watcher_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("agent_watchers.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="normal", default="normal",
    )
    result_payload: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False,
    )
    ack_status: Mapped[str] = mapped_column(
        String(16), nullable=False,
        server_default="unacked", default="unacked",
    )
    acked_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    acked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    fired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        Index("ix_watcher_firings_user_ack", "user_id", "ack_status"),
        Index("ix_watcher_firings_watcher_fired", "watcher_id", "fired_at"),
    )


class WebhookRow(Base):
    __tablename__ = "webhooks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    events: Mapped[list] = mapped_column(JSONB, default=list)  # ["conversation.completed", "artifact.created"]
    secret: Mapped[str] = mapped_column(String(100), nullable=False)  # HMAC signing key
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookDeliveryRow(Base):
    """Delivery log for webhook idempotency and audit trail."""
    __tablename__ = "webhook_deliveries"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    webhook_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("webhooks.id"), nullable=False, index=True,
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_webhook_delivery_hash", "webhook_id", "payload_hash"),
    )


class ArtifactTemplateRow(Base):
    """Tenant-level templates for branded artifact generation."""
    __tablename__ = "artifact_templates"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(20), nullable=False)  # docx | pdf | xlsx
    template_config: Mapped[dict] = mapped_column(JSONB, default=dict)
    # template_config: {logo_url, header_image, footer_text, font_family,
    #                   primary_color, secondary_color, margins, cover_page}
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_templates_tenant_format", "tenant_id", "format"),
    )


# DEPRECATED (Phase D5, 2026-04-16): ``ExecutionPlanRow`` +
# ``ExecutionPhaseLogRow`` below are legacy tables from the orchestration
# engine that was removed pre-production in April 2026. No runtime code
# reads them after that removal — they persist only so the workflow
# router can replay past runs. Schedule a ``DROP TABLE`` migration once
# replay is no longer needed; when the migration lands, delete these
# classes and their callers in ``cyrenza/routers/workflows.py`` and
# ``cyrenza/routers/conversations.py`` (the ``/execution-trace`` handler).
class ExecutionPlanRow(Base):
    """Persisted workflow execution plan for state tracking and audit."""
    __tablename__ = "execution_plans"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id"), nullable=False,
    )
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    request_text: Mapped[str] = mapped_column(Text, nullable=False)
    complexity_score: Mapped[float] = mapped_column(Float, nullable=False)
    phases_json: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(
        String(20), default="pending",
    )  # pending | executing | paused | completed | failed
    current_phase_id: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    __table_args__ = (
        Index("ix_plans_conversation", "conversation_id"),
    )


class ExecutionPhaseLogRow(Base):
    """Log of each phase execution for audit trail and state recovery."""
    __tablename__ = "execution_phase_logs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id"), nullable=False,
    )
    execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("execution_plans.id"), nullable=False, index=True,
    )
    phase_id: Mapped[str] = mapped_column(String(50), nullable=False)
    phase_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    output: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_calls: Mapped[list] = mapped_column(JSONB, default=list)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    # Rollback idempotency (I6): set when execute_rollback successfully
    # applies this phase's compensation action. Subsequent rollback
    # invocations skip phases where this is set, so compensation actions
    # are never applied twice.
    compensation_applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    __table_args__ = (
        Index("ix_phase_logs_execution", "execution_id"),
    )


class RoutingDecisionRow(Base):
    """
    Audit trail for every agent routing decision.

    Each row captures the inputs, the phase-by-phase reasoning, the chosen
    agent, and the top-K alternatives. Used for:
      - Post-hoc analysis of routing quality
      - Ground-truth feedback when users override on the next turn
      - Threshold calibration from production data
      - Shadow-mode comparison between v1 and v2 routers

    Retention: 90 days (configurable via settings.routing_audit_retention_days).
    Purged by the daily scheduler.

    Privacy: when `routing_audit_redact_messages=True`, `message_preview` is
    NULL. `message_hash` (full SHA256) is ALWAYS stored so we can correlate
    identical queries without exposing their content. Attachments are never
    stored.
    """
    __tablename__ = "routing_decisions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    stream_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    # HTTP-level request ID from ``X-Request-ID`` (or generated in the
    # ASGI middleware). Persisted alongside ``stream_id`` so the admin
    # debug trace can be looked up either way. Nullable so pre-migration
    # rows keep working; every row written after 031 has it populated.
    request_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    workspace_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    # Input fingerprint
    message_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    message_preview: Mapped[str | None] = mapped_column(String(255), nullable=True)
    message_length: Mapped[int] = mapped_column(Integer, default=0)

    # Decision
    selected_agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    routing_source: Mapped[str] = mapped_column(String(30), nullable=False)
    routing_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    routing_latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    confidence_tier: Mapped[str] = mapped_column(String(10), default="")

    # Context at decision time
    workspace_industry: Mapped[str | None] = mapped_column(String(50), nullable=True)
    attachment_industry_hint: Mapped[str | None] = mapped_column(String(50), nullable=True)
    routing_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Top-5 alternatives: [{"agent_id", "score", "industry"}, ...]
    candidates: Mapped[list] = mapped_column(JSONB, default=list)
    # Phase timings: {"sanitize_ms": 0.1, "embed_ms": 12.3, "llm_ms": 0, "total_ms": 15.2}
    phase_latencies_ms: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Thresholds in effect at decision time (so post-hoc analysis can replay)
    thresholds_snapshot: Mapped[dict] = mapped_column(JSONB, default=dict)

    # Feedback loop — set later if the user overrode to a different agent
    was_overridden: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_routing_tenant_created", "tenant_id", "created_at"),
        Index("ix_routing_agent_id", "selected_agent_id"),
        Index("ix_routing_source", "routing_source"),
        Index("ix_routing_stream", "stream_id"),
        Index("ix_routing_request", "request_id"),
    )


# =============================================================================
# Workflows — saved, parameterized procedures users can re-run
#
# A Workflow is a durable, named way of doing a specific piece of professional
# work the way YOU do it. It carries four pieces of institutional knowledge
# (golden examples, reference docs, house rules, output template) that make
# every run match your firm's voice.
#
# Three tables:
#   - workflows           : the top-level object (one row per saved workflow)
#   - workflow_revisions  : immutable spec snapshots (revision N → spec)
#   - workflow_runs       : per-execution audit (one row per Run click)
#
# Workflow runs reuse the existing chat pipeline: a synthetic ChatRequest is
# constructed from the workflow spec and passed to run_pipeline(). The run
# row links back to the synthetic ConversationRow + ExecutionPlanRow that the
# pipeline produces, so all conversation history, message persistence, and
# orchestration state are unchanged.
# =============================================================================


class WorkflowRow(Base):
    """
    A saved, named procedure for repeating a specific piece of professional work.

    Workspace-scoped (not tenant-wide) so practice groups can have their own
    workflows without crowding each other. Cross-workspace sharing is a future
    feature; for now, visibility is "if you can see the workspace, you see
    its workflows."

    The current spec lives on `WorkflowRevisionRow` (referenced via
    `current_revision_id`). Each spec edit creates a new revision, so the
    question "what spec produced this output?" is always answerable.
    """
    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id"), nullable=False, index=True,
    )
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False,
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    icon: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # active | archived
    status: Mapped[str] = mapped_column(String(20), default="active")

    # Pointer to the current revision's spec. Set after the first revision
    # is created (during the same transaction as workflow creation).
    current_revision_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )

    # Linkage back to the chat conversation that spawned this workflow.
    # Nullable because future authoring paths (natural language, manual
    # creation) won't have a source conversation.
    source_conversation_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )

    # Denormalized counters — kept up to date by the run endpoint so
    # listing workflows can sort by recency without joining workflow_runs.
    run_count: Mapped[int] = mapped_column(Integer, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_workflows_workspace", "workspace_id"),
        Index("ix_workflows_tenant_status", "tenant_id", "status"),
        Index("ix_workflows_workspace_last_run", "workspace_id", "last_run_at"),
    )


class WorkflowRevisionRow(Base):
    """
    Immutable snapshot of a workflow's spec at a point in time.

    Editing a workflow's spec creates a new revision; old revisions remain.
    Each `WorkflowRunRow` references the specific revision that produced it,
    so post-hoc analysis can answer "what spec generated this output?" even
    if the workflow has been edited since.

    The `spec` JSONB column carries everything that affects execution:
      - intent (the user message template)
      - agent_id (the pinned agent)
      - execution_phases (frozen orchestration phase list, if applicable)
      - input_shape (default vault files / folder refs from source)
      - golden_examples (few-shot pairs of past good outputs)
      - reference_document_ids (vault files always consulted on every run)
      - house_rules (markdown injected into system prompt)
      - output_template_id (artifact template bound to this workflow)

    The exact schema is validated by a Pydantic model at write time so
    bad shapes can't land in the database.
    """
    __tablename__ = "workflow_revisions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    workflow_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workflows.id"), nullable=False, index=True,
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False,
    )
    change_note: Mapped[str] = mapped_column(String(500), default="")

    # The full spec — see WorkflowSpec Pydantic model below for the shape
    spec: Mapped[dict] = mapped_column(JSONB, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_wf_revisions_workflow", "workflow_id"),
        Index(
            "ix_wf_revisions_workflow_number",
            "workflow_id",
            "revision_number",
            unique=True,
        ),
    )


class WorkflowRunRow(Base):
    """
    Per-execution audit row for a workflow run.

    Every Run click creates one of these. It links back to:
      - the synthetic conversation the run produced (conversation_id)
      - the orchestration plan if orchestration ran (execution_id)
      - the specific revision that produced the run (revision_id)
      - the final assistant message (output_message_id)

    Why a separate table instead of just adding workflow_id to ConversationRow?
    Three reasons:
      1. A run can fail BEFORE creating a conversation (invalid inputs,
         quota exceeded). That failure needs to be recorded somewhere.
      2. Run-specific metadata (input_params as the user provided them,
         not as they landed in the message) doesn't belong on the conversation.
      3. Clean separation — ConversationRow stays a general-purpose model;
         workflows get their own audit trail without polluting it.
    """
    __tablename__ = "workflow_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    workflow_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workflows.id"), nullable=False, index=True,
    )
    revision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workflow_revisions.id"), nullable=False,
    )

    triggered_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False,
    )
    # manual (Slice 7 will add: scheduled, webhook)
    trigger_type: Mapped[str] = mapped_column(String(20), default="manual")

    # queued | running | completed | failed | cancelled
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)

    # Linkage to the standard persistence layer
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )
    execution_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    output_message_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )

    # What the user passed on THIS run (after merging with workflow defaults).
    # Stored as the resolved input set so audit can answer "what did this run
    # actually receive" without re-reading the original request.
    input_params: Mapped[dict] = mapped_column(JSONB, default=dict)

    # Cost accounting + error message
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_wf_runs_workflow_created", "workflow_id", "created_at"),
        Index("ix_wf_runs_tenant_status", "tenant_id", "status"),
    )


class WorkflowOutputEditRow(Base):
    """
    Captures when a user edits the content of an assistant message that
    came from a workflow run. No learning logic — just data capture for
    Slice 4 (edit-as-feedback).

    Full content is NOT stored here. The original lives in MessageRow.content
    (before the edit), and the edit endpoint updates MessageRow.content with
    the new text. This row captures THAT it happened and summary statistics.
    """
    __tablename__ = "workflow_output_edits"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    workflow_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workflows.id"), nullable=False,
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workflow_runs.id"), nullable=False,
    )
    message_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("messages.id"), nullable=False,
    )
    edited_by: Mapped[str] = mapped_column(String(36), nullable=False)
    original_length: Mapped[int] = mapped_column(Integer, default=0)
    edited_length: Mapped[int] = mapped_column(Integer, default=0)
    diff_summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_wf_edits_workflow", "workflow_id"),
        Index("ix_wf_edits_run", "run_id"),
    )


# =============================================================================
# Per-tenant feature flags
#
# Lets ops flip any feature flag for a single tenant (or a subset of that
# tenant's agents) without touching the global default. Lookup is:
#
#   tenant row present + enabled=False → False
#   tenant row present + enabled=True + scoped_agent_ids empty → True
#   tenant row present + enabled=True + agent_id in scoped_agent_ids → True
#   no tenant row                    → fall back to settings.<flag_name>
#
# Cache lives in cyrenza.config.tenant_flags; admin endpoints invalidate on
# every write.
# =============================================================================


class TenantFeatureFlagRow(Base):
    __tablename__ = "tenant_feature_flags"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    flag_name: Mapped[str] = mapped_column(String(100), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    scoped_agent_ids: Mapped[list] = mapped_column(JSONB, default=list)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_tff_tenant_flag",
            "tenant_id", "flag_name",
            unique=True,
        ),
    )


# =============================================================================
# Phase 7 Stage 4 — Per-Tenant Template Overrides + Firm House Style
#
# TenantTemplateOverrideRow: structural override of the base template for a
# specific artifact_type. Each row either REPLACES the base section list
# (replace_sections=True) or PATCHES it by heading (replace_sections=False —
# add / update / drop sections).
#
# FirmHouseStyleRow: tenant-wide style overlay — section-label aliases,
# boilerplate disclaimers, drafting conventions. One row per tenant.
#
# Both tables are cache-backed with 60s TTL in
# cyrenza.tools.artifact_synthesis.template_resolver — admin endpoints
# invalidate on write.
# =============================================================================


class TenantTrustOverrideRow(Base):
    """Per-tenant override of the industry-default trust tier for a
    domain (T11.P4 / migration 042).

    The industry-default ``TRUST_MAP`` in
    ``cyrenza.tools._backends._trust`` is the curated baseline — it
    covers ~50 high-signal domains across the eight Cyrenza
    verticals. Individual tenants will occasionally need to tweak
    the defaults: a legal firm that has in-house lit counsel might
    promote ``law360.com`` to tier 1 for their agents; a finance
    firm that distrusts retail-trade media might demote
    ``marketwatch.com`` to tier 3.

    This row is the override table. The resolver in ``web_search``
    reads it first, falls back to the industry map, then to the
    shared baseline. No admin UI ships this phase (D4) — the table
    exists so agents' trust-tier rendering can start drawing from
    it as soon as an operator writes rows via direct SQL or a
    follow-up admin endpoint.

    Key: (tenant_id, domain). A tenant can override many domains.
    Domain stored lowercase eTLD+1; callers normalise before insert.
    """
    __tablename__ = "tenant_trust_overrides"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    # 1 = primary, 2 = secondary, 3 = unclassified, 4 = untrusted.
    # Stored as INT rather than an enum so the TRUST_MAP integer
    # constants and this column compare cleanly.
    tier: Mapped[int] = mapped_column(Integer, nullable=False)
    set_by_user_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), onupdate=func.now(), nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_tenant_trust_override_tenant_domain",
            "tenant_id", "domain",
            unique=True,
        ),
    )


class ArtifactReviewRollupRow(Base):
    """Weekly per-(tenant, reviewer) rollup of artifact review
    outcomes (T12.P6 shadow-start / migration 043).

    One row per (tenant_id, reviewer_model, window_start). The
    scheduler writes these rows nightly; an 8-week rolling baseline
    drives the reviewer drift alert. Alerts are suppressed during
    the 8-week warmup after T12.P2 lands — the baseline needs to
    stabilise against the new V2 gate before 2σ thresholds mean
    anything.

    Structure:
      * ``total_reviews`` = passed + failed + not_reviewed.
      * ``failure_class_distribution`` is a JSONB dict keyed by
        issue ``code`` (e.g. ``prov_marker_orphan_rendered``)
        counting occurrences in the window. Sparse — only codes
        that fired at least once appear. The eight-week drift
        comparison picks up both a pass-rate shift AND a
        failure-class composition shift.
    """
    __tablename__ = "artifact_review_rollups"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    reviewer_model: Mapped[str] = mapped_column(
        String(64), nullable=False,
    )
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    window_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    total_reviews: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    passed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    failed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    not_reviewed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    blocking_issues: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    major_issues: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    minor_issues: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    failure_class_distribution: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_artifact_review_rollup_tenant_reviewer_window",
            "tenant_id", "reviewer_model", "window_start",
            unique=True,
        ),
    )


class BenchmarkRunRow(Base):
    """Capability 2 — one public benchmark run outcome.

    Scheduled monthly: for each (vertical, rival) pair the benchmark
    runner fires the curated prompt set through ``run_head_to_head``
    and persists the aggregate + per-prompt outcomes here. The public
    ``GET /benchmarks/{vertical}`` endpoint reads these rows; admin
    endpoints can drill into ``outcomes`` for "why did we lose on
    prompt Y" triage.

    One row per (vertical, rival_provider, rival_model, run_at). The
    table is NOT tenant-scoped — benchmark data is a global product
    surface, not per-firm. Kept out of ``_TENANT_SCOPED_TABLES`` in
    ``cyrenza/security/rls.py``.
    """
    __tablename__ = "benchmark_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    vertical: Mapped[str] = mapped_column(String(64), nullable=False)
    rival_provider: Mapped[str] = mapped_column(String(32), nullable=False)
    rival_model: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    total_prompts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cyrenza_wins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rival_wins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ties: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cyrenza_mean_composite: Mapped[float] = mapped_column(Float, nullable=False)
    rival_mean_composite: Mapped[float] = mapped_column(Float, nullable=False)
    # {"depth": 0.42, "citation_density": -0.10, ...} — mean Cyrenza minus rival per dim.
    mean_dimension_deltas: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}",
    )
    # [{prompt, cyrenza_composite, rival_composite, winner, deltas}, ...].
    outcomes: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]",
    )
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_benchmark_runs_vertical_run_at",
            "vertical", "run_at",
        ),
    )


class TenantLearningEffectivenessRow(Base):
    """Capability 2 — weekly per-(tenant, agent) learning effectiveness
    rollup (migration 058).

    Answers the question: "is this tenant's agent getting better week
    over week?" The edit-clustering → refinement → shadow → promote
    pipeline that ships live on Cyrenza is supposed to make agents
    compound for each firm that uses them; until this row exists, the
    effect is invisible and we can't prove the loop works.

    One row per (tenant_id, agent_id, week_start). The scheduled
    rollup job computes each cell from three live sources:

      * ``reviewer_pass_rate`` — ArtifactRow.review_status='passed' as
        a fraction of reviewed artifacts for the (tenant, agent) in
        the window. Measures "does the reviewer bless the output?"
      * ``avg_quality_score`` — mean of ArtifactRow.quality_score in
        the window. Measures synthesis-pipeline composite quality.
      * ``artifact_edit_rate`` — WorkflowOutputEditRow count divided
        by the total artifact count for the (tenant, agent) in the
        window. Measures "did users rewrite what the agent produced?"
      * ``avg_eval_composite`` — mean of AgentEvalRunRow.composite_score
        for this agent in the window (global, not per-tenant — eval
        prompts are shared). Null if no evals ran in the window.

    Each metric has a ``_delta`` that is the (current - prior week)
    value, or NULL when there's no prior-week row. Deltas surface
    the "getting better?" question in a single number admins can see
    trend on an 8-week chart.

    The job is idempotent on ``(tenant_id, agent_id, window_start)``
    so re-running for a past week overwrites rather than duplicates.
    """
    __tablename__ = "tenant_learning_effectiveness"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    window_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )

    # Volume context (denominators for the rates below).
    artifact_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    reviewed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    edited_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    eval_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )

    # Core rates / means. NULLable when denominator is zero.
    reviewer_pass_rate: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    artifact_edit_rate: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    avg_quality_score: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    avg_eval_composite: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )

    # Deltas vs. prior week. NULL for the first-ever week OR when the
    # prior-week denominator was zero.
    reviewer_pass_rate_delta: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    artifact_edit_rate_delta: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    avg_quality_score_delta: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )
    avg_eval_composite_delta: Mapped[float | None] = mapped_column(
        Float, nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_tenant_learning_effectiveness_unique",
            "tenant_id", "agent_id", "window_start",
            unique=True,
        ),
    )


class WallRow(Base):
    """Ethical-wall / Chinese-wall row (T-AE Phase 1 P1.2).

    A wall is a conflict barrier between two groups of entities
    (matters / deals / policies / etc.) and their associated users
    within the same tenant. Users on SIDE A cannot see content
    scoped to SIDE B's entities, and vice versa.

    The two-sided model keeps the common legal / finance use cases
    compact:

      * Legal — Matter Alpha vs. Matter Helios (adversarial or same
        counterparty on opposite sides). entity_type="matter".
      * Finance — a live M&A deal vs. research coverage of the same
        issuer. entity_type="deal" (MNPI-driven Chinese wall).

    A user on NEITHER side receives no wall-derived restriction from
    this row. Multiple walls may apply to a tenant simultaneously;
    the resolver unions the exclusions across every active wall a
    user is on.

    The ``active`` column lets compliance toggle walls without
    losing the audit trail.
    """

    __tablename__ = "walls"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Entity type the wall operates on (matter, deal, asset, etc. —
    # see cyrenza.memory.entities for the canonical vocabulary).
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # User IDs on each side of the wall.
    side_a_user_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]",
    )
    # Entity IDs that belong to side A. Users on side A may see
    # these; users on side B may NOT.
    side_a_entity_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]",
    )
    side_b_user_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]",
    )
    side_b_entity_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]",
    )
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true", default=True,
    )
    created_by: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(), onupdate=func.now(), nullable=False,
    )

    __table_args__ = (
        Index("ix_walls_tenant_active", "tenant_id", "active"),
        Index("ix_walls_tenant_entity_type", "tenant_id", "entity_type"),
    )


class TenantTemplateOverrideRow(Base):
    __tablename__ = "tenant_template_overrides"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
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
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_tto_tenant_type",
            "tenant_id", "artifact_type",
            unique=True,
        ),
    )


class FirmHouseStyleRow(Base):
    __tablename__ = "firm_house_style"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"),
        nullable=False, unique=True, index=True,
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
        Integer, nullable=False, default=3,
    )
    preferred_voice: Mapped[str] = mapped_column(
        String(40), nullable=False, default="third_person_formal",
    )
    # Capability 3 (migration 061) — admin-authored "firm favours X
    # over Y" entries. Distinct from the LLM-synthesised POVs in
    # :class:`FirmKnowledgePOVRow`: those are generated + reviewed;
    # these are directly curated by a tenant admin and injected into
    # system prompts. Free-form JSONB list of dicts — each entry is
    # {topic: str, position: str, rationale: str | None}.
    preferred_positions: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]",
    )
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )


class FirmKnowledgePOVRow(Base):
    """Capability 3 — synthesised "firm POV" rows (migration 060).

    The audit surfaced that Cyrenza's firm_knowledge stack was
    retrieval-only: every artifact is auto-ingested into a tenant
    RAG index with a 1.25× relevance boost, but there is no
    SYNTHESIS layer that produces "here is what this firm currently
    believes about topic X". A firm's institutional memory should
    compound; a search index on its own doesn't.

    Each row is the firm's current stance on one topic inside one
    industry. Rows are:

      * Generated weekly by :mod:`cyrenza.knowledge.pov_synthesis`
        for every (tenant, industry) pair with ≥10 ingestable
        artifacts in a rolling 90-day window.
      * Approved individually by a tenant admin before they become
        retrieval-eligible. Unapproved POVs live in the table with
        ``approved_at IS NULL`` and are invisible to prompt assembly.
      * Superseded rather than overwritten when a fresh synthesis
        produces a new stance on the same topic — prior rows keep
        ``pov_text`` intact for the audit trail; ``superseded_at``
        marks them non-current.

    One "live" row per (tenant_id, industry, topic) at any moment;
    that invariant is enforced by the partial-unique index on the
    table (where superseded_at IS NULL AND approved_at IS NOT NULL).

    ``supporting_artifact_ids`` is the JSONB array of ArtifactRow
    ids the synthesis cited. A POV must cite ≥3 artifacts for the
    synthesis layer to persist it; the admin review screen surfaces
    this evidence chain so approvals are defensible.
    """
    __tablename__ = "firm_knowledge_pov"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"),
        nullable=False, index=True,
    )
    # One of the 8 production industries: legal, finance, insurance,
    # commercial_real_estate, residential_real_estate, consulting,
    # marketing, business.
    industry: Mapped[str] = mapped_column(String(64), nullable=False)
    # Per-industry topic taxonomy. Example (finance):
    #   "lbo_financing_climate", "credit_spreads", "leverage_tolerance".
    # The synthesis module emits a closed set per industry so topics
    # don't splinter across synonymous labels.
    topic: Mapped[str] = mapped_column(String(128), nullable=False)
    pov_text: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_artifact_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]",
    )
    # Synthesis-time confidence (0..1). Computed from the number +
    # quality + edit signal of supporting artifacts. Surfaced in the
    # admin review UI; not part of retrieval ranking.
    confidence: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default="0.0",
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    # Approval gate. ``approved_at IS NULL`` ⇒ draft — retrieval hides it.
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    approved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Supersede chain: when a fresh synthesis replaces this POV, set
    # superseded_at and the new row points back via supersedes_id.
    superseded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    supersedes_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Optional admin note attached at approval/rejection time.
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index(
            "ix_firm_knowledge_pov_tenant_industry_topic",
            "tenant_id", "industry", "topic",
        ),
        Index(
            "ix_firm_knowledge_pov_approved",
            "tenant_id", "industry", "approved_at",
        ),
    )


class DailyBriefPreferencesRow(Base):
    """Capability 5 — per-user daily-brief preferences (migration 062).

    One row per (tenant_id, user_id) — created lazily the first time
    the composer runs for a user. Default state is "opted in, email
    only, materiality floor 2 items". Explicit ``unsubscribed_at``
    beats every other flag — a one-click unsubscribe takes the user
    out of the sweep immediately.

    Smart-suppression counters live here too. When five consecutive
    briefs go unopened, the composer flips ``snoozed_until`` to
    ``now + 7 days`` so we don't spam a disengaged user. The user
    can re-engage earlier by opening any brief in the FE — the
    endpoint resets the counter.
    """
    __tablename__ = "daily_brief_preferences"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False,
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true", default=True,
    )
    # Delivery channels the user has opted into. List of strings:
    # ``"email"`` | ``"slack"`` | ``"inapp"``. Defaults to email only.
    # "inapp" is always available in the FE regardless of this list —
    # the flag gates PUSH delivery, not READ access.
    channels: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default='["email"]',
    )
    # Materiality floor — brief is SKIPPED if fewer than this many
    # material items surfaced in the window. Default 2 so a truly
    # quiet day stays quiet.
    materiality_floor: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="2", default=2,
    )
    # Smart suppression.
    consecutive_unopened: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0,
    )
    snoozed_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    # One-click unsubscribe — hard off, independent of ``enabled``.
    # We keep the row around so we can detect repeat subscribers and
    # avoid re-mailing the same person who explicitly opted out.
    unsubscribed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_daily_brief_prefs_unique",
            "tenant_id", "user_id",
            unique=True,
        ),
    )


class DailyBriefRow(Base):
    """Capability 5 — one daily-brief delivery record.

    Produced by the scheduled composer, one per (user, day). Absence
    of a row for a given date means the user was either snoozed, had
    no material content to brief on, or the composer hit an error —
    all three are logged separately and the row stays absent rather
    than polluting the per-user feed with empty shells.

    Items JSONB shape:
        [
          {"kind": "watcher_firing", "title": "...", "summary": "...",
           "source_id": "<watcher_id>", "delta": "new"|"changed",
           "citation": "[WEB:...]" | "[CAPIQ:...]" | null},
          ...
        ]
    """
    __tablename__ = "daily_briefs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False,
    )
    workspace_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
    )
    # 3–5 items after materiality gating.
    items: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]",
    )
    # Composer's one-line summary ("Today: 3 new 10-Q filings, 1
    # covenant-threshold breach"). Sits above the item list in the
    # rendered email and at the top of the in-app feed.
    headline: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Per-channel delivery state. One dict key per channel attempted,
    # values one of "pending" | "sent" | "failed:<reason>". Absence
    # of a key means the channel wasn't attempted (not in the user's
    # channels list).
    delivery_status: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}",
    )
    # Opened-signal — first channel-read timestamp. Used for the
    # consecutive-unopened suppression counter on the prefs row.
    opened_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    opened_via: Mapped[str | None] = mapped_column(String(16), nullable=True)

    __table_args__ = (
        Index(
            "ix_daily_briefs_tenant_user_generated",
            "tenant_id", "user_id", "generated_at",
        ),
    )


# =============================================================================
# Phase 7 Vault Remediation (Tranche 1 B4 + Tranche 2 H9)
# =============================================================================


class GdprPurgeLockRow(Base):
    """One row per in-progress GDPR purge. Upload endpoint rejects with
    423 Locked while a row exists; `lease_expires_at` is the safety valve
    for purge processes that crash without releasing (reconciler sweeps).
    """
    __tablename__ = "gdpr_purge_locks"

    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    lease_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    started_by_user_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    __table_args__ = (
        Index("ix_gdpr_purge_locks_expires", "lease_expires_at"),
    )


class TenantEmbeddingBudgetRow(Base):
    """Per-tenant daily token cap for embedding operations (Tranche 2 H9).
    Scheduler resets `tokens_used_today` at UTC midnight; `reset_at_utc`
    tracks the last reset for idempotency.

    Migration 063 adds two fields in support of the observe-to-enforce
    transition:

      * ``enforcement_enabled`` — per-tenant opt-in. Lets ops flip a
        design-partner ahead of the global flag, or leave a heavy user
        in observe-only after the global flip. Defaults to NULL, which
        defers to the global ``vault_embedding_budget_enforced`` flag.
      * ``would_have_rejected_count`` — shadow-mode counter. Ticks every
        time a batch WOULD have been rejected, regardless of whether
        enforcement is on. Gives ops a real number to answer "is this
        tenant at the cap?" without waiting for enforcement to fire.
    """
    __tablename__ = "tenant_embedding_budgets"

    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), primary_key=True,
    )
    tokens_used_today: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    # Default 5 M tokens/day ≈ $0.50 on text-embedding-3-small. Operators
    # bump this via SQL for heavier workloads.
    daily_cap_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5_000_000, server_default="5000000",
    )
    reset_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    # NULL = fall back to global ``vault_embedding_budget_enforced`` setting.
    # True / False = explicit per-tenant override.
    enforcement_enabled: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True,
    )
    # Shadow-mode rejection counter. Incremented on every over-cap
    # request regardless of whether enforcement is on, so ops can
    # see a running "would have blocked" tally in the dashboard
    # before taking the enforcement plunge.
    would_have_rejected_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )


# =============================================================================
# Connectors & Adapters
# =============================================================================


class ConnectorConfigRow(Base):
    """Configuration for a connected external data source."""
    __tablename__ = "connector_configs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id"), nullable=False, index=True,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id"), nullable=False, index=True,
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
        Integer, nullable=True, index=True,
    )
    sync_schedule: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    last_sync_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    next_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    sync_count: Mapped[int] = mapped_column(Integer, default=0)
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_connector_tenant_ws_type", "tenant_id", "workspace_id", "connector_type", unique=True),
        Index("ix_connector_active_next", "is_active", "next_sync_at"),
    )


class ConnectorSyncLogRow(Base):
    """Audit log of connector sync operations."""
    __tablename__ = "connector_sync_logs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connector_configs.id"), nullable=False, index=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    files_synced: Mapped[int] = mapped_column(Integer, default=0)
    files_failed: Mapped[int] = mapped_column(Integer, default=0)
    total_bytes: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_sync_log_connector_created", "connector_id", "created_at"),
    )


# =============================================================================
# Pydantic API Models
# =============================================================================

class InlineFile(BaseModel):
    """A file sent inline with the chat request (base64-encoded)."""
    filename: str = Field(..., min_length=1, max_length=500)
    content_type: str = Field(..., min_length=1)
    content_base64: str = Field(..., min_length=1)
    size_bytes: int = Field(0, ge=0)


# ---------------------------------------------------------------------------
# Workflows — Pydantic models
# ---------------------------------------------------------------------------


class GoldenExample(BaseModel):
    """One few-shot example: a (user input, assistant output) pair.
    Embedded in the LLM messages list as a synthetic prior turn."""
    input: str = Field(..., min_length=1, max_length=50_000)
    output: str = Field(..., min_length=1, max_length=200_000)


class WorkflowInputShape(BaseModel):
    """Default inputs the workflow expects on each run.

    The user can override `vault_file_ids`, `vault_folder_ids`, and
    `inline_files` per run; defaults from this shape are used when
    the run request omits them. `context_keys` are field names from
    `ChatRequest.context` that the workflow expects to receive.
    """
    vault_file_ids: list[str] = Field(default_factory=list)
    vault_folder_ids: list[str] = Field(default_factory=list)
    inline_files_meta: list[dict[str, Any]] = Field(default_factory=list)
    context_keys: list[str] = Field(default_factory=list)


class WorkflowSpec(BaseModel):
    """The full spec for a workflow revision — validated at write time.

    All four knowledge slots (golden_examples, reference_document_ids,
    house_rules, output_template_id) are optional. A freshly saved
    workflow has only `golden_examples[0]` populated from the source
    conversation; users fill in the others over time.
    """
    # Core execution
    intent: str = Field("", max_length=100_000)
    agent_id: str = Field(..., min_length=1)
    model_override: str | None = None

    # Orchestration (frozen from source run if it used orchestration)
    execution_phases: list[dict[str, Any]] | None = None
    complexity_score: float | None = None

    # Default inputs
    input_shape: WorkflowInputShape = Field(default_factory=WorkflowInputShape)

    # Knowledge slots
    golden_examples: list[GoldenExample] = Field(default_factory=list, max_length=20)
    reference_document_ids: list[str] = Field(default_factory=list, max_length=50)
    house_rules: str = Field("", max_length=10_000)
    output_template_id: str | None = None


class WorkflowContext(BaseModel):
    """Knowledge slot payload carried into run_pipeline when a request
    is invoked via a saved workflow.

    Built by the workflow run endpoint from the workflow's current revision.
    Threaded through the chat pipeline so build_system_prompt,
    build_few_shot_messages, and create_artifact can honor the workflow's
    knowledge slots without each touchpoint loading state from the database.
    """
    workflow_id: str
    revision_id: str
    golden_examples: list[GoldenExample] = Field(default_factory=list)
    reference_document_ids: list[str] = Field(default_factory=list)
    house_rules: str = ""
    output_template_id: str | None = None


class ChatRequest(BaseModel):
    message: str = Field("", max_length=100_000)
    conversation_id: str | None = None
    agent_id: str | None = None
    workspace_id: str = Field(..., min_length=1)
    model: str | None = None
    stream: bool = True
    thinking: bool | None = None  # None = use agent default, True/False = override
    thinking_budget: int | None = None  # Max thinking tokens (Anthropic: budget_tokens)
    vault_file_ids: list[str] = Field(default_factory=list)
    vault_folder_ids: list[str] = Field(default_factory=list)
    inline_files: list[InlineFile] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    # Bypass the conversation continuation lock and re-route this turn based
    # on the current message. Used when the user explicitly wants to switch
    # agents mid-conversation (e.g., "actually, review this contract instead").
    # Without this flag, follow-up messages in an existing conversation
    # always stick to the conversation's original agent.
    override_routing: bool = False
    # Workflow context (set when this request was constructed by the
    # workflow run endpoint from a saved workflow). Carries the four
    # knowledge slots — golden examples, reference docs, house rules,
    # output template — that build_system_prompt, build_few_shot_messages,
    # and create_artifact honor on every run. Always None for normal
    # chat requests; never None when invoked via /v1/workflows/{id}/run.
    workflow_context: WorkflowContext | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    agent_id: str
    content: str
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    artifact: ArtifactInfo | None = None
    usage: UsageInfo | None = None


class ArtifactInfo(BaseModel):
    artifact_id: str
    title: str
    format: ArtifactFormat
    size_bytes: int
    download_url: str
    preview_url: str | None = None


class UsageInfo(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    model: str = ""


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str | None = None
    agent_id: str | None = None
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class ArtifactOut(BaseModel):
    artifact_id: str
    message_id: str | None = None
    title: str
    format: str
    size_bytes: int = 0
    download_url: str | None = None
    created_at: datetime


class ConversationDetail(BaseModel):
    conversation_id: str
    title: str | None = None
    agent_id: str | None = None
    model: str | None = None
    messages: list[MessageOut]
    artifacts: list[ArtifactOut] = Field(default_factory=list)
    total_messages: int = 0
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    message_id: str
    role: MessageRole
    content: str
    agent_id: str | None = None
    model: str | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    thinking_content: str | None = None
    thinking_tokens: int = 0
    attachments: dict[str, Any] | None = None
    # Custom message metadata. Frontend echoes specific keys verbatim:
    # orchestration_state, provider_switch, approval_history, citations,
    # safety_warnings, token_breakdown, stop_reason, partial, recoverable,
    # error, reasoning, reasoning_label, reasoning_tokens, reasoning_type,
    # segments, tool_calls[i].full_size_bytes
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AgentInfo(BaseModel):
    agent_id: str
    name: str
    description: str
    industry: str
    archetype: str
    tools: list[str]
    status: str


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
    indexed_at: datetime | None = None
    error_message: str | None = None
    # Access control — frontend renders icons based on these
    access_level: str = "workspace"  # workspace | restricted | confidential
    allowed_users: list[str] = Field(default_factory=list)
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
    workspace_id: str
    file_count: int = 0
    subfolder_count: int = 0
    owner_id: str
    access_level: str = "workspace"
    created_at: datetime | None = None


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


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "4.0.0"
    agents_loaded: int = 0
    environment: str = ""


# Forward ref resolution
ConversationDetail.model_rebuild()
ChatResponse.model_rebuild()
