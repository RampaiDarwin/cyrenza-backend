BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 001

CREATE TABLE tenants (
    id VARCHAR(36) NOT NULL,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL,
    plan VARCHAR(50) NOT NULL,
    is_active BOOLEAN NOT NULL,
    auth0_org_id VARCHAR(255),
    settings JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (slug),
    UNIQUE (auth0_org_id)
);

CREATE TABLE upload_byte_ledger (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    bytes_reserved BIGINT NOT NULL,
    bytes_committed BIGINT,
    file_id VARCHAR(36),
    status VARCHAR(16) NOT NULL,
    reserved_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    settled_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id)
);

CREATE INDEX ix_upload_byte_ledger_tenant_id ON upload_byte_ledger (tenant_id);

CREATE INDEX ix_byte_ledger_user_reserved ON upload_byte_ledger (user_id, reserved_at);

CREATE INDEX ix_byte_ledger_tenant_reserved ON upload_byte_ledger (tenant_id, reserved_at);

CREATE INDEX ix_upload_byte_ledger_user_id ON upload_byte_ledger (user_id);

CREATE TABLE tool_invocation_audit (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    conversation_id VARCHAR(36),
    message_id VARCHAR(36),
    agent_id VARCHAR(100),
    tool_name VARCHAR(64) NOT NULL,
    input_summary JSON NOT NULL,
    duration_ms INTEGER NOT NULL,
    outcome VARCHAR(20) NOT NULL,
    error VARCHAR(2000),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id)
);

CREATE INDEX ix_tool_audit_agent_tool_created ON tool_invocation_audit (agent_id, tool_name, created_at);

CREATE INDEX ix_tool_audit_conv_tool ON tool_invocation_audit (conversation_id, tool_name);

CREATE INDEX ix_tool_invocation_audit_conversation_id ON tool_invocation_audit (conversation_id);

CREATE INDEX ix_tool_invocation_audit_tenant_id ON tool_invocation_audit (tenant_id);

CREATE INDEX ix_tool_invocation_audit_tool_name ON tool_invocation_audit (tool_name);

CREATE TABLE api_keys (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    key_prefix VARCHAR(20) NOT NULL,
    key_hash VARCHAR(128) NOT NULL,
    key_hash_algo VARCHAR(16) DEFAULT 'sha256' NOT NULL,
    name VARCHAR(100) NOT NULL,
    scopes JSON NOT NULL,
    last_used_at TIMESTAMP WITH TIME ZONE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    revoked_by_user_id VARCHAR(36),
    rotated_from_key_id VARCHAR(36),
    replaced_by_key_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (key_hash),
    FOREIGN KEY(rotated_from_key_id) REFERENCES api_keys (id) ON DELETE SET NULL,
    FOREIGN KEY(replaced_by_key_id) REFERENCES api_keys (id) ON DELETE SET NULL
);

CREATE INDEX ix_api_keys_key_prefix ON api_keys (key_prefix);

CREATE INDEX ix_api_keys_tenant_id ON api_keys (tenant_id);

CREATE TABLE pending_ingestions (
    id VARCHAR(36) NOT NULL,
    file_id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    storage_path VARCHAR(1000) NOT NULL,
    filename VARCHAR(500) NOT NULL,
    document_type VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL,
    attempts INTEGER NOT NULL,
    max_attempts INTEGER NOT NULL,
    last_error TEXT,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    last_error_detail TEXT,
    next_retry_at TIMESTAMP WITH TIME ZONE,
    retry_count INTEGER DEFAULT '0' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id)
);

CREATE INDEX ix_pending_ingestions_file_id ON pending_ingestions (file_id);

CREATE INDEX ix_pending_ingestion_retry ON pending_ingestions (status, next_retry_at);

CREATE TABLE firm_knowledge_ingest_queue (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    artifact_id VARCHAR(36) NOT NULL,
    status VARCHAR(20) DEFAULT 'pending' NOT NULL,
    attempts INTEGER DEFAULT '0' NOT NULL,
    max_attempts INTEGER DEFAULT '3' NOT NULL,
    next_retry_at TIMESTAMP WITH TIME ZONE,
    payload JSON NOT NULL,
    last_error TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id)
);

CREATE INDEX ix_firm_knowledge_ingest_retry ON firm_knowledge_ingest_queue (status, next_retry_at);

CREATE INDEX ix_firm_knowledge_ingest_queue_tenant_id ON firm_knowledge_ingest_queue (tenant_id);

CREATE INDEX ix_firm_knowledge_ingest_queue_artifact_id ON firm_knowledge_ingest_queue (artifact_id);

CREATE TABLE users (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    email VARCHAR(255) NOT NULL,
    username VARCHAR(100),
    password_hash VARCHAR(255),
    external_id VARCHAR(255),
    identity_provider VARCHAR(50),
    status VARCHAR(20) NOT NULL,
    role VARCHAR(20) NOT NULL,
    profile JSON NOT NULL,
    preferences JSON NOT NULL,
    email_verified BOOLEAN NOT NULL,
    last_login_at TIMESTAMP WITH TIME ZONE,
    deletion_requested_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE UNIQUE INDEX ix_users_identity_provider_external_id ON users (identity_provider, external_id);

CREATE UNIQUE INDEX ix_users_email ON users (lower(email));

CREATE INDEX ix_users_tenant_id ON users (tenant_id);

CREATE TABLE usage_events (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36),
    event_type VARCHAR(50) NOT NULL,
    user_id VARCHAR(36),
    agent_id VARCHAR(100),
    conversation_id VARCHAR(36),
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    total_tokens INTEGER NOT NULL,
    model_id VARCHAR(100),
    cost_usd FLOAT NOT NULL,
    metadata JSON NOT NULL,
    idempotency_key VARCHAR(100),
    source VARCHAR(20),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    UNIQUE (idempotency_key)
);

CREATE INDEX ix_usage_tenant_created ON usage_events (tenant_id, created_at);

CREATE INDEX ix_usage_tenant_source_created ON usage_events (tenant_id, source, created_at);

CREATE INDEX ix_usage_events_tenant_id ON usage_events (tenant_id);

CREATE TABLE tenant_quotas (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    monthly_token_limit INTEGER NOT NULL,
    current_usage INTEGER NOT NULL,
    period_start TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    period_end TIMESTAMP WITH TIME ZONE,
    upload_rpm_override INTEGER,
    bulk_max_override INTEGER,
    upload_bytes_per_min_override BIGINT,
    firm_knowledge_auto_index BOOLEAN DEFAULT 'false' NOT NULL,
    firm_knowledge_retention_days INTEGER DEFAULT '365' NOT NULL,
    firm_knowledge_discoverable_by VARCHAR(32) DEFAULT 'workspace_only' NOT NULL,
    daily_spend_usd_limit FLOAT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE UNIQUE INDEX ix_tenant_quotas_tenant_id ON tenant_quotas (tenant_id);

CREATE TABLE folder_classifications (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    folder_id VARCHAR(36) NOT NULL,
    firm_knowledge_class VARCHAR(32) NOT NULL,
    provenance_source VARCHAR(32),
    created_by VARCHAR(36) NOT NULL,
    note VARCHAR(500),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE UNIQUE INDEX ux_folder_classifications_tenant_folder ON folder_classifications (tenant_id, folder_id);

CREATE INDEX ix_folder_classifications_tenant_id ON folder_classifications (tenant_id);

CREATE TABLE agent_consultations (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    conversation_id VARCHAR(36),
    message_id VARCHAR(36),
    user_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36),
    from_agent VARCHAR(100) NOT NULL,
    to_agent VARCHAR(100) NOT NULL,
    sub_question TEXT NOT NULL,
    context_summary TEXT,
    expected_answer_shape VARCHAR(32) DEFAULT 'analysis' NOT NULL,
    deadline_seconds INTEGER,
    answer_text TEXT DEFAULT '' NOT NULL,
    confidence FLOAT DEFAULT '0.5' NOT NULL,
    caveats_json JSON,
    sources_json JSON,
    tokens_used INTEGER DEFAULT '0' NOT NULL,
    duration_ms INTEGER DEFAULT '0' NOT NULL,
    status VARCHAR(16) DEFAULT 'completed' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_agent_consultations_tenant_pair ON agent_consultations (tenant_id, from_agent, to_agent, created_at);

CREATE INDEX ix_agent_consultations_tenant_conversation ON agent_consultations (tenant_id, conversation_id);

CREATE INDEX ix_agent_consultations_conversation_id ON agent_consultations (conversation_id);

CREATE INDEX ix_agent_consultations_tenant_id ON agent_consultations (tenant_id);

CREATE TABLE activity_log (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    actor_id VARCHAR(36) NOT NULL,
    actor_email VARCHAR(255) NOT NULL,
    action VARCHAR(50) NOT NULL,
    resource_type VARCHAR(50) NOT NULL,
    resource_id VARCHAR(36),
    details JSON NOT NULL,
    immutable BOOLEAN NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    archived_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_activity_log_tenant_id ON activity_log (tenant_id);

CREATE INDEX ix_activity_tenant_created ON activity_log (tenant_id, created_at);

CREATE INDEX ix_activity_tenant_action ON activity_log (tenant_id, action);

CREATE INDEX ix_activity_log_immutable ON activity_log (tenant_id, immutable);

CREATE INDEX ix_activity_log_archived_at ON activity_log (archived_at);

CREATE TABLE security_audit_events (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    actor_id VARCHAR(255) NOT NULL,
    actor_email VARCHAR(255) NOT NULL,
    principal_type VARCHAR(32) NOT NULL,
    credential_id VARCHAR(36),
    event_type VARCHAR(80) NOT NULL,
    resource_type VARCHAR(50) NOT NULL,
    resource_id VARCHAR(36),
    request_id VARCHAR(64),
    details JSON NOT NULL,
    previous_hash VARCHAR(64) NOT NULL,
    event_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    UNIQUE (event_hash)
);

CREATE INDEX ix_security_audit_credential ON security_audit_events (credential_id, created_at);

CREATE INDEX ix_security_audit_event_type ON security_audit_events (tenant_id, event_type);

CREATE INDEX ix_security_audit_tenant_created ON security_audit_events (tenant_id, created_at);

CREATE INDEX ix_security_audit_events_tenant_id ON security_audit_events (tenant_id);

CREATE TABLE artifact_templates (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    name VARCHAR(255) NOT NULL,
    format VARCHAR(20) NOT NULL,
    template_config JSON NOT NULL,
    created_by VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_templates_tenant_format ON artifact_templates (tenant_id, format);

CREATE INDEX ix_artifact_templates_tenant_id ON artifact_templates (tenant_id);

CREATE TABLE routing_decisions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    stream_id VARCHAR(36) NOT NULL,
    request_id VARCHAR(36),
    user_id VARCHAR(36),
    workspace_id VARCHAR(36),
    conversation_id VARCHAR(36),
    message_hash VARCHAR(64) NOT NULL,
    message_preview VARCHAR(255),
    message_length INTEGER NOT NULL,
    selected_agent_id VARCHAR(100) NOT NULL,
    routing_source VARCHAR(30) NOT NULL,
    routing_confidence FLOAT NOT NULL,
    routing_latency_ms FLOAT NOT NULL,
    confidence_tier VARCHAR(10) NOT NULL,
    routing_version VARCHAR(64),
    candidates JSON NOT NULL,
    phase_latencies_ms JSON NOT NULL,
    thresholds_snapshot JSON NOT NULL,
    was_overridden BOOLEAN NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_routing_tenant_created ON routing_decisions (tenant_id, created_at);

CREATE INDEX ix_routing_agent_id ON routing_decisions (selected_agent_id);

CREATE INDEX ix_routing_source ON routing_decisions (routing_source);

CREATE INDEX ix_routing_stream ON routing_decisions (stream_id);

CREATE INDEX ix_routing_request ON routing_decisions (request_id);

CREATE INDEX ix_routing_decisions_tenant_id ON routing_decisions (tenant_id);

CREATE INDEX ix_routing_decisions_stream_id ON routing_decisions (stream_id);

CREATE TABLE tenant_trust_overrides (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    domain VARCHAR(255) NOT NULL,
    tier INTEGER NOT NULL,
    set_by_user_id VARCHAR(36),
    note TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_tenant_trust_overrides_tenant_id ON tenant_trust_overrides (tenant_id);

CREATE UNIQUE INDEX ix_tenant_trust_override_tenant_domain ON tenant_trust_overrides (tenant_id, domain);

CREATE TABLE walls (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    name VARCHAR(255) NOT NULL,
    entity_type VARCHAR(32) DEFAULT 'deal' NOT NULL,
    side_a_user_ids JSON DEFAULT '[]' NOT NULL,
    side_a_entity_ids JSON DEFAULT '[]' NOT NULL,
    side_b_user_ids JSON DEFAULT '[]' NOT NULL,
    side_b_entity_ids JSON DEFAULT '[]' NOT NULL,
    active BOOLEAN DEFAULT 'true' NOT NULL,
    created_by VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_walls_tenant_entity_type ON walls (tenant_id, entity_type);

CREATE INDEX ix_walls_tenant_active ON walls (tenant_id, active);

CREATE TABLE streaming_message_snapshots (
    stream_id VARCHAR(64) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    conversation_id VARCHAR(36) NOT NULL,
    message_id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    agent_id VARCHAR(100),
    model VARCHAR(100),
    content TEXT DEFAULT '' NOT NULL,
    tool_calls JSON,
    thinking_content TEXT,
    status VARCHAR(20) DEFAULT 'streaming' NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    final_committed_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (stream_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_streaming_message_snapshots_tenant_id ON streaming_message_snapshots (tenant_id);

CREATE INDEX ix_streaming_msg_snap_tenant ON streaming_message_snapshots (tenant_id);

CREATE INDEX ix_streaming_msg_snap_conv ON streaming_message_snapshots (conversation_id);

CREATE INDEX ix_streaming_msg_snap_status_updated ON streaming_message_snapshots (status, updated_at);

CREATE TABLE tenant_template_overrides (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    artifact_type VARCHAR(64) NOT NULL,
    override_sections JSON,
    override_type_guidance TEXT,
    override_domain_guidance TEXT,
    citation_convention VARCHAR(40),
    replace_sections BOOLEAN NOT NULL,
    enabled BOOLEAN NOT NULL,
    updated_by VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_tenant_template_overrides_tenant_id ON tenant_template_overrides (tenant_id);

CREATE UNIQUE INDEX ix_tto_tenant_type ON tenant_template_overrides (tenant_id, artifact_type);

CREATE TABLE firm_house_style (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    drafting_conventions JSON NOT NULL,
    boilerplate_disclaimers JSON NOT NULL,
    section_label_aliases JSON NOT NULL,
    preferred_heading_depth INTEGER NOT NULL,
    preferred_voice VARCHAR(40) NOT NULL,
    preferred_positions JSON DEFAULT '[]' NOT NULL,
    updated_by VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE UNIQUE INDEX ix_firm_house_style_tenant_id ON firm_house_style (tenant_id);

CREATE TABLE gdpr_purge_locks (
    user_id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    lease_expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    started_by_user_id VARCHAR(36),
    reason VARCHAR(200),
    PRIMARY KEY (user_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_gdpr_purge_locks_expires ON gdpr_purge_locks (lease_expires_at);

CREATE INDEX ix_gdpr_purge_locks_tenant_id ON gdpr_purge_locks (tenant_id);

CREATE TABLE tenant_embedding_budgets (
    tenant_id VARCHAR(36) NOT NULL,
    tokens_used_today INTEGER DEFAULT '0' NOT NULL,
    daily_cap_tokens INTEGER DEFAULT '5000000' NOT NULL,
    reset_at_utc TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (tenant_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE TABLE workspaces (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL,
    description TEXT,
    owner_id VARCHAR(36) NOT NULL,
    is_personal BOOLEAN NOT NULL,
    is_active BOOLEAN NOT NULL,
    settings JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(owner_id) REFERENCES users (id)
);

CREATE INDEX ix_workspaces_tenant_id ON workspaces (tenant_id);

CREATE UNIQUE INDEX ix_workspaces_tenant_slug ON workspaces (tenant_id, slug);

CREATE UNIQUE INDEX ix_workspaces_personal_owner ON workspaces (tenant_id, owner_id) WHERE is_personal;

CREATE TABLE memories (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    agent_id VARCHAR(100),
    workspace_id VARCHAR(36) NOT NULL,
    content TEXT NOT NULL,
    memory_type VARCHAR(30) NOT NULL,
    importance FLOAT NOT NULL,
    entities JSON NOT NULL,
    conversation_id VARCHAR(36),
    expires_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    scope VARCHAR(16) DEFAULT 'conversation' NOT NULL,
    trigger VARCHAR(32),
    auto_generated BOOLEAN DEFAULT 'false' NOT NULL,
    consultation_id VARCHAR(36),
    consultation_pair_key VARCHAR(160),
    entity_type VARCHAR(32),
    entity_id VARCHAR(128),
    PRIMARY KEY (id),
    CONSTRAINT ck_memories_private_conversation_scope CHECK (scope = 'conversation'),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_memories_tenant_id ON memories (tenant_id);

CREATE INDEX ix_memories_tenant_entity ON memories (tenant_id, entity_type, entity_id) WHERE entity_type IS NOT NULL;

CREATE INDEX ix_memories_tenant_scope ON memories (tenant_id, scope);

CREATE INDEX ix_memories_tenant_consultation ON memories (tenant_id, consultation_pair_key) WHERE scope = 'consultation';

CREATE INDEX ix_memories_tenant_agent ON memories (tenant_id, agent_id);

CREATE INDEX ix_memories_tenant_user ON memories (tenant_id, user_id);

CREATE TABLE invitations (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    email VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL,
    invited_by VARCHAR(36) NOT NULL,
    token VARCHAR(100) NOT NULL,
    provider_invitation_id VARCHAR(100),
    workspace_assignments JSON DEFAULT '[]' NOT NULL,
    status VARCHAR(20) NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    accepted_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(invited_by) REFERENCES users (id),
    UNIQUE (token)
);

CREATE INDEX ix_invitations_tenant_email ON invitations (tenant_id, email);

CREATE UNIQUE INDEX ix_invitations_token ON invitations (token);

CREATE INDEX ix_invitations_tenant_id ON invitations (tenant_id);

CREATE TABLE workspace_members (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    role VARCHAR(20) NOT NULL,
    joined_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE UNIQUE INDEX ix_wm_tenant_workspace_user ON workspace_members (tenant_id, workspace_id, user_id);

CREATE INDEX ix_workspace_members_tenant_id ON workspace_members (tenant_id);

CREATE INDEX ix_workspace_members_workspace_id ON workspace_members (workspace_id);

CREATE INDEX ix_workspace_members_user_id ON workspace_members (user_id);

CREATE TABLE properties (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_code VARCHAR(80),
    name VARCHAR(255) NOT NULL,
    asset_class VARCHAR(40) NOT NULL,
    status VARCHAR(24) DEFAULT 'active' NOT NULL,
    address_line_1 VARCHAR(255),
    address_line_2 VARCHAR(255),
    city VARCHAR(120),
    region VARCHAR(120),
    postal_code VARCHAR(32),
    country_code VARCHAR(2),
    gross_leasable_area NUMERIC(18, 4),
    area_unit VARCHAR(8),
    currency VARCHAR(3) DEFAULT 'XXX' NOT NULL,
    metadata JSON NOT NULL,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_property_workspace_code UNIQUE (tenant_id, workspace_id, property_code),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_properties_tenant_asset_class ON properties (tenant_id, asset_class);

CREATE INDEX ix_properties_workspace_status ON properties (workspace_id, status);

CREATE TABLE firm_document_mappings (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    name VARCHAR(160) NOT NULL,
    version INTEGER DEFAULT '1' NOT NULL,
    status VARCHAR(24) DEFAULT 'draft' NOT NULL,
    document_kind VARCHAR(48) NOT NULL,
    table_name VARCHAR(64) NOT NULL,
    deal_type VARCHAR(48),
    asset_class VARCHAR(48),
    match_headers JSON NOT NULL,
    field_mapping JSON NOT NULL,
    notes TEXT,
    created_by_user_id VARCHAR(36) NOT NULL,
    activated_by_user_id VARCHAR(36),
    activated_at TIMESTAMP WITH TIME ZONE,
    retired_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_firm_document_mapping_version UNIQUE (workspace_id, name, version),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY(activated_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_firm_document_mappings_lookup ON firm_document_mappings (workspace_id, document_kind, table_name, status);

CREATE TABLE firm_tabular_templates (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    name VARCHAR(255) NOT NULL,
    purpose TEXT,
    row_subject_type VARCHAR(32) NOT NULL,
    instructions TEXT,
    source_strategy VARCHAR(32) DEFAULT 'selected' NOT NULL,
    column_definitions JSON NOT NULL,
    version INTEGER DEFAULT '1' NOT NULL,
    is_active BOOLEAN DEFAULT 'true' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_firm_tabular_template_version UNIQUE (workspace_id, name, version),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(created_by_user_id) REFERENCES users (id)
);

CREATE INDEX ix_firm_tabular_templates_workspace_active ON firm_tabular_templates (workspace_id, is_active);

CREATE TABLE production_role_cost_rates (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    role_name VARCHAR(80) NOT NULL,
    hourly_cost NUMERIC(18, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    effective_from DATE NOT NULL,
    effective_to DATE,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_prod_role_cost_effective UNIQUE (workspace_id, role_name, effective_from),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_prod_role_cost_workspace ON production_role_cost_rates (workspace_id, role_name);

CREATE TABLE firm_policy_sets (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    status VARCHAR(24) DEFAULT 'active' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_firm_policy_set_name UNIQUE (workspace_id, name),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_firm_policy_sets_workspace_status ON firm_policy_sets (workspace_id, status);

CREATE TABLE vault_folders (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    parent_id VARCHAR(36),
    name VARCHAR(500) NOT NULL,
    path VARCHAR(2000) NOT NULL,
    owner_id VARCHAR(36) NOT NULL,
    access_level VARCHAR(20) NOT NULL,
    allowed_users JSON NOT NULL,
    entity_type VARCHAR(32),
    entity_id VARCHAR(128),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE,
    deleted_by VARCHAR(36),
    PRIMARY KEY (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(parent_id) REFERENCES vault_folders (id) ON DELETE RESTRICT
);

CREATE INDEX ix_vault_folders_tenant_id ON vault_folders (tenant_id);

CREATE UNIQUE INDEX ux_vault_folders_workspace_entity ON vault_folders (workspace_id, entity_type, entity_id) WHERE entity_type IS NOT NULL AND entity_id IS NOT NULL AND deleted_at IS NULL;

CREATE INDEX ix_vault_folders_workspace_id ON vault_folders (workspace_id);

CREATE INDEX ix_vault_folders_workspace_parent ON vault_folders (workspace_id, parent_id);

CREATE INDEX ix_vault_folders_workspace_path ON vault_folders (workspace_id, path);

CREATE TABLE connector_configs (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    connector_type VARCHAR(50) NOT NULL,
    display_name VARCHAR(200) NOT NULL,
    credentials_encrypted TEXT,
    dek_wrapped TEXT,
    key_version INTEGER,
    sync_schedule VARCHAR(100),
    last_sync_at TIMESTAMP WITH TIME ZONE,
    last_sync_status VARCHAR(20),
    next_sync_at TIMESTAMP WITH TIME ZONE,
    sync_count INTEGER NOT NULL,
    verification_status VARCHAR(24) DEFAULT 'unverified' NOT NULL,
    verification_checked_at TIMESTAMP WITH TIME ZONE,
    verification_report JSON NOT NULL,
    config JSON NOT NULL,
    is_active BOOLEAN NOT NULL,
    created_by VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(created_by) REFERENCES users (id)
);

CREATE INDEX ix_connector_active_next ON connector_configs (is_active, next_sync_at);

CREATE INDEX ix_connector_configs_workspace_id ON connector_configs (workspace_id);

CREATE INDEX ix_connector_configs_key_version ON connector_configs (key_version);

CREATE INDEX ix_connector_configs_tenant_id ON connector_configs (tenant_id);

CREATE UNIQUE INDEX ix_connector_tenant_ws_type ON connector_configs (tenant_id, workspace_id, connector_type);

CREATE TABLE leases (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36),
    lease_code VARCHAR(80),
    tenant_name VARCHAR(255) NOT NULL,
    premises VARCHAR(255),
    status VARCHAR(24) DEFAULT 'active' NOT NULL,
    metadata JSON NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_lease_workspace_code UNIQUE (workspace_id, lease_code),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_leases_workspace_status ON leases (workspace_id, status);

CREATE INDEX ix_leases_property_tenant ON leases (property_id, tenant_name);

CREATE TABLE deals (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36),
    deal_code VARCHAR(80),
    name VARCHAR(255) NOT NULL,
    deal_type VARCHAR(32) NOT NULL,
    subject_label VARCHAR(255),
    stage VARCHAR(32) DEFAULT 'intake' NOT NULL,
    status VARCHAR(24) DEFAULT 'active' NOT NULL,
    currency VARCHAR(3) DEFAULT 'XXX' NOT NULL,
    headline_amount_type VARCHAR(48),
    headline_amount NUMERIC(24, 6),
    target_price NUMERIC(24, 6),
    as_of_date DATE,
    target_close_date DATE,
    assigned_user_id VARCHAR(36),
    metadata JSON NOT NULL,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_workspace_code UNIQUE (tenant_id, workspace_id, deal_code),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE RESTRICT,
    FOREIGN KEY(assigned_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deals_property_status ON deals (property_id, status);

CREATE INDEX ix_deals_workspace_stage ON deals (workspace_id, stage);

CREATE INDEX ix_deals_tenant_updated ON deals (tenant_id, updated_at);

CREATE TABLE firm_policy_versions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    policy_set_id VARCHAR(36) NOT NULL,
    version INTEGER NOT NULL,
    status VARCHAR(24) DEFAULT 'draft' NOT NULL,
    scope JSON NOT NULL,
    effective_from TIMESTAMP WITH TIME ZONE,
    effective_to TIMESTAMP WITH TIME ZONE,
    change_summary TEXT,
    created_by_user_id VARCHAR(36) NOT NULL,
    activated_by_user_id VARCHAR(36),
    activated_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_firm_policy_version UNIQUE (policy_set_id, version),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(policy_set_id) REFERENCES firm_policy_sets (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY(activated_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_firm_policy_versions_active ON firm_policy_versions (workspace_id, status, effective_from);

CREATE TABLE property_covenant_definitions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    name VARCHAR(255) NOT NULL,
    covenant_type VARCHAR(40) NOT NULL,
    metric_path VARCHAR(255) NOT NULL,
    operator VARCHAR(8) NOT NULL,
    threshold NUMERIC(24, 8) NOT NULL,
    unit VARCHAR(24),
    effective_from DATE NOT NULL,
    effective_to DATE,
    cure_terms JSON NOT NULL,
    source_links JSON NOT NULL,
    status VARCHAR(24) DEFAULT 'active' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_property_covenants_effective ON property_covenant_definitions (property_id, effective_from, effective_to);

CREATE TABLE property_asset_events (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    event_type VARCHAR(48) NOT NULL,
    effective_date DATE NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT NOT NULL,
    economic_impact JSON NOT NULL,
    source_links JSON NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_property_asset_events_timeline ON property_asset_events (property_id, effective_date);

CREATE TABLE vault_files (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    filename VARCHAR(500) NOT NULL,
    document_type VARCHAR(20) NOT NULL,
    size_bytes INTEGER NOT NULL,
    storage_path VARCHAR(1000) NOT NULL,
    content_hash VARCHAR(64),
    status VARCHAR(16) DEFAULT 'ready' NOT NULL,
    security_status VARCHAR(20) DEFAULT 'pending' NOT NULL,
    security_scan_engine VARCHAR(64),
    security_scan_error VARCHAR(1000),
    security_scanned_at TIMESTAMP WITH TIME ZONE,
    content_type VARCHAR(128),
    storage_backend VARCHAR(16),
    page_count INTEGER,
    chunk_count INTEGER NOT NULL,
    is_indexed BOOLEAN NOT NULL,
    indexing_status VARCHAR(20) NOT NULL,
    indexed_at TIMESTAMP WITH TIME ZONE,
    indexing_error VARCHAR(1000),
    owner_id VARCHAR(36) NOT NULL,
    folder_id VARCHAR(36),
    metadata JSON NOT NULL,
    version INTEGER NOT NULL,
    parent_file_id VARCHAR(36),
    is_latest BOOLEAN NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE,
    deleted_by VARCHAR(36),
    access_level VARCHAR(20) NOT NULL,
    allowed_users JSON NOT NULL,
    extracted_deadlines JSON,
    entity_type VARCHAR(32),
    entity_id VARCHAR(128),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(owner_id) REFERENCES users (id),
    FOREIGN KEY(folder_id) REFERENCES vault_folders (id) ON DELETE RESTRICT
);

CREATE INDEX ix_vault_files_tenant_workspace ON vault_files (tenant_id, workspace_id);

CREATE INDEX ix_vault_files_status_created ON vault_files (status, created_at);

CREATE INDEX ix_vault_files_workspace_id ON vault_files (workspace_id);

CREATE INDEX ix_vault_files_tenant_id ON vault_files (tenant_id);

CREATE INDEX ix_vault_files_tenant_entity ON vault_files (tenant_id, entity_type, entity_id) WHERE entity_type IS NOT NULL;

CREATE TABLE vault_folder_imports (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    root_folder_id VARCHAR(36),
    idempotency_key VARCHAR(160) NOT NULL,
    manifest_hash VARCHAR(64) NOT NULL,
    source_label VARCHAR(500),
    status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    total_files INTEGER NOT NULL,
    uploaded_files INTEGER DEFAULT '0' NOT NULL,
    failed_files INTEGER DEFAULT '0' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    error TEXT,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_vault_folder_import_idempotency UNIQUE (workspace_id, created_by_user_id, idempotency_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(root_folder_id) REFERENCES vault_folders (id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_vault_folder_imports_workspace_status ON vault_folder_imports (workspace_id, status, updated_at);

CREATE TABLE connector_sync_logs (
    id VARCHAR(36) NOT NULL,
    connector_id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    status VARCHAR(20) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE,
    duration_ms FLOAT NOT NULL,
    files_synced INTEGER NOT NULL,
    files_failed INTEGER NOT NULL,
    total_bytes INTEGER NOT NULL,
    error TEXT,
    metadata JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(connector_id) REFERENCES connector_configs (id)
);

CREATE INDEX ix_connector_sync_logs_tenant_id ON connector_sync_logs (tenant_id);

CREATE INDEX ix_connector_sync_logs_connector_id ON connector_sync_logs (connector_id);

CREATE INDEX ix_sync_log_connector_created ON connector_sync_logs (connector_id, created_at);

CREATE TABLE deal_origins (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    channel VARCHAR(64) NOT NULL,
    relationship VARCHAR(255),
    reference TEXT,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_origin_deal UNIQUE (deal_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_deal_origins_workspace_channel ON deal_origins (workspace_id, channel);

CREATE TABLE deal_participants (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    role VARCHAR(64) NOT NULL,
    name VARCHAR(255) NOT NULL,
    position INTEGER DEFAULT '0' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_deal_participants_deal_position ON deal_participants (deal_id, position);

CREATE INDEX ix_deal_participants_name ON deal_participants (tenant_id, name);

CREATE INDEX ix_deal_participants_workspace_role ON deal_participants (workspace_id, role);

CREATE TABLE deal_critical_dates (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    date_type VARCHAR(64) NOT NULL,
    date DATE NOT NULL,
    label VARCHAR(255),
    position INTEGER DEFAULT '0' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_deal_critical_dates_deal_date ON deal_critical_dates (deal_id, date);

CREATE INDEX ix_deal_critical_dates_workspace_type_date ON deal_critical_dates (workspace_id, date_type, date);

CREATE TABLE deal_property_links (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    role VARCHAR(32) DEFAULT 'included_asset' NOT NULL,
    is_primary BOOLEAN DEFAULT 'false' NOT NULL,
    position INTEGER DEFAULT '0' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_property_link UNIQUE (deal_id, property_id),
    CONSTRAINT ck_deal_property_link_primary_role CHECK ((is_primary AND role = 'primary') OR (NOT is_primary AND role <> 'primary')),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_deal_property_links_property ON deal_property_links (property_id, deal_id);

CREATE INDEX ix_deal_property_links_deal_position ON deal_property_links (deal_id, position);

CREATE UNIQUE INDEX uq_deal_property_links_primary ON deal_property_links (deal_id) WHERE is_primary;

CREATE TABLE professional_work (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_context_id VARCHAR(36),
    assignment_type VARCHAR(64) NOT NULL,
    title VARCHAR(255) NOT NULL,
    purpose TEXT NOT NULL,
    instructions TEXT,
    status VARCHAR(24) DEFAULT 'scoped' NOT NULL,
    scope JSON NOT NULL,
    exclusions JSON NOT NULL,
    expected_outputs JSON NOT NULL,
    responsibility_manifest JSON NOT NULL,
    source_cutoff_at TIMESTAMP WITH TIME ZONE,
    due_at TIMESTAMP WITH TIME ZONE,
    owner_user_id VARCHAR(36),
    reviewer_user_id VARCHAR(36),
    attention_reason TEXT,
    next_action TEXT,
    version INTEGER DEFAULT '1' NOT NULL,
    legal_hold BOOLEAN DEFAULT 'false' NOT NULL,
    retention_until TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE,
    submitted_at TIMESTAMP WITH TIME ZONE,
    accepted_at TIMESTAMP WITH TIME ZONE,
    cancelled_at TIMESTAMP WITH TIME ZONE,
    archived_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_work_owner_scope UNIQUE (id, tenant_id, workspace_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_context_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(reviewer_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_workspace_status ON professional_work (workspace_id, status, updated_at);

CREATE INDEX ix_work_workspace_assignment ON professional_work (workspace_id, assignment_type);

CREATE INDEX ix_work_deal_context ON professional_work (deal_context_id, updated_at);

CREATE INDEX ix_work_owner_due ON professional_work (owner_user_id, due_at);

CREATE INDEX ix_work_reviewer_status ON professional_work (reviewer_user_id, status);

CREATE TABLE deal_documents (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    vault_file_id VARCHAR(36) NOT NULL,
    document_kind VARCHAR(48) NOT NULL,
    source_party VARCHAR(160),
    as_of_date DATE,
    effective_date DATE,
    extraction_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    review_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    relevance_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    relevance_reason TEXT,
    relevance_reviewed_by_user_id VARCHAR(36),
    relevance_reviewed_at TIMESTAMP WITH TIME ZONE,
    is_primary BOOLEAN DEFAULT 'false' NOT NULL,
    metadata JSON NOT NULL,
    linked_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_document_file UNIQUE (deal_id, vault_file_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(vault_file_id) REFERENCES vault_files (id) ON DELETE CASCADE,
    FOREIGN KEY(relevance_reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(linked_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deal_documents_deal_kind ON deal_documents (deal_id, document_kind);

CREATE INDEX ix_deal_documents_review ON deal_documents (tenant_id, extraction_status, review_status);

CREATE TABLE vault_document_structures (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    vault_file_id VARCHAR(36) NOT NULL,
    representation_version VARCHAR(32) NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    document_type VARCHAR(24) NOT NULL,
    status VARCHAR(24) NOT NULL,
    nodes JSON NOT NULL,
    metrics JSON NOT NULL,
    error TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_vault_document_structure_version UNIQUE (vault_file_id, representation_version, source_hash),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(vault_file_id) REFERENCES vault_files (id) ON DELETE CASCADE
);

CREATE INDEX ix_vault_document_structures_file ON vault_document_structures (vault_file_id, updated_at);

CREATE TABLE extracted_fields (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    canonical_key VARCHAR(160) NOT NULL,
    scope_type VARCHAR(32) DEFAULT 'deal' NOT NULL,
    scope_id VARCHAR(120),
    value JSON NOT NULL,
    display_value TEXT,
    data_type VARCHAR(24) NOT NULL,
    unit VARCHAR(24),
    currency VARCHAR(3),
    confidence FLOAT,
    extraction_method VARCHAR(32) DEFAULT 'model' NOT NULL,
    review_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    effective_date DATE,
    valid_to DATE,
    supersedes_field_id VARCHAR(36),
    is_current BOOLEAN DEFAULT 'true' NOT NULL,
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(supersedes_field_id) REFERENCES extracted_fields (id) ON DELETE SET NULL,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_extracted_fields_deal_key_current ON extracted_fields (deal_id, canonical_key, is_current);

CREATE INDEX ix_extracted_fields_review ON extracted_fields (tenant_id, review_status, created_at);

CREATE TABLE firm_intelligence_records (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    record_type VARCHAR(32) NOT NULL,
    title VARCHAR(255) NOT NULL,
    summary TEXT NOT NULL,
    content JSON NOT NULL,
    source_links JSON NOT NULL,
    tags JSON NOT NULL,
    asset_class VARCHAR(40),
    deal_type VARCHAR(32),
    city VARCHAR(120),
    region VARCHAR(120),
    country_code VARCHAR(2),
    effective_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_firm_intelligence_deal ON firm_intelligence_records (deal_id, record_type);

CREATE INDEX ix_firm_intelligence_tenant_asset ON firm_intelligence_records (tenant_id, asset_class, deal_type);

CREATE INDEX ix_firm_intelligence_workspace_type ON firm_intelligence_records (workspace_id, record_type, effective_at);

CREATE TABLE firm_policy_rules (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    policy_version_id VARCHAR(36) NOT NULL,
    rule_code VARCHAR(80) NOT NULL,
    category VARCHAR(64) NOT NULL,
    rule_type VARCHAR(40) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT NOT NULL,
    definition JSON NOT NULL,
    failure_message TEXT NOT NULL,
    exception_permitted BOOLEAN DEFAULT 'false' NOT NULL,
    required_approval_role VARCHAR(80),
    position INTEGER DEFAULT '0' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_firm_policy_rule_code UNIQUE (policy_version_id, rule_code),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(policy_version_id) REFERENCES firm_policy_versions (id) ON DELETE CASCADE
);

CREATE INDEX ix_firm_policy_rules_version_position ON firm_policy_rules (policy_version_id, position);

CREATE TABLE property_business_plan_milestones (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    originating_deal_id VARCHAR(36),
    name VARCHAR(255) NOT NULL,
    category VARCHAR(48) NOT NULL,
    target_date DATE NOT NULL,
    target JSON NOT NULL,
    actual JSON NOT NULL,
    status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE,
    source_links JSON NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE CASCADE,
    FOREIGN KEY(originating_deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_property_milestones_due ON property_business_plan_milestones (property_id, status, target_date);

CREATE TABLE conversations (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    title VARCHAR(500),
    agent_id VARCHAR(100),
    status VARCHAR(20) NOT NULL,
    message_count INTEGER NOT NULL,
    total_tokens INTEGER NOT NULL,
    metadata JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(user_id) REFERENCES users (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL
);

CREATE INDEX ix_conversations_deal_id ON conversations (deal_id);

CREATE INDEX ix_conv_tenant_workspace_status ON conversations (tenant_id, workspace_id, status);

CREATE INDEX ix_conversations_workspace_id ON conversations (workspace_id);

CREATE INDEX ix_conversations_user_id ON conversations (user_id);

CREATE INDEX ix_conversations_tenant_id ON conversations (tenant_id);

CREATE INDEX ix_conv_tenant_workspace_user ON conversations (tenant_id, workspace_id, user_id);

CREATE TABLE vault_document_pages (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    vault_file_id VARCHAR(36) NOT NULL,
    page_number INTEGER NOT NULL,
    processing_state VARCHAR(24) NOT NULL,
    extraction_method VARCHAR(40) NOT NULL,
    extraction_version VARCHAR(32) DEFAULT 'reader-v3' NOT NULL,
    confidence FLOAT,
    width FLOAT,
    height FLOAT,
    rotation INTEGER NOT NULL,
    rotation_applied FLOAT DEFAULT '0' NOT NULL,
    is_truncated BOOLEAN DEFAULT 'false' NOT NULL,
    warnings JSON NOT NULL,
    text_length INTEGER NOT NULL,
    layout_regions JSON NOT NULL,
    error VARCHAR(1000),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_vault_document_page_number UNIQUE (vault_file_id, page_number),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(vault_file_id) REFERENCES vault_files (id) ON DELETE CASCADE
);

CREATE INDEX ix_vault_document_pages_state ON vault_document_pages (tenant_id, processing_state, updated_at);

CREATE TABLE vault_folder_import_items (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    import_id VARCHAR(36) NOT NULL,
    relative_path VARCHAR(2000) NOT NULL,
    filename VARCHAR(500) NOT NULL,
    content_hash VARCHAR(64),
    size_bytes INTEGER,
    position INTEGER NOT NULL,
    status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    folder_id VARCHAR(36),
    vault_file_id VARCHAR(36),
    pending_ingestion_id VARCHAR(36),
    error TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_vault_folder_import_path UNIQUE (import_id, relative_path),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(import_id) REFERENCES vault_folder_imports (id) ON DELETE CASCADE,
    FOREIGN KEY(folder_id) REFERENCES vault_folders (id) ON DELETE RESTRICT,
    FOREIGN KEY(vault_file_id) REFERENCES vault_files (id) ON DELETE SET NULL
);

CREATE INDEX ix_vault_folder_import_items_status ON vault_folder_import_items (import_id, status, position);

CREATE INDEX ix_vault_folder_import_items_file ON vault_folder_import_items (vault_file_id);

CREATE TABLE document_entity_mentions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    document_id VARCHAR(36) NOT NULL,
    entity_text VARCHAR(300) NOT NULL,
    entity_text_display VARCHAR(300) NOT NULL,
    entity_type VARCHAR(30) NOT NULL,
    confidence FLOAT NOT NULL,
    extracted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_document_entity_mentions_triple UNIQUE (document_id, entity_text, entity_type),
    FOREIGN KEY(document_id) REFERENCES vault_files (id) ON DELETE CASCADE
);

CREATE INDEX ix_document_entity_mentions_document_id ON document_entity_mentions (document_id);

CREATE INDEX ix_document_entity_mentions_inverse ON document_entity_mentions (document_id, tenant_id);

CREATE INDEX ix_document_entity_mentions_tenant_id ON document_entity_mentions (tenant_id);

CREATE INDEX ix_document_entity_mentions_lookup ON document_entity_mentions (tenant_id, entity_text);

CREATE TABLE professional_work_revisions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    version INTEGER NOT NULL,
    snapshot JSON NOT NULL,
    change_type VARCHAR(32) DEFAULT 'revision' NOT NULL,
    change_summary TEXT NOT NULL,
    supersedes_accepted_version INTEGER,
    changed_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_work_revision_version UNIQUE (professional_work_id, version),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(changed_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_revisions_work ON professional_work_revisions (professional_work_id, version);

CREATE TABLE professional_work_subjects (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    subject_type VARCHAR(24) NOT NULL,
    deal_id VARCHAR(36),
    property_id VARCHAR(36),
    lease_id VARCHAR(36),
    vault_file_id VARCHAR(36),
    subject_key VARCHAR(255),
    role VARCHAR(24) DEFAULT 'primary' NOT NULL,
    position INTEGER DEFAULT '0' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_work_subject_one_target CHECK ((CASE WHEN deal_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN property_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN lease_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN vault_file_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN subject_key IS NOT NULL THEN 1 ELSE 0 END) = 1),
    CONSTRAINT uq_work_subject_target UNIQUE (professional_work_id, subject_type, deal_id, property_id, lease_id, vault_file_id, subject_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE RESTRICT,
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE RESTRICT,
    FOREIGN KEY(lease_id) REFERENCES leases (id) ON DELETE RESTRICT,
    FOREIGN KEY(vault_file_id) REFERENCES vault_files (id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_subjects_property ON professional_work_subjects (property_id, professional_work_id);

CREATE INDEX ix_work_subjects_lease ON professional_work_subjects (lease_id, professional_work_id);

CREATE INDEX ix_work_subjects_file ON professional_work_subjects (vault_file_id, professional_work_id);

CREATE INDEX ix_work_subjects_deal ON professional_work_subjects (deal_id, professional_work_id);

CREATE INDEX ix_work_subjects_work ON professional_work_subjects (professional_work_id, position);

CREATE TABLE professional_work_evidence (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    vault_file_id VARCHAR(36) NOT NULL,
    vault_file_version INTEGER NOT NULL,
    content_hash VARCHAR(64),
    role VARCHAR(24) DEFAULT 'supporting' NOT NULL,
    declared_document_kind VARCHAR(48),
    as_of_date DATE,
    effective_date DATE,
    admitted_by_user_id VARCHAR(36) NOT NULL,
    admitted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_work_evidence_version UNIQUE (professional_work_id, vault_file_id, vault_file_version),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(vault_file_id) REFERENCES vault_files (id) ON DELETE RESTRICT,
    FOREIGN KEY(admitted_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_evidence_work ON professional_work_evidence (professional_work_id, admitted_at);

CREATE INDEX ix_work_evidence_file ON professional_work_evidence (vault_file_id, professional_work_id);

CREATE TABLE professional_work_facts (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    canonical_key VARCHAR(160) NOT NULL,
    scope_type VARCHAR(32) NOT NULL,
    scope_id VARCHAR(160),
    value JSON NOT NULL,
    display_value TEXT,
    data_type VARCHAR(24) NOT NULL,
    unit VARCHAR(24),
    currency VARCHAR(3),
    extraction_method VARCHAR(40) NOT NULL,
    review_status VARCHAR(24) NOT NULL,
    effective_date DATE,
    valid_to DATE,
    supersedes_fact_id VARCHAR(36),
    is_current BOOLEAN DEFAULT 'true' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(supersedes_fact_id) REFERENCES professional_work_facts (id) ON DELETE SET NULL
);

CREATE INDEX ix_work_facts_current ON professional_work_facts (professional_work_id, canonical_key, scope_type, scope_id, is_current);

CREATE TABLE professional_work_economics_events (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    event_type VARCHAR(48) NOT NULL,
    quantity NUMERIC(24, 6),
    unit VARCHAR(32),
    amount NUMERIC(24, 6),
    currency VARCHAR(3),
    metadata JSON NOT NULL,
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
    recorded_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_work_economics_amount_currency CHECK ((amount IS NULL AND currency IS NULL) OR (amount IS NOT NULL AND currency IS NOT NULL)),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(recorded_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_work_economics_work ON professional_work_economics_events (professional_work_id, occurred_at);

CREATE INDEX ix_work_economics_type ON professional_work_economics_events (workspace_id, event_type, occurred_at);

CREATE TABLE professional_work_external_references (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    source_system VARCHAR(64) NOT NULL,
    object_type VARCHAR(64) NOT NULL,
    external_id VARCHAR(512) NOT NULL,
    source_url TEXT,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_work_external_reference UNIQUE (professional_work_id, source_system, object_type, external_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_external_references_work ON professional_work_external_references (professional_work_id);

CREATE TABLE deal_intakes (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    conversation_id VARCHAR(36),
    status VARCHAR(32) DEFAULT 'draft' NOT NULL,
    evidence_mode VARCHAR(32) DEFAULT 'none' NOT NULL,
    proposal JSON NOT NULL,
    proposal_version INTEGER DEFAULT '0' NOT NULL,
    document_summary JSON NOT NULL,
    attention_items JSON NOT NULL,
    processing_errors JSON NOT NULL,
    idempotency_key VARCHAR(64) NOT NULL,
    confirmed_deal_id VARCHAR(36),
    created_by_user_id VARCHAR(36) NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_intake_idempotency UNIQUE (tenant_id, workspace_id, created_by_user_id, idempotency_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(conversation_id) REFERENCES conversations (id) ON DELETE SET NULL,
    FOREIGN KEY(confirmed_deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_deal_intakes_workspace_status ON deal_intakes (workspace_id, status);

CREATE TABLE deal_document_extraction_runs (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    extractor VARCHAR(64) NOT NULL,
    status VARCHAR(24) NOT NULL,
    mapping_ids JSON NOT NULL,
    coverage JSON NOT NULL,
    row_count INTEGER DEFAULT '0' NOT NULL,
    exception_count INTEGER DEFAULT '0' NOT NULL,
    error TEXT,
    completed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE
);

CREATE INDEX ix_document_extraction_runs_document ON deal_document_extraction_runs (deal_document_id, created_at);

CREATE INDEX ix_document_extraction_runs_deal_status ON deal_document_extraction_runs (deal_id, status);

CREATE TABLE deal_document_interpretation_runs (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    structure_id VARCHAR(36),
    status VARCHAR(24) DEFAULT 'queued' NOT NULL,
    attempts INTEGER DEFAULT '0' NOT NULL,
    max_attempts INTEGER DEFAULT '3' NOT NULL,
    next_retry_at TIMESTAMP WITH TIME ZONE,
    outcome VARCHAR(40),
    declared_document_kind VARCHAR(48) NOT NULL,
    predicted_document_kind VARCHAR(48),
    classification_confidence FLOAT,
    classification_candidates JSON NOT NULL,
    classification_requires_confirmation BOOLEAN DEFAULT 'false' NOT NULL,
    evidence_contract_kind VARCHAR(48),
    evidence_contract_version VARCHAR(32),
    metrics JSON NOT NULL,
    error TEXT,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(structure_id) REFERENCES vault_document_structures (id) ON DELETE SET NULL
);

CREATE INDEX ix_document_interpretation_runs_retry ON deal_document_interpretation_runs (status, next_retry_at, started_at);

CREATE INDEX ix_document_interpretation_runs_outcome ON deal_document_interpretation_runs (tenant_id, outcome, created_at);

CREATE INDEX ix_document_interpretation_runs_document ON deal_document_interpretation_runs (deal_document_id, created_at);

CREATE TABLE deal_document_relationships (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    from_document_id VARCHAR(36) NOT NULL,
    to_document_id VARCHAR(36) NOT NULL,
    relationship_type VARCHAR(32) NOT NULL,
    status VARCHAR(24) DEFAULT 'proposed' NOT NULL,
    effective_date DATE,
    confidence FLOAT,
    evidence JSON NOT NULL,
    rationale TEXT,
    confirmed_by_user_id VARCHAR(36),
    confirmed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_document_relationship UNIQUE (from_document_id, to_document_id, relationship_type),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(from_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(to_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(confirmed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deal_document_relationships_deal ON deal_document_relationships (deal_id, status, relationship_type);

CREATE TABLE extracted_field_sources (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    extracted_field_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    page_number INTEGER,
    sheet_name VARCHAR(160),
    table_name VARCHAR(160),
    row_label VARCHAR(160),
    column_label VARCHAR(160),
    cell_range VARCHAR(48),
    bounding_box JSON,
    source_locator JSON NOT NULL,
    quoted_text TEXT,
    source_hash VARCHAR(64),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(extracted_field_id) REFERENCES extracted_fields (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE
);

CREATE INDEX ix_field_sources_field ON extracted_field_sources (extracted_field_id);

CREATE INDEX ix_field_sources_document ON extracted_field_sources (deal_document_id);

CREATE TABLE deal_variances (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    source_document_id VARCHAR(36),
    category VARCHAR(48) NOT NULL,
    canonical_key VARCHAR(160),
    left_field_id VARCHAR(36),
    right_field_id VARCHAR(36),
    left_label VARCHAR(160) NOT NULL,
    right_label VARCHAR(160) NOT NULL,
    left_value JSON NOT NULL,
    right_value JSON NOT NULL,
    difference_amount NUMERIC(24, 6),
    difference_percent NUMERIC(12, 6),
    financial_impact NUMERIC(24, 6),
    currency VARCHAR(3),
    materiality VARCHAR(24) DEFAULT 'unassessed' NOT NULL,
    status VARCHAR(24) DEFAULT 'open' NOT NULL,
    resolution TEXT,
    resolved_by_user_id VARCHAR(36),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(source_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(left_field_id) REFERENCES extracted_fields (id) ON DELETE SET NULL,
    FOREIGN KEY(right_field_id) REFERENCES extracted_fields (id) ON DELETE SET NULL,
    FOREIGN KEY(resolved_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deal_variances_materiality ON deal_variances (tenant_id, materiality, status);

CREATE INDEX ix_deal_variances_source ON deal_variances (source_document_id);

CREATE INDEX ix_deal_variances_deal_status ON deal_variances (deal_id, status);

CREATE TABLE rent_roll_entries (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    record_key VARCHAR(160) NOT NULL,
    suite VARCHAR(80),
    tenant_name VARCHAR(255),
    guarantor_name VARCHAR(255),
    occupancy_status VARCHAR(32) DEFAULT 'occupied' NOT NULL,
    rentable_area NUMERIC(18, 4),
    area_unit VARCHAR(8),
    lease_commencement_date DATE,
    rent_commencement_date DATE,
    lease_expiration_date DATE,
    base_rent_monthly NUMERIC(24, 6),
    base_rent_annual NUMERIC(24, 6),
    market_rent_monthly NUMERIC(24, 6),
    recovery_structure VARCHAR(32),
    escalation_terms JSON NOT NULL,
    security_deposit NUMERIC(24, 6),
    concessions NUMERIC(24, 6),
    arrears NUMERIC(24, 6),
    additional_income JSON NOT NULL,
    option_summary JSON NOT NULL,
    source_locator JSON NOT NULL,
    raw_values JSON NOT NULL,
    confidence FLOAT,
    validation_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    validation_findings JSON NOT NULL,
    review_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_rent_roll_document_record UNIQUE (deal_document_id, record_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_rent_roll_deal_validation ON rent_roll_entries (deal_id, validation_status);

CREATE INDEX ix_rent_roll_deal_status ON rent_roll_entries (deal_id, occupancy_status);

CREATE INDEX ix_rent_roll_deal_review ON rent_roll_entries (deal_id, review_status);

CREATE TABLE operating_statement_lines (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    record_key VARCHAR(160) NOT NULL,
    statement_basis VARCHAR(24) DEFAULT 'actual' NOT NULL,
    period_start DATE,
    period_end DATE,
    line_item VARCHAR(255) NOT NULL,
    normalized_category VARCHAR(80) NOT NULL,
    amount NUMERIC(24, 6) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    is_recurring BOOLEAN DEFAULT 'true' NOT NULL,
    normalization_adjustment NUMERIC(24, 6),
    normalized_amount NUMERIC(24, 6),
    normalization_reason TEXT,
    source_locator JSON NOT NULL,
    raw_values JSON NOT NULL,
    confidence FLOAT,
    validation_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    validation_findings JSON NOT NULL,
    review_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_operating_statement_document_record UNIQUE (deal_document_id, record_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_operating_statement_deal_review ON operating_statement_lines (deal_id, review_status);

CREATE INDEX ix_operating_statement_deal_period ON operating_statement_lines (deal_id, period_end, normalized_category);

CREATE INDEX ix_operating_statement_deal_validation ON operating_statement_lines (deal_id, validation_status);

CREATE TABLE lease_records (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    record_key VARCHAR(160) NOT NULL,
    record_type VARCHAR(32) NOT NULL,
    tenant_name VARCHAR(255) NOT NULL,
    guarantor_name VARCHAR(255),
    suite VARCHAR(80),
    rentable_area NUMERIC(18, 4),
    area_unit VARCHAR(8),
    execution_date DATE,
    commencement_date DATE,
    rent_commencement_date DATE,
    expiration_date DATE,
    base_rent_schedule JSON NOT NULL,
    recovery_structure VARCHAR(32),
    recovery_terms JSON NOT NULL,
    options JSON NOT NULL,
    critical_rights JSON NOT NULL,
    security_deposit NUMERIC(24, 6),
    concessions JSON NOT NULL,
    use_clause TEXT,
    amendment_sequence INTEGER DEFAULT '0' NOT NULL,
    supersedes_record_id VARCHAR(36),
    is_current BOOLEAN DEFAULT 'true' NOT NULL,
    source_locator JSON NOT NULL,
    raw_values JSON NOT NULL,
    confidence FLOAT,
    validation_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    validation_findings JSON NOT NULL,
    review_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_lease_document_record UNIQUE (deal_document_id, record_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(supersedes_record_id) REFERENCES lease_records (id) ON DELETE SET NULL,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_lease_records_deal_review ON lease_records (deal_id, review_status);

CREATE INDEX ix_lease_records_deal_tenant ON lease_records (deal_id, tenant_name);

CREATE INDEX ix_lease_records_deal_validation ON lease_records (deal_id, validation_status);

CREATE INDEX ix_lease_records_deal_current ON lease_records (deal_id, is_current);

CREATE TABLE deal_review_table_rows (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36),
    table_name VARCHAR(64) NOT NULL,
    record_key VARCHAR(160) NOT NULL,
    values JSON NOT NULL,
    source_locator JSON NOT NULL,
    raw_values JSON NOT NULL,
    confidence FLOAT,
    validation_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    validation_findings JSON NOT NULL,
    review_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_review_table_record UNIQUE (deal_id, table_name, record_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deal_review_rows_document ON deal_review_table_rows (deal_document_id, table_name);

CREATE INDEX ix_deal_review_rows_table_status ON deal_review_table_rows (deal_id, table_name, review_status);

CREATE INDEX ix_deal_review_rows_table_validation ON deal_review_table_rows (deal_id, table_name, validation_status);

CREATE TABLE tabular_tables (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    title VARCHAR(255) NOT NULL,
    purpose TEXT,
    table_kind VARCHAR(24) DEFAULT 'flexible' NOT NULL,
    row_subject_type VARCHAR(32) NOT NULL,
    native_structure_name VARCHAR(64),
    instructions TEXT,
    source_strategy VARCHAR(32) DEFAULT 'selected' NOT NULL,
    context_sources JSON NOT NULL,
    view_config JSON DEFAULT '{}' NOT NULL,
    status VARCHAR(24) DEFAULT 'draft' NOT NULL,
    version INTEGER DEFAULT '1' NOT NULL,
    template_id VARCHAR(36),
    owner_user_id VARCHAR(36) NOT NULL,
    accepted_by_user_id VARCHAR(36),
    accepted_at TIMESTAMP WITH TIME ZONE,
    acceptance_note TEXT,
    acceptance_snapshot JSON NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_tabular_tables_work_scope FOREIGN KEY(professional_work_id, tenant_id, workspace_id) REFERENCES professional_work (id, tenant_id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(template_id) REFERENCES firm_tabular_templates (id) ON DELETE SET NULL,
    FOREIGN KEY(owner_user_id) REFERENCES users (id),
    FOREIGN KEY(accepted_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id)
);

CREATE INDEX ix_tabular_tables_deal_status ON tabular_tables (deal_id, status, updated_at);

CREATE INDEX ix_tabular_tables_workspace_type ON tabular_tables (workspace_id, table_kind);

CREATE INDEX ix_tabular_tables_work_owner ON tabular_tables (professional_work_id);

CREATE TABLE deal_valuation_runs (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    professional_work_id VARCHAR(36) NOT NULL,
    status VARCHAR(24) DEFAULT 'completed' NOT NULL,
    review_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    valuation_date DATE NOT NULL,
    currency VARCHAR(3) NOT NULL,
    methods JSON NOT NULL,
    source_snapshot JSON NOT NULL,
    assumptions JSON NOT NULL,
    market_evidence JSON NOT NULL,
    method_results JSON NOT NULL,
    conclusion JSON NOT NULL,
    warnings JSON NOT NULL,
    input_hash VARCHAR(64) NOT NULL,
    review_note TEXT,
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36) NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_deal_valuation_runs_work_scope FOREIGN KEY(professional_work_id, tenant_id, workspace_id) REFERENCES professional_work (id, tenant_id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT uq_deal_valuation_work_input UNIQUE (professional_work_id, input_hash),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_deal_valuation_runs_work ON deal_valuation_runs (professional_work_id, created_at);

CREATE INDEX ix_deal_valuation_runs_review ON deal_valuation_runs (tenant_id, review_status);

CREATE INDEX ix_deal_valuation_runs_work_owner ON deal_valuation_runs (professional_work_id);

CREATE INDEX ix_deal_valuation_runs_deal ON deal_valuation_runs (deal_id, created_at);

CREATE TABLE deal_production_deliverables (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    property_id VARCHAR(36),
    deliverable_type VARCHAR(64) NOT NULL,
    title VARCHAR(255) NOT NULL,
    evidence_class VARCHAR(24) DEFAULT 'controlled_proof' NOT NULL,
    evaluation_mode VARCHAR(24) DEFAULT 'controlled_fixture' NOT NULL,
    status VARCHAR(24) DEFAULT 'draft' NOT NULL,
    scope JSON NOT NULL,
    exclusions JSON NOT NULL,
    responsibility_boundary JSON NOT NULL,
    acceptance_requirements JSON NOT NULL,
    source_cutoff_at TIMESTAMP WITH TIME ZONE,
    due_at TIMESTAMP WITH TIME ZONE,
    responsible_user_id VARCHAR(36),
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_deal_production_deliverables_work_scope FOREIGN KEY(professional_work_id, tenant_id, workspace_id) REFERENCES professional_work (id, tenant_id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE SET NULL,
    FOREIGN KEY(responsible_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_prod_deliverables_deal_status ON deal_production_deliverables (deal_id, status);

CREATE INDEX ix_prod_deliverables_property ON deal_production_deliverables (property_id, created_at);

CREATE INDEX ix_prod_deliverables_owner_due ON deal_production_deliverables (responsible_user_id, due_at);

CREATE INDEX ix_deal_production_deliverables_work_owner ON deal_production_deliverables (professional_work_id);

CREATE TABLE firm_standard_candidates (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    source_type VARCHAR(32) NOT NULL,
    source_object_id VARCHAR(64) NOT NULL,
    source_snapshot JSON NOT NULL,
    title VARCHAR(255) NOT NULL,
    rationale TEXT NOT NULL,
    proposed_scope JSON NOT NULL,
    proposed_rule JSON NOT NULL,
    status VARCHAR(24) DEFAULT 'proposed' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    reviewed_by_user_id VARCHAR(36),
    review_note TEXT,
    reviewed_at TIMESTAMP WITH TIME ZONE,
    promoted_policy_set_id VARCHAR(36),
    promoted_policy_version_id VARCHAR(36),
    promoted_policy_rule_id VARCHAR(36),
    promoted_by_user_id VARCHAR(36),
    promoted_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(promoted_policy_set_id) REFERENCES firm_policy_sets (id) ON DELETE SET NULL,
    FOREIGN KEY(promoted_policy_version_id) REFERENCES firm_policy_versions (id) ON DELETE SET NULL,
    FOREIGN KEY(promoted_policy_rule_id) REFERENCES firm_policy_rules (id) ON DELETE SET NULL,
    FOREIGN KEY(promoted_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_standard_candidates_deal ON firm_standard_candidates (deal_id, created_at);

CREATE INDEX ix_standard_candidates_source ON firm_standard_candidates (source_type, source_object_id);

CREATE INDEX ix_standard_candidates_workspace_status ON firm_standard_candidates (workspace_id, status, updated_at);

CREATE TABLE property_performance_periods (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    period_type VARCHAR(24) NOT NULL,
    status VARCHAR(24) DEFAULT 'draft' NOT NULL,
    actual_metrics JSON NOT NULL,
    budget_metrics JSON NOT NULL,
    business_plan_metrics JSON NOT NULL,
    operating_statement JSON NOT NULL,
    rent_roll_summary JSON NOT NULL,
    debt_snapshot JSON NOT NULL,
    valuation_snapshot JSON NOT NULL,
    capex_snapshot JSON NOT NULL,
    source_links JSON NOT NULL,
    approved_by_user_id VARCHAR(36),
    approved_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_property_performance_period UNIQUE (property_id, period_start, period_end, period_type),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(approved_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_property_performance_timeline ON property_performance_periods (property_id, period_end);

CREATE INDEX ix_property_performance_status ON property_performance_periods (workspace_id, status);

CREATE TABLE messages (
    id VARCHAR(36) NOT NULL,
    conversation_id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    agent_id VARCHAR(100),
    model VARCHAR(100),
    tool_calls JSON,
    tool_results JSON,
    citations JSON,
    thinking_content TEXT,
    thinking_tokens INTEGER NOT NULL,
    stop_reason VARCHAR(20) DEFAULT 'end_turn' NOT NULL,
    token_count INTEGER NOT NULL,
    sequence INTEGER NOT NULL,
    attachments JSON,
    metadata JSON NOT NULL,
    idempotency_key VARCHAR(64),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(conversation_id) REFERENCES conversations (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_messages_conversation_id ON messages (conversation_id);

CREATE UNIQUE INDEX ux_messages_idempotency_key ON messages (idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE INDEX ix_msg_conversation_sequence ON messages (conversation_id, sequence);

CREATE INDEX ix_messages_tenant_id ON messages (tenant_id);

CREATE TABLE artifacts (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    conversation_id VARCHAR(36),
    workspace_id VARCHAR(36),
    deal_id VARCHAR(36),
    message_id VARCHAR(36),
    title VARCHAR(500) NOT NULL,
    format VARCHAR(20) NOT NULL,
    storage_path VARCHAR(1000) NOT NULL,
    size_bytes INTEGER NOT NULL,
    download_url VARCHAR(2000),
    preview_url VARCHAR(2000),
    metadata JSON NOT NULL,
    artifact_type VARCHAR(64),
    audience VARCHAR(32),
    synthesis_model VARCHAR(64),
    synthesis_input_tokens INTEGER,
    synthesis_output_tokens INTEGER,
    quality_score FLOAT,
    version INTEGER NOT NULL,
    parent_artifact_id VARCHAR(36),
    is_latest BOOLEAN NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE,
    review_status VARCHAR(20) DEFAULT 'not_reviewed' NOT NULL,
    reviewed_at TIMESTAMP WITH TIME ZONE,
    reviewed_by VARCHAR(64),
    review_issues JSON,
    review_retry_count INTEGER DEFAULT '0' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(conversation_id) REFERENCES conversations (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE
);

CREATE INDEX ix_artifacts_workspace_id ON artifacts (workspace_id);

CREATE INDEX ix_artifacts_tenant_id ON artifacts (tenant_id);

CREATE INDEX ix_artifacts_conversation_id ON artifacts (conversation_id);

CREATE INDEX ix_artifacts_deal_id ON artifacts (deal_id);

CREATE TABLE professional_work_document_interpretation_runs (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    work_evidence_id VARCHAR(36) NOT NULL,
    structure_id VARCHAR(36),
    status VARCHAR(24) DEFAULT 'queued' NOT NULL,
    attempts INTEGER DEFAULT '0' NOT NULL,
    max_attempts INTEGER DEFAULT '3' NOT NULL,
    next_retry_at TIMESTAMP WITH TIME ZONE,
    outcome VARCHAR(40),
    declared_document_kind VARCHAR(48) NOT NULL,
    predicted_document_kind VARCHAR(48),
    classification_confidence FLOAT,
    classification_candidates JSON NOT NULL,
    classification_requires_confirmation BOOLEAN DEFAULT 'false' NOT NULL,
    evidence_contract_kind VARCHAR(48),
    evidence_contract_version VARCHAR(32),
    metrics JSON NOT NULL,
    error TEXT,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(work_evidence_id) REFERENCES professional_work_evidence (id) ON DELETE CASCADE,
    FOREIGN KEY(structure_id) REFERENCES vault_document_structures (id) ON DELETE SET NULL
);

CREATE INDEX ix_work_interpretation_retry ON professional_work_document_interpretation_runs (status, next_retry_at, started_at);

CREATE INDEX ix_work_interpretation_outcome ON professional_work_document_interpretation_runs (workspace_id, outcome, created_at);

CREATE INDEX ix_work_interpretation_evidence ON professional_work_document_interpretation_runs (work_evidence_id, created_at);

CREATE TABLE professional_work_fact_sources (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_fact_id VARCHAR(36) NOT NULL,
    work_evidence_id VARCHAR(36) NOT NULL,
    vault_file_id VARCHAR(36) NOT NULL,
    vault_file_version INTEGER NOT NULL,
    source_locator JSON NOT NULL,
    quoted_text TEXT NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_work_fact_source UNIQUE (professional_work_fact_id, work_evidence_id, source_hash),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_fact_id) REFERENCES professional_work_facts (id) ON DELETE CASCADE,
    FOREIGN KEY(work_evidence_id) REFERENCES professional_work_evidence (id) ON DELETE RESTRICT,
    FOREIGN KEY(vault_file_id) REFERENCES vault_files (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_fact_sources_file ON professional_work_fact_sources (vault_file_id, vault_file_version);

CREATE INDEX ix_work_fact_sources_fact ON professional_work_fact_sources (professional_work_fact_id);

CREATE TABLE professional_work_document_relationships (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    from_work_evidence_id VARCHAR(36) NOT NULL,
    to_work_evidence_id VARCHAR(36) NOT NULL,
    relationship_type VARCHAR(32) NOT NULL,
    status VARCHAR(24) DEFAULT 'proposed' NOT NULL,
    effective_date DATE,
    confidence FLOAT,
    evidence JSON NOT NULL,
    rationale TEXT,
    confirmed_by_user_id VARCHAR(36),
    confirmed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_work_document_relationship UNIQUE (from_work_evidence_id, to_work_evidence_id, relationship_type),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(from_work_evidence_id) REFERENCES professional_work_evidence (id) ON DELETE CASCADE,
    FOREIGN KEY(to_work_evidence_id) REFERENCES professional_work_evidence (id) ON DELETE CASCADE,
    FOREIGN KEY(confirmed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_work_document_relationships_work ON professional_work_document_relationships (professional_work_id, status, relationship_type);

CREATE TABLE professional_work_acceptances (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    work_revision_id VARCHAR(36) NOT NULL,
    work_version INTEGER NOT NULL,
    decision VARCHAR(24) NOT NULL,
    note TEXT NOT NULL,
    unresolved_material_matters JSON NOT NULL,
    responsibility_manifest JSON NOT NULL,
    reviewed_by_user_id VARCHAR(36) NOT NULL,
    reviewer_role VARCHAR(80) NOT NULL,
    authority_source TEXT NOT NULL,
    decided_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_work_acceptance_version_decision UNIQUE (professional_work_id, work_version, decision),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(work_revision_id) REFERENCES professional_work_revisions (id) ON DELETE RESTRICT,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_acceptances_work ON professional_work_acceptances (professional_work_id, decided_at);

CREATE INDEX ix_work_acceptances_revision ON professional_work_acceptances (work_revision_id);

CREATE TABLE professional_work_outputs (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    artifact_id VARCHAR(36) NOT NULL,
    artifact_version INTEGER NOT NULL,
    title VARCHAR(500) NOT NULL,
    format VARCHAR(20) NOT NULL,
    status VARCHAR(24) DEFAULT 'draft' NOT NULL,
    source_snapshot JSON NOT NULL,
    production_metadata JSON NOT NULL,
    produced_by VARCHAR(32) NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    submitted_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_work_output_status CHECK (status IN ('draft', 'in_review', 'accepted', 'returned')),
    CONSTRAINT uq_work_output_artifact_version UNIQUE (professional_work_id, artifact_id, artifact_version),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(artifact_id) REFERENCES artifacts (id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_outputs_artifact ON professional_work_outputs (artifact_id, artifact_version);

CREATE INDEX ix_work_outputs_work ON professional_work_outputs (professional_work_id, created_at);

CREATE TABLE deal_intake_files (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    intake_id VARCHAR(36) NOT NULL,
    vault_file_id VARCHAR(36) NOT NULL,
    source_provider VARCHAR(32) DEFAULT 'local' NOT NULL,
    source_reference VARCHAR(1000),
    source_path VARCHAR(2000),
    document_kind VARCHAR(48),
    classification_confidence NUMERIC(5, 4),
    is_duplicate BOOLEAN DEFAULT 'false' NOT NULL,
    requires_confirmation BOOLEAN DEFAULT 'false' NOT NULL,
    attention_reason VARCHAR(1000),
    metadata JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_intake_file UNIQUE (intake_id, vault_file_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(intake_id) REFERENCES deal_intakes (id) ON DELETE CASCADE,
    FOREIGN KEY(vault_file_id) REFERENCES vault_files (id) ON DELETE CASCADE
);

CREATE INDEX ix_deal_intake_files_intake_kind ON deal_intake_files (intake_id, document_kind);

CREATE TABLE deal_intake_events (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    intake_id VARCHAR(36) NOT NULL,
    sequence INTEGER NOT NULL,
    event_type VARCHAR(64) NOT NULL,
    payload JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_intake_event_sequence UNIQUE (intake_id, sequence),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(intake_id) REFERENCES deal_intakes (id) ON DELETE CASCADE
);

CREATE INDEX ix_deal_intake_events_intake_sequence ON deal_intake_events (intake_id, sequence);

CREATE TABLE deal_production_exceptions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    extraction_run_id VARCHAR(36),
    exception_key VARCHAR(200) NOT NULL,
    table_name VARCHAR(64) NOT NULL,
    category VARCHAR(48) NOT NULL,
    route VARCHAR(32) NOT NULL,
    severity VARCHAR(24) NOT NULL,
    status VARCHAR(24) DEFAULT 'open' NOT NULL,
    title VARCHAR(255) NOT NULL,
    detail TEXT NOT NULL,
    context JSON NOT NULL,
    assigned_user_id VARCHAR(36),
    resolution TEXT,
    resolved_by_user_id VARCHAR(36),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_deal_production_exception_route CHECK (route IN ('system_production', 'client_evidence', 'professional_judgment')),
    CONSTRAINT uq_deal_production_exception_key UNIQUE (deal_document_id, exception_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(extraction_run_id) REFERENCES deal_document_extraction_runs (id) ON DELETE SET NULL,
    FOREIGN KEY(assigned_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(resolved_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deal_production_exceptions_deal ON deal_production_exceptions (deal_id, status, route);

CREATE INDEX ix_deal_production_exceptions_document ON deal_production_exceptions (deal_document_id, status);

CREATE TABLE document_candidate_facts (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    interpretation_run_id VARCHAR(36) NOT NULL,
    canonical_key VARCHAR(160) NOT NULL,
    scope_type VARCHAR(32) DEFAULT 'deal' NOT NULL,
    scope_id VARCHAR(160),
    value JSON NOT NULL,
    display_value TEXT,
    data_type VARCHAR(24) NOT NULL,
    unit VARCHAR(24),
    currency VARCHAR(3),
    effective_date DATE,
    period JSON NOT NULL,
    definition TEXT,
    extraction_method VARCHAR(40) NOT NULL,
    confidence FLOAT,
    alternatives JSON NOT NULL,
    validation_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    validation_findings JSON NOT NULL,
    admission_status VARCHAR(24) DEFAULT 'candidate' NOT NULL,
    admitted_field_id VARCHAR(36),
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE,
    FOREIGN KEY(interpretation_run_id) REFERENCES deal_document_interpretation_runs (id) ON DELETE CASCADE,
    FOREIGN KEY(admitted_field_id) REFERENCES extracted_fields (id) ON DELETE SET NULL,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_document_candidate_facts_run ON document_candidate_facts (interpretation_run_id, validation_status);

CREATE INDEX ix_document_candidate_facts_deal_key ON document_candidate_facts (deal_id, canonical_key, admission_status);

CREATE TABLE deal_diligence_issues (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    source_variance_id VARCHAR(36),
    title VARCHAR(255) NOT NULL,
    category VARCHAR(48) NOT NULL,
    severity VARCHAR(24) NOT NULL,
    status VARCHAR(24) DEFAULT 'open' NOT NULL,
    description TEXT NOT NULL,
    impact TEXT,
    recommendation TEXT,
    evidence JSON NOT NULL,
    owner_user_id VARCHAR(36),
    due_date DATE,
    resolution TEXT,
    resolved_by_user_id VARCHAR(36),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_deal_diligence_issues_work_scope FOREIGN KEY(professional_work_id, tenant_id, workspace_id) REFERENCES professional_work (id, tenant_id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT uq_deal_issue_source_variance UNIQUE (deal_id, source_variance_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(source_variance_id) REFERENCES deal_variances (id) ON DELETE SET NULL,
    FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(resolved_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deal_diligence_issues_work_owner ON deal_diligence_issues (professional_work_id);

CREATE INDEX ix_deal_issues_deal_status ON deal_diligence_issues (deal_id, status);

CREATE INDEX ix_deal_issues_owner_status ON deal_diligence_issues (owner_user_id, status);

CREATE INDEX ix_deal_issues_tenant_severity ON deal_diligence_issues (tenant_id, severity, status);

CREATE TABLE tabular_columns (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    key VARCHAR(80) NOT NULL,
    label VARCHAR(160) NOT NULL,
    instruction TEXT,
    data_type VARCHAR(32) DEFAULT 'text' NOT NULL,
    mode VARCHAR(32) NOT NULL,
    position INTEGER DEFAULT '0' NOT NULL,
    is_required BOOLEAN DEFAULT 'false' NOT NULL,
    format_config JSON NOT NULL,
    dependency_column_ids JSON NOT NULL,
    calculation JSON NOT NULL,
    conditions JSON NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_tabular_column_review_key UNIQUE (tabular_id, key),
    CONSTRAINT uq_tabular_column_review_position UNIQUE (tabular_id, position),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id)
);

CREATE INDEX ix_tabular_columns_review_position ON tabular_columns (tabular_id, position);

CREATE TABLE tabular_subjects (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    record_key VARCHAR(160) NOT NULL,
    label VARCHAR(255) NOT NULL,
    subject_type VARCHAR(32) NOT NULL,
    subject_id VARCHAR(160),
    position INTEGER DEFAULT '0' NOT NULL,
    review_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    assigned_user_id VARCHAR(36),
    flag VARCHAR(32),
    is_locked BOOLEAN DEFAULT 'false' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_tabular_subject_review_key UNIQUE (tabular_id, record_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(assigned_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id)
);

CREATE INDEX ix_tabular_subjects_review_position ON tabular_subjects (tabular_id, position);

CREATE INDEX ix_tabular_subjects_review_status ON tabular_subjects (tabular_id, review_status);

CREATE TABLE tabular_activity (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    actor_user_id VARCHAR(36),
    activity_type VARCHAR(64) NOT NULL,
    target_type VARCHAR(32),
    target_id VARCHAR(36),
    summary TEXT NOT NULL,
    metadata JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_tabular_activity_review_created ON tabular_activity (tabular_id, created_at);

CREATE INDEX ix_tabular_activity_actor ON tabular_activity (workspace_id, actor_user_id);

CREATE TABLE tabular_runs (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    idempotency_key VARCHAR(120) NOT NULL,
    status VARCHAR(24) DEFAULT 'queued' NOT NULL,
    target_column_ids JSON NOT NULL,
    target_row_ids JSON NOT NULL,
    total_cells INTEGER DEFAULT '0' NOT NULL,
    completed_cells INTEGER DEFAULT '0' NOT NULL,
    failed_cells INTEGER DEFAULT '0' NOT NULL,
    skipped_cells INTEGER DEFAULT '0' NOT NULL,
    error TEXT,
    lease_owner_id VARCHAR(160),
    lease_generation INTEGER DEFAULT '0' NOT NULL,
    lease_expires_at TIMESTAMP WITH TIME ZONE,
    heartbeat_at TIMESTAMP WITH TIME ZONE,
    attempt_count INTEGER DEFAULT '0' NOT NULL,
    max_attempts INTEGER DEFAULT '3' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_tabular_run_idempotency UNIQUE (tabular_id, idempotency_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id)
);

CREATE INDEX ix_tabular_runs_review_status ON tabular_runs (tabular_id, status, created_at);

CREATE INDEX ix_tabular_runs_recovery ON tabular_runs (status, lease_expires_at, created_at);

CREATE TABLE production_deliverable_versions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deliverable_id VARCHAR(36) NOT NULL,
    version INTEGER NOT NULL,
    status VARCHAR(24) DEFAULT 'draft' NOT NULL,
    artifact_id VARCHAR(36),
    source_snapshot JSON NOT NULL,
    output_snapshot JSON NOT NULL,
    policy_version_ids JSON NOT NULL,
    production_metadata JSON NOT NULL,
    change_summary TEXT,
    produced_by VARCHAR(24) DEFAULT 'cyrenza' NOT NULL,
    manual_production_intervention_count INTEGER,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_prod_deliverable_version UNIQUE (deliverable_id, version),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deliverable_id) REFERENCES deal_production_deliverables (id) ON DELETE CASCADE,
    FOREIGN KEY(artifact_id) REFERENCES artifacts (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_prod_versions_deliverable_status ON production_deliverable_versions (deliverable_id, status);

CREATE INDEX ix_prod_versions_artifact ON production_deliverable_versions (artifact_id);

CREATE TABLE property_covenant_results (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    performance_period_id VARCHAR(36) NOT NULL,
    covenant_definition_id VARCHAR(36) NOT NULL,
    status VARCHAR(32) NOT NULL,
    actual_value NUMERIC(24, 8),
    threshold NUMERIC(24, 8) NOT NULL,
    operator VARCHAR(8) NOT NULL,
    headroom NUMERIC(24, 8),
    details JSON NOT NULL,
    tested_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_by_user_id VARCHAR(36),
    PRIMARY KEY (id),
    CONSTRAINT uq_property_covenant_result UNIQUE (performance_period_id, covenant_definition_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE CASCADE,
    FOREIGN KEY(performance_period_id) REFERENCES property_performance_periods (id) ON DELETE CASCADE,
    FOREIGN KEY(covenant_definition_id) REFERENCES property_covenant_definitions (id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_property_covenant_breaches ON property_covenant_results (property_id, status, tested_at);

CREATE TABLE user_action_requests (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    conversation_id VARCHAR(36) NOT NULL,
    message_id VARCHAR(36),
    deal_id VARCHAR(36),
    authority_work_id VARCHAR(36),
    action_kind VARCHAR(24) NOT NULL,
    reason VARCHAR(40) NOT NULL,
    prompt_text TEXT NOT NULL,
    options JSON NOT NULL,
    default_option_id VARCHAR(120),
    allow_freeform BOOLEAN DEFAULT 'false' NOT NULL,
    request_payload JSON NOT NULL,
    target JSON NOT NULL,
    status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    selected_option_id VARCHAR(120),
    response_text TEXT,
    requested_by_user_id VARCHAR(36) NOT NULL,
    resolved_by_user_id VARCHAR(36),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(authority_work_id) REFERENCES professional_work (id) ON DELETE SET NULL,
    FOREIGN KEY(requested_by_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY(resolved_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_user_action_requests_authority_work ON user_action_requests (authority_work_id, status, created_at);

CREATE INDEX ix_user_action_requests_conversation ON user_action_requests (conversation_id, status, created_at);

CREATE TABLE artifact_provenance (
    id VARCHAR(36) NOT NULL,
    artifact_id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    marker_id VARCHAR(64) NOT NULL,
    chunk_id VARCHAR(64),
    source_file_id VARCHAR(36),
    source_type VARCHAR(32),
    quoted_text TEXT,
    page INTEGER,
    line_range VARCHAR(32),
    ordinal INTEGER DEFAULT '0' NOT NULL,
    resolution_status VARCHAR(32) DEFAULT 'validation_skipped' NOT NULL,
    provenance_detail JSON,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(artifact_id) REFERENCES artifacts (id) ON DELETE CASCADE
);

CREATE INDEX ix_artifact_provenance_artifact_id ON artifact_provenance (artifact_id);

CREATE INDEX ix_artifact_provenance_tenant_id ON artifact_provenance (tenant_id);

CREATE INDEX ix_artifact_provenance_artifact_marker ON artifact_provenance (artifact_id, marker_id);

CREATE INDEX ix_artifact_provenance_resolution ON artifact_provenance (tenant_id, resolution_status);

CREATE TABLE professional_work_candidate_facts (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    work_evidence_id VARCHAR(36) NOT NULL,
    interpretation_run_id VARCHAR(36) NOT NULL,
    canonical_key VARCHAR(160) NOT NULL,
    scope_type VARCHAR(32) NOT NULL,
    scope_id VARCHAR(160),
    value JSON NOT NULL,
    display_value TEXT,
    data_type VARCHAR(24) NOT NULL,
    unit VARCHAR(24),
    currency VARCHAR(3),
    effective_date DATE,
    period JSON NOT NULL,
    definition TEXT,
    extraction_method VARCHAR(40) NOT NULL,
    confidence FLOAT,
    alternatives JSON NOT NULL,
    validation_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    validation_findings JSON NOT NULL,
    admission_status VARCHAR(24) DEFAULT 'candidate' NOT NULL,
    admitted_fact_id VARCHAR(36),
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(work_evidence_id) REFERENCES professional_work_evidence (id) ON DELETE CASCADE,
    FOREIGN KEY(interpretation_run_id) REFERENCES professional_work_document_interpretation_runs (id) ON DELETE CASCADE,
    FOREIGN KEY(admitted_fact_id) REFERENCES professional_work_facts (id) ON DELETE SET NULL,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_work_candidate_facts_run ON professional_work_candidate_facts (interpretation_run_id, validation_status);

CREATE INDEX ix_work_candidate_facts_key ON professional_work_candidate_facts (professional_work_id, canonical_key, admission_status);

CREATE TABLE professional_work_exceptions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    source_exception_id VARCHAR(36),
    exception_key VARCHAR(200) NOT NULL,
    category VARCHAR(64) NOT NULL,
    responsibility VARCHAR(32) NOT NULL,
    severity VARCHAR(24) NOT NULL,
    blocking BOOLEAN DEFAULT 'true' NOT NULL,
    status VARCHAR(24) DEFAULT 'open' NOT NULL,
    title VARCHAR(255) NOT NULL,
    detail TEXT NOT NULL,
    context JSON NOT NULL,
    assigned_user_id VARCHAR(36),
    resolution TEXT,
    resolved_by_user_id VARCHAR(36),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_work_exception_responsibility CHECK (responsibility IN ('system_production', 'client_evidence', 'professional_judgment', 'authority')),
    CONSTRAINT ck_work_exception_status CHECK (status IN ('open', 'resolved', 'accepted')),
    CONSTRAINT uq_work_exception_key UNIQUE (professional_work_id, exception_key),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(source_exception_id) REFERENCES deal_production_exceptions (id) ON DELETE SET NULL,
    FOREIGN KEY(assigned_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(resolved_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_work_exceptions_responsibility ON professional_work_exceptions (workspace_id, responsibility, status);

CREATE INDEX ix_work_exceptions_work ON professional_work_exceptions (professional_work_id, status, blocking);

CREATE INDEX ix_work_exceptions_source ON professional_work_exceptions (source_exception_id);

CREATE TABLE professional_work_output_acceptances (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_output_id VARCHAR(36) NOT NULL,
    decision VARCHAR(24) NOT NULL,
    note TEXT NOT NULL,
    reviewed_by_user_id VARCHAR(36) NOT NULL,
    reviewer_role VARCHAR(80) NOT NULL,
    authority_source TEXT NOT NULL,
    decided_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_work_output_acceptance UNIQUE (professional_work_output_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_output_id) REFERENCES professional_work_outputs (id) ON DELETE RESTRICT,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_output_acceptances_output ON professional_work_output_acceptances (professional_work_output_id);

CREATE TABLE document_candidate_fact_sources (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    candidate_fact_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    canonical_node_id VARCHAR(120) NOT NULL,
    page_number INTEGER,
    sheet_name VARCHAR(160),
    table_name VARCHAR(160),
    row_label VARCHAR(160),
    column_label VARCHAR(160),
    cell_range VARCHAR(48),
    bounding_box JSON,
    source_locator JSON NOT NULL,
    quoted_text TEXT NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(candidate_fact_id) REFERENCES document_candidate_facts (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE CASCADE
);

CREATE INDEX ix_candidate_fact_sources_fact ON document_candidate_fact_sources (candidate_fact_id);

CREATE INDEX ix_candidate_fact_sources_document ON document_candidate_fact_sources (deal_document_id);

CREATE TABLE tabular_subject_sources (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    row_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    source_role VARCHAR(24) DEFAULT 'primary' NOT NULL,
    source_locator JSON NOT NULL,
    source_hash VARCHAR(64),
    position INTEGER DEFAULT '0' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_tabular_row_document UNIQUE (row_id, deal_document_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(row_id) REFERENCES tabular_subjects (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE RESTRICT
);

CREATE INDEX ix_tabular_row_sources_row_position ON tabular_subject_sources (row_id, position);

CREATE TABLE tabular_cells (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    row_id VARCHAR(36) NOT NULL,
    column_id VARCHAR(36) NOT NULL,
    value JSON,
    display_value TEXT,
    execution_status VARCHAR(24) DEFAULT 'empty' NOT NULL,
    review_status VARCHAR(24) DEFAULT 'unreviewed' NOT NULL,
    confidence FLOAT,
    basis TEXT,
    provenance_sources JSON NOT NULL,
    error TEXT,
    is_stale BOOLEAN DEFAULT 'false' NOT NULL,
    is_locked BOOLEAN DEFAULT 'false' NOT NULL,
    flag VARCHAR(32),
    assigned_user_id VARCHAR(36),
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    verified_by_user_id VARCHAR(36),
    verified_at TIMESTAMP WITH TIME ZONE,
    revision_number INTEGER DEFAULT '0' NOT NULL,
    promoted_field_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_tabular_cell_row_column UNIQUE (row_id, column_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(row_id) REFERENCES tabular_subjects (id) ON DELETE CASCADE,
    FOREIGN KEY(column_id) REFERENCES tabular_columns (id) ON DELETE CASCADE,
    FOREIGN KEY(assigned_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(verified_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(promoted_field_id) REFERENCES extracted_fields (id) ON DELETE SET NULL
);

CREATE INDEX ix_tabular_cells_review_execution ON tabular_cells (tabular_id, execution_status);

CREATE INDEX ix_tabular_cells_review_status ON tabular_cells (tabular_id, review_status);

CREATE TABLE tabular_run_events (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    run_id VARCHAR(36) NOT NULL,
    sequence INTEGER NOT NULL,
    event_type VARCHAR(64) NOT NULL,
    payload JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_tabular_run_event_sequence UNIQUE (run_id, sequence),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(run_id) REFERENCES tabular_runs (id) ON DELETE CASCADE
);

CREATE INDEX ix_tabular_run_events_run_sequence ON tabular_run_events (run_id, sequence);

CREATE TABLE deal_underwriting_runs (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    status VARCHAR(24) DEFAULT 'running' NOT NULL,
    review_status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    review_note TEXT,
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    source_snapshot JSON NOT NULL,
    assumptions JSON NOT NULL,
    readiness JSON NOT NULL,
    metrics JSON NOT NULL,
    warnings JSON NOT NULL,
    variance_override_reason TEXT,
    model_artifact_id VARCHAR(36),
    production_deliverable_id VARCHAR(36),
    production_version_id VARCHAR(36),
    policy_evaluation_ids JSON NOT NULL,
    error TEXT,
    created_by_user_id VARCHAR(36) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_deal_underwriting_runs_work_scope FOREIGN KEY(professional_work_id, tenant_id, workspace_id) REFERENCES professional_work (id, tenant_id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(model_artifact_id) REFERENCES artifacts (id) ON DELETE SET NULL,
    FOREIGN KEY(production_deliverable_id) REFERENCES deal_production_deliverables (id) ON DELETE SET NULL,
    FOREIGN KEY(production_version_id) REFERENCES production_deliverable_versions (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id)
);

CREATE INDEX ix_underwriting_runs_deal_review ON deal_underwriting_runs (deal_id, review_status);

CREATE INDEX ix_underwriting_runs_tenant_status ON deal_underwriting_runs (tenant_id, status);

CREATE INDEX ix_deal_underwriting_runs_work_owner ON deal_underwriting_runs (professional_work_id);

CREATE INDEX ix_underwriting_runs_deal_created ON deal_underwriting_runs (deal_id, created_at);

CREATE TABLE deliverable_evaluations (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deliverable_version_id VARCHAR(36) NOT NULL,
    evaluation_type VARCHAR(32) NOT NULL,
    evaluator_type VARCHAR(24) NOT NULL,
    evaluator_id VARCHAR(120),
    status VARCHAR(40) DEFAULT 'running' NOT NULL,
    summary TEXT,
    metrics JSON NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deliverable_version_id) REFERENCES production_deliverable_versions (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deliv_evaluations_version ON deliverable_evaluations (deliverable_version_id, evaluation_type);

CREATE INDEX ix_deliv_evaluations_status ON deliverable_evaluations (tenant_id, status);

CREATE TABLE human_review_sessions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deliverable_version_id VARCHAR(36) NOT NULL,
    reviewer_user_id VARCHAR(36) NOT NULL,
    reviewer_role VARCHAR(80) NOT NULL,
    review_layer VARCHAR(32) NOT NULL,
    status VARCHAR(24) DEFAULT 'active' NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    active_started_at TIMESTAMP WITH TIME ZONE,
    paused_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    active_seconds INTEGER DEFAULT '0' NOT NULL,
    cost_rate_per_hour NUMERIC(18, 4),
    cost_currency VARCHAR(3),
    result VARCHAR(32),
    review_note TEXT,
    senior_escalation_required BOOLEAN DEFAULT 'false' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deliverable_version_id) REFERENCES production_deliverable_versions (id) ON DELETE CASCADE,
    FOREIGN KEY(reviewer_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_human_review_version ON human_review_sessions (deliverable_version_id, status);

CREATE INDEX ix_human_review_reviewer ON human_review_sessions (reviewer_user_id, started_at);

CREATE TABLE deliverable_acceptances (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deliverable_version_id VARCHAR(36) NOT NULL,
    decision VARCHAR(32) NOT NULL,
    note TEXT NOT NULL,
    unresolved_findings JSON NOT NULL,
    responsibility_manifest JSON NOT NULL,
    accepted_by_user_id VARCHAR(36) NOT NULL,
    accepted_by_role VARCHAR(80) NOT NULL,
    decided_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deliverable_version_id) REFERENCES production_deliverable_versions (id) ON DELETE CASCADE,
    FOREIGN KEY(accepted_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_deliv_acceptances_version ON deliverable_acceptances (deliverable_version_id, decided_at);

CREATE INDEX ix_deliv_acceptances_tenant_decision ON deliverable_acceptances (tenant_id, decision);

CREATE TABLE production_learning_events (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    property_id VARCHAR(36),
    deliverable_version_id VARCHAR(36),
    event_type VARCHAR(40) NOT NULL,
    source_object_type VARCHAR(64) NOT NULL,
    source_object_id VARCHAR(64) NOT NULL,
    client_scope VARCHAR(24) DEFAULT 'client_only' NOT NULL,
    generalized_use_allowed BOOLEAN DEFAULT 'false' NOT NULL,
    payload JSON NOT NULL,
    source_links JSON NOT NULL,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE SET NULL,
    FOREIGN KEY(deliverable_version_id) REFERENCES production_deliverable_versions (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_prod_learning_property ON production_learning_events (property_id, created_at);

CREATE INDEX ix_prod_learning_source ON production_learning_events (source_object_type, source_object_id);

CREATE INDEX ix_prod_learning_deal_event ON production_learning_events (deal_id, event_type, created_at);

CREATE TABLE professional_work_candidate_fact_sources (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    candidate_fact_id VARCHAR(36) NOT NULL,
    work_evidence_id VARCHAR(36) NOT NULL,
    canonical_node_id VARCHAR(120) NOT NULL,
    source_locator JSON NOT NULL,
    quoted_text TEXT NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(candidate_fact_id) REFERENCES professional_work_candidate_facts (id) ON DELETE CASCADE,
    FOREIGN KEY(work_evidence_id) REFERENCES professional_work_evidence (id) ON DELETE CASCADE
);

CREATE INDEX ix_work_candidate_sources_evidence ON professional_work_candidate_fact_sources (work_evidence_id);

CREATE INDEX ix_work_candidate_sources_fact ON professional_work_candidate_fact_sources (candidate_fact_id);

CREATE TABLE tabular_cell_sources (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    cell_id VARCHAR(36) NOT NULL,
    deal_document_id VARCHAR(36) NOT NULL,
    page_number INTEGER,
    sheet_name VARCHAR(160),
    table_name VARCHAR(160),
    row_label VARCHAR(160),
    column_label VARCHAR(160),
    cell_range VARCHAR(48),
    bounding_box JSON,
    source_locator JSON NOT NULL,
    quoted_text TEXT,
    source_hash VARCHAR(64),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(cell_id) REFERENCES tabular_cells (id) ON DELETE CASCADE,
    FOREIGN KEY(deal_document_id) REFERENCES deal_documents (id) ON DELETE RESTRICT
);

CREATE INDEX ix_tabular_cell_sources_document ON tabular_cell_sources (deal_document_id);

CREATE INDEX ix_tabular_cell_sources_cell ON tabular_cell_sources (cell_id);

CREATE TABLE tabular_cell_revisions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    cell_id VARCHAR(36) NOT NULL,
    revision_number INTEGER NOT NULL,
    previous_value JSON,
    value JSON,
    reason TEXT NOT NULL,
    changed_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_tabular_cell_revision UNIQUE (cell_id, revision_number),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(cell_id) REFERENCES tabular_cells (id) ON DELETE CASCADE,
    FOREIGN KEY(changed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_tabular_cell_revisions_cell ON tabular_cell_revisions (cell_id, revision_number);

CREATE TABLE tabular_comments (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    tabular_id VARCHAR(36) NOT NULL,
    row_id VARCHAR(36),
    column_id VARCHAR(36),
    cell_id VARCHAR(36),
    body TEXT NOT NULL,
    status VARCHAR(16) DEFAULT 'open' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    resolved_by_user_id VARCHAR(36),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE CASCADE,
    FOREIGN KEY(row_id) REFERENCES tabular_subjects (id) ON DELETE CASCADE,
    FOREIGN KEY(column_id) REFERENCES tabular_columns (id) ON DELETE CASCADE,
    FOREIGN KEY(cell_id) REFERENCES tabular_cells (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id),
    FOREIGN KEY(resolved_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_tabular_comments_review_status ON tabular_comments (tabular_id, status);

CREATE TABLE deal_underwriting_scenarios (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36),
    underwriting_run_id VARCHAR(36) NOT NULL,
    scenario_name VARCHAR(32) NOT NULL,
    assumptions JSON NOT NULL,
    metrics JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_underwriting_run_scenario UNIQUE (underwriting_run_id, scenario_name),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(underwriting_run_id) REFERENCES deal_underwriting_runs (id) ON DELETE CASCADE
);

CREATE INDEX ix_underwriting_scenarios_deal ON deal_underwriting_scenarios (deal_id, scenario_name);

CREATE TABLE deal_decision_packages (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    underwriting_run_id VARCHAR(36),
    decision_gate_type VARCHAR(40) DEFAULT 'final' NOT NULL,
    authority_policy_version_id VARCHAR(36),
    authority_rule_id VARCHAR(36),
    authority_snapshot JSON NOT NULL,
    supporting_deal_document_ids JSON NOT NULL,
    supporting_deliverable_ids JSON NOT NULL,
    status VARCHAR(32) DEFAULT 'draft' NOT NULL,
    recommendation VARCHAR(24) NOT NULL,
    executive_summary TEXT NOT NULL,
    investment_thesis JSON NOT NULL,
    key_risks JSON NOT NULL,
    conditions JSON NOT NULL,
    memo_artifact_id VARCHAR(36),
    underwriting_memo_artifact_id VARCHAR(36),
    production_deliverable_id VARCHAR(36),
    production_version_id VARCHAR(36),
    policy_evaluation_ids JSON NOT NULL,
    error TEXT,
    submitted_by_user_id VARCHAR(36) NOT NULL,
    submitted_at TIMESTAMP WITH TIME ZONE,
    finalized_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_decision_package_run_gate UNIQUE (deal_id, underwriting_run_id, decision_gate_type),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(underwriting_run_id) REFERENCES deal_underwriting_runs (id) ON DELETE SET NULL,
    FOREIGN KEY(authority_policy_version_id) REFERENCES firm_policy_versions (id) ON DELETE RESTRICT,
    FOREIGN KEY(authority_rule_id) REFERENCES firm_policy_rules (id) ON DELETE RESTRICT,
    FOREIGN KEY(memo_artifact_id) REFERENCES artifacts (id) ON DELETE SET NULL,
    FOREIGN KEY(underwriting_memo_artifact_id) REFERENCES artifacts (id) ON DELETE SET NULL,
    FOREIGN KEY(production_deliverable_id) REFERENCES deal_production_deliverables (id) ON DELETE SET NULL,
    FOREIGN KEY(production_version_id) REFERENCES production_deliverable_versions (id) ON DELETE SET NULL,
    FOREIGN KEY(submitted_by_user_id) REFERENCES users (id)
);

CREATE INDEX ix_decision_packages_deal_created ON deal_decision_packages (deal_id, created_at);

CREATE INDEX ix_decision_packages_tenant_status ON deal_decision_packages (tenant_id, status);

CREATE TABLE evaluation_findings (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deliverable_version_id VARCHAR(36) NOT NULL,
    evaluation_id VARCHAR(36),
    severity VARCHAR(2) NOT NULL,
    category VARCHAR(64) NOT NULL,
    status VARCHAR(24) DEFAULT 'open' NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT NOT NULL,
    affected_object_type VARCHAR(64),
    affected_object_id VARCHAR(64),
    affected_path VARCHAR(500),
    source_links JSON NOT NULL,
    economic_impact JSON NOT NULL,
    detected_by VARCHAR(24) NOT NULL,
    was_escalated BOOLEAN DEFAULT 'false' NOT NULL,
    escaped_delivery BOOLEAN DEFAULT 'false' NOT NULL,
    root_cause VARCHAR(120),
    preventability TEXT,
    assigned_user_id VARCHAR(36),
    resolution TEXT,
    resolved_by_user_id VARCHAR(36),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deliverable_version_id) REFERENCES production_deliverable_versions (id) ON DELETE CASCADE,
    FOREIGN KEY(evaluation_id) REFERENCES deliverable_evaluations (id) ON DELETE SET NULL,
    FOREIGN KEY(assigned_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(resolved_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_eval_findings_assignee ON evaluation_findings (assigned_user_id, status);

CREATE INDEX ix_eval_findings_severity_escape ON evaluation_findings (tenant_id, severity, escaped_delivery);

CREATE INDEX ix_eval_findings_version_status ON evaluation_findings (deliverable_version_id, status);

CREATE TABLE property_surveillance_reviews (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    performance_period_id VARCHAR(36) NOT NULL,
    baseline_deal_id VARCHAR(36) NOT NULL,
    baseline_underwriting_run_id VARCHAR(36) NOT NULL,
    status VARCHAR(32) NOT NULL,
    comparison JSON NOT NULL,
    exceptions JSON NOT NULL,
    covenant_result_ids JSON NOT NULL,
    requires_reunderwriting BOOLEAN DEFAULT 'false' NOT NULL,
    recommended_deal_type VARCHAR(32),
    production_deliverable_id VARCHAR(36),
    production_version_id VARCHAR(36),
    triggered_deal_id VARCHAR(36),
    reviewed_by_user_id VARCHAR(36),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_property_surveillance_baseline UNIQUE (performance_period_id, baseline_underwriting_run_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE CASCADE,
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE RESTRICT,
    FOREIGN KEY(performance_period_id) REFERENCES property_performance_periods (id) ON DELETE RESTRICT,
    FOREIGN KEY(baseline_deal_id) REFERENCES deals (id) ON DELETE RESTRICT,
    FOREIGN KEY(baseline_underwriting_run_id) REFERENCES deal_underwriting_runs (id) ON DELETE RESTRICT,
    FOREIGN KEY(production_deliverable_id) REFERENCES deal_production_deliverables (id) ON DELETE SET NULL,
    FOREIGN KEY(production_version_id) REFERENCES production_deliverable_versions (id) ON DELETE SET NULL,
    FOREIGN KEY(triggered_deal_id) REFERENCES deals (id) ON DELETE SET NULL,
    FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_property_surveillance_timeline ON property_surveillance_reviews (property_id, created_at);

CREATE INDEX ix_property_surveillance_trigger ON property_surveillance_reviews (workspace_id, requires_reunderwriting);

CREATE TABLE professional_work_components (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    professional_work_id VARCHAR(36) NOT NULL,
    component_type VARCHAR(40) NOT NULL,
    work_document_interpretation_run_id VARCHAR(36),
    document_interpretation_run_id VARCHAR(36),
    tabular_id VARCHAR(36),
    analysis_run_id VARCHAR(36),
    valuation_run_id VARCHAR(36),
    diligence_issue_id VARCHAR(36),
    deliverable_id VARCHAR(36),
    work_output_id VARCHAR(36),
    role VARCHAR(24) DEFAULT 'primary' NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_work_component_one_target CHECK ((CASE WHEN work_document_interpretation_run_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN document_interpretation_run_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN tabular_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN analysis_run_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN valuation_run_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN diligence_issue_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN deliverable_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN work_output_id IS NOT NULL THEN 1 ELSE 0 END) = 1),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(professional_work_id) REFERENCES professional_work (id) ON DELETE CASCADE,
    FOREIGN KEY(work_document_interpretation_run_id) REFERENCES professional_work_document_interpretation_runs (id) ON DELETE RESTRICT,
    FOREIGN KEY(document_interpretation_run_id) REFERENCES deal_document_interpretation_runs (id) ON DELETE RESTRICT,
    FOREIGN KEY(tabular_id) REFERENCES tabular_tables (id) ON DELETE RESTRICT,
    FOREIGN KEY(analysis_run_id) REFERENCES deal_underwriting_runs (id) ON DELETE RESTRICT,
    FOREIGN KEY(valuation_run_id) REFERENCES deal_valuation_runs (id) ON DELETE RESTRICT,
    FOREIGN KEY(diligence_issue_id) REFERENCES deal_diligence_issues (id) ON DELETE RESTRICT,
    FOREIGN KEY(deliverable_id) REFERENCES deal_production_deliverables (id) ON DELETE RESTRICT,
    FOREIGN KEY(work_output_id) REFERENCES professional_work_outputs (id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_work_components_interpretation ON professional_work_components (document_interpretation_run_id);

CREATE INDEX ix_work_components_tabular ON professional_work_components (tabular_id);

CREATE INDEX ix_work_components_analysis ON professional_work_components (analysis_run_id);

CREATE INDEX ix_work_components_valuation ON professional_work_components (valuation_run_id);

CREATE INDEX ix_work_components_work_interpretation ON professional_work_components (work_document_interpretation_run_id);

CREATE INDEX ix_work_components_issue ON professional_work_components (diligence_issue_id);

CREATE INDEX ix_work_components_deliverable ON professional_work_components (deliverable_id);

CREATE INDEX ix_work_components_work ON professional_work_components (professional_work_id, component_type);

CREATE INDEX ix_work_components_output ON professional_work_components (work_output_id);

CREATE TABLE deal_approval_checkpoints (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    decision_package_id VARCHAR(36) NOT NULL,
    sequence INTEGER NOT NULL,
    authority_checkpoint_code VARCHAR(80),
    name VARCHAR(160) NOT NULL,
    required_role VARCHAR(80),
    assigned_user_id VARCHAR(36),
    status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    decision_note TEXT,
    conditions JSON NOT NULL,
    decided_by_user_id VARCHAR(36),
    decided_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_decision_package_checkpoint_sequence UNIQUE (decision_package_id, sequence),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(decision_package_id) REFERENCES deal_decision_packages (id) ON DELETE CASCADE,
    FOREIGN KEY(assigned_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(decided_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_approval_checkpoints_package ON deal_approval_checkpoints (decision_package_id, status);

CREATE INDEX ix_approval_checkpoints_assignee ON deal_approval_checkpoints (assigned_user_id, status);

CREATE TABLE deal_investment_decisions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    decision_package_id VARCHAR(36) NOT NULL,
    underwriting_run_id VARCHAR(36),
    decision_gate_type VARCHAR(40) DEFAULT 'final' NOT NULL,
    authority_policy_version_id VARCHAR(36),
    authority_rule_id VARCHAR(36),
    authority_mode VARCHAR(40),
    authority_snapshot JSON NOT NULL,
    authority_participant_user_ids JSON NOT NULL,
    recorded_by_user_id VARCHAR(36),
    decision VARCHAR(24) NOT NULL,
    rationale TEXT NOT NULL,
    conditions JSON NOT NULL,
    decided_by_user_id VARCHAR(36) NOT NULL,
    decided_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    UNIQUE (decision_package_id),
    FOREIGN KEY(decision_package_id) REFERENCES deal_decision_packages (id) ON DELETE CASCADE,
    FOREIGN KEY(underwriting_run_id) REFERENCES deal_underwriting_runs (id) ON DELETE SET NULL,
    FOREIGN KEY(authority_policy_version_id) REFERENCES firm_policy_versions (id) ON DELETE RESTRICT,
    FOREIGN KEY(authority_rule_id) REFERENCES firm_policy_rules (id) ON DELETE RESTRICT,
    FOREIGN KEY(recorded_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY(decided_by_user_id) REFERENCES users (id)
);

CREATE INDEX ix_investment_decisions_tenant ON deal_investment_decisions (tenant_id, decision);

CREATE INDEX ix_investment_decisions_deal ON deal_investment_decisions (deal_id, decided_at);

CREATE TABLE production_corrections (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deliverable_version_id VARCHAR(36) NOT NULL,
    finding_id VARCHAR(36),
    target_type VARCHAR(64) NOT NULL,
    target_id VARCHAR(64),
    target_path VARCHAR(500),
    previous_value JSON NOT NULL,
    corrected_value JSON NOT NULL,
    reason TEXT NOT NULL,
    root_cause VARCHAR(120),
    prevention_candidate TEXT,
    corrected_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deliverable_version_id) REFERENCES production_deliverable_versions (id) ON DELETE CASCADE,
    FOREIGN KEY(finding_id) REFERENCES evaluation_findings (id) ON DELETE SET NULL,
    FOREIGN KEY(corrected_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_prod_corrections_version ON production_corrections (deliverable_version_id, created_at);

CREATE INDEX ix_prod_corrections_finding ON production_corrections (finding_id);

CREATE TABLE deal_policy_evaluations (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    policy_version_id VARCHAR(36) NOT NULL,
    underwriting_run_id VARCHAR(36),
    decision_package_id VARCHAR(36),
    deliverable_version_id VARCHAR(36),
    status VARCHAR(40) NOT NULL,
    context_snapshot JSON NOT NULL,
    results JSON NOT NULL,
    evaluated_by VARCHAR(24) DEFAULT 'policy_engine' NOT NULL,
    evaluated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_by_user_id VARCHAR(36),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(policy_version_id) REFERENCES firm_policy_versions (id) ON DELETE RESTRICT,
    FOREIGN KEY(underwriting_run_id) REFERENCES deal_underwriting_runs (id) ON DELETE SET NULL,
    FOREIGN KEY(decision_package_id) REFERENCES deal_decision_packages (id) ON DELETE SET NULL,
    FOREIGN KEY(deliverable_version_id) REFERENCES production_deliverable_versions (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deal_policy_eval_run ON deal_policy_evaluations (underwriting_run_id, status);

CREATE INDEX ix_deal_policy_eval_package ON deal_policy_evaluations (decision_package_id, status);

CREATE INDEX ix_deal_policy_eval_deal ON deal_policy_evaluations (deal_id, evaluated_at);

CREATE TABLE property_lifecycle_deal_links (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    from_deal_id VARCHAR(36) NOT NULL,
    to_deal_id VARCHAR(36) NOT NULL,
    surveillance_review_id VARCHAR(36),
    link_type VARCHAR(40) NOT NULL,
    reason TEXT NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_property_lifecycle_deal_link UNIQUE (from_deal_id, to_deal_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE CASCADE,
    FOREIGN KEY(from_deal_id) REFERENCES deals (id) ON DELETE RESTRICT,
    FOREIGN KEY(to_deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(surveillance_review_id) REFERENCES property_surveillance_reviews (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_property_lifecycle_links ON property_lifecycle_deal_links (property_id, created_at);

CREATE TABLE deal_underwriting_precedents (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    property_id VARCHAR(36),
    underwriting_run_id VARCHAR(36) NOT NULL,
    decision_package_id VARCHAR(36) NOT NULL,
    investment_decision_id VARCHAR(36) NOT NULL,
    model_artifact_id VARCHAR(36),
    memo_artifact_id VARCHAR(36),
    property_name VARCHAR(255),
    asset_class VARCHAR(40),
    city VARCHAR(120),
    region VARCHAR(120),
    country_code VARCHAR(2),
    gross_leasable_area NUMERIC(18, 4),
    area_unit VARCHAR(8),
    deal_name VARCHAR(255) NOT NULL,
    deal_type VARCHAR(32) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    purchase_price NUMERIC(24, 6),
    as_of_date DATE,
    recommendation VARCHAR(24) NOT NULL,
    decision VARCHAR(24) NOT NULL,
    rationale TEXT NOT NULL,
    conditions JSON NOT NULL,
    investment_thesis JSON NOT NULL,
    key_risks JSON NOT NULL,
    assumptions JSON NOT NULL,
    base_metrics JSON NOT NULL,
    downside_metrics JSON NOT NULL,
    upside_metrics JSON NOT NULL,
    source_snapshot JSON NOT NULL,
    decided_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(property_id) REFERENCES properties (id) ON DELETE SET NULL,
    FOREIGN KEY(underwriting_run_id) REFERENCES deal_underwriting_runs (id),
    FOREIGN KEY(decision_package_id) REFERENCES deal_decision_packages (id),
    UNIQUE (investment_decision_id),
    FOREIGN KEY(investment_decision_id) REFERENCES deal_investment_decisions (id),
    FOREIGN KEY(model_artifact_id) REFERENCES artifacts (id) ON DELETE SET NULL,
    FOREIGN KEY(memo_artifact_id) REFERENCES artifacts (id) ON DELETE SET NULL
);

CREATE INDEX ix_underwriting_precedents_tenant_location ON deal_underwriting_precedents (tenant_id, country_code, region, city);

CREATE INDEX ix_underwriting_precedents_workspace_decided ON deal_underwriting_precedents (workspace_id, decided_at);

CREATE INDEX ix_underwriting_precedents_tenant_asset_decision ON deal_underwriting_precedents (tenant_id, asset_class, decision);

CREATE TABLE deal_policy_exceptions (
    id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    workspace_id VARCHAR(36) NOT NULL,
    deal_id VARCHAR(36) NOT NULL,
    policy_evaluation_id VARCHAR(36) NOT NULL,
    policy_rule_id VARCHAR(36) NOT NULL,
    status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    rationale TEXT NOT NULL,
    requested_by_user_id VARCHAR(36) NOT NULL,
    decided_by_user_id VARCHAR(36),
    decision_note TEXT,
    decided_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_deal_policy_exception_rule UNIQUE (policy_evaluation_id, policy_rule_id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id),
    FOREIGN KEY(deal_id) REFERENCES deals (id) ON DELETE CASCADE,
    FOREIGN KEY(policy_evaluation_id) REFERENCES deal_policy_evaluations (id) ON DELETE CASCADE,
    FOREIGN KEY(policy_rule_id) REFERENCES firm_policy_rules (id) ON DELETE RESTRICT,
    FOREIGN KEY(requested_by_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY(decided_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_deal_policy_exceptions_status ON deal_policy_exceptions (workspace_id, status);

ALTER TABLE activity_log ENABLE ROW LEVEL SECURITY;

ALTER TABLE activity_log FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS activity_log_tenant_isolation ON activity_log;

CREATE POLICY activity_log_tenant_isolation ON activity_log FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS activity_log_admin_bypass ON activity_log;

DROP POLICY IF EXISTS activity_log_worker_access ON activity_log;

CREATE POLICY activity_log_worker_access ON activity_log FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE agent_consultations ENABLE ROW LEVEL SECURITY;

ALTER TABLE agent_consultations FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS agent_consultations_tenant_isolation ON agent_consultations;

CREATE POLICY agent_consultations_tenant_isolation ON agent_consultations FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS agent_consultations_admin_bypass ON agent_consultations;

DROP POLICY IF EXISTS agent_consultations_worker_access ON agent_consultations;

CREATE POLICY agent_consultations_worker_access ON agent_consultations FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE api_keys ENABLE ROW LEVEL SECURITY;

ALTER TABLE api_keys FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS api_keys_tenant_isolation ON api_keys;

CREATE POLICY api_keys_tenant_isolation ON api_keys FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS api_keys_admin_bypass ON api_keys;

DROP POLICY IF EXISTS api_keys_worker_access ON api_keys;

CREATE POLICY api_keys_worker_access ON api_keys FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS api_keys_identity_lookup ON api_keys;

CREATE POLICY api_keys_identity_lookup ON api_keys FOR SELECT USING (current_user = 'cyrenza_identity');

ALTER TABLE artifact_provenance ENABLE ROW LEVEL SECURITY;

ALTER TABLE artifact_provenance FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS artifact_provenance_tenant_isolation ON artifact_provenance;

CREATE POLICY artifact_provenance_tenant_isolation ON artifact_provenance FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS artifact_provenance_admin_bypass ON artifact_provenance;

DROP POLICY IF EXISTS artifact_provenance_worker_access ON artifact_provenance;

CREATE POLICY artifact_provenance_worker_access ON artifact_provenance FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE artifact_templates ENABLE ROW LEVEL SECURITY;

ALTER TABLE artifact_templates FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS artifact_templates_tenant_isolation ON artifact_templates;

CREATE POLICY artifact_templates_tenant_isolation ON artifact_templates FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS artifact_templates_admin_bypass ON artifact_templates;

DROP POLICY IF EXISTS artifact_templates_worker_access ON artifact_templates;

CREATE POLICY artifact_templates_worker_access ON artifact_templates FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE artifacts ENABLE ROW LEVEL SECURITY;

ALTER TABLE artifacts FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS artifacts_tenant_isolation ON artifacts;

CREATE POLICY artifacts_tenant_isolation ON artifacts FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS artifacts_admin_bypass ON artifacts;

DROP POLICY IF EXISTS artifacts_worker_access ON artifacts;

CREATE POLICY artifacts_worker_access ON artifacts FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE connector_configs ENABLE ROW LEVEL SECURITY;

ALTER TABLE connector_configs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS connector_configs_tenant_isolation ON connector_configs;

CREATE POLICY connector_configs_tenant_isolation ON connector_configs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS connector_configs_admin_bypass ON connector_configs;

DROP POLICY IF EXISTS connector_configs_worker_access ON connector_configs;

CREATE POLICY connector_configs_worker_access ON connector_configs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS connector_configs_platform_access ON connector_configs;

CREATE POLICY connector_configs_platform_access ON connector_configs FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE connector_sync_logs ENABLE ROW LEVEL SECURITY;

ALTER TABLE connector_sync_logs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS connector_sync_logs_tenant_isolation ON connector_sync_logs;

CREATE POLICY connector_sync_logs_tenant_isolation ON connector_sync_logs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS connector_sync_logs_admin_bypass ON connector_sync_logs;

DROP POLICY IF EXISTS connector_sync_logs_worker_access ON connector_sync_logs;

CREATE POLICY connector_sync_logs_worker_access ON connector_sync_logs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS connector_sync_logs_platform_access ON connector_sync_logs;

CREATE POLICY connector_sync_logs_platform_access ON connector_sync_logs FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;

ALTER TABLE conversations FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS conversations_tenant_isolation ON conversations;

CREATE POLICY conversations_tenant_isolation ON conversations FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS conversations_admin_bypass ON conversations;

DROP POLICY IF EXISTS conversations_worker_access ON conversations;

CREATE POLICY conversations_worker_access ON conversations FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_documents ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_documents FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_documents_tenant_isolation ON deal_documents;

CREATE POLICY deal_documents_tenant_isolation ON deal_documents FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_documents_admin_bypass ON deal_documents;

DROP POLICY IF EXISTS deal_documents_worker_access ON deal_documents;

CREATE POLICY deal_documents_worker_access ON deal_documents FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_critical_dates ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_critical_dates FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_critical_dates_tenant_isolation ON deal_critical_dates;

CREATE POLICY deal_critical_dates_tenant_isolation ON deal_critical_dates FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_critical_dates_admin_bypass ON deal_critical_dates;

DROP POLICY IF EXISTS deal_critical_dates_worker_access ON deal_critical_dates;

CREATE POLICY deal_critical_dates_worker_access ON deal_critical_dates FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_document_extraction_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_document_extraction_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_document_extraction_runs_tenant_isolation ON deal_document_extraction_runs;

CREATE POLICY deal_document_extraction_runs_tenant_isolation ON deal_document_extraction_runs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_document_extraction_runs_admin_bypass ON deal_document_extraction_runs;

DROP POLICY IF EXISTS deal_document_extraction_runs_worker_access ON deal_document_extraction_runs;

CREATE POLICY deal_document_extraction_runs_worker_access ON deal_document_extraction_runs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_document_interpretation_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_document_interpretation_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_document_interpretation_runs_tenant_isolation ON deal_document_interpretation_runs;

CREATE POLICY deal_document_interpretation_runs_tenant_isolation ON deal_document_interpretation_runs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_document_interpretation_runs_admin_bypass ON deal_document_interpretation_runs;

DROP POLICY IF EXISTS deal_document_interpretation_runs_worker_access ON deal_document_interpretation_runs;

CREATE POLICY deal_document_interpretation_runs_worker_access ON deal_document_interpretation_runs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_document_relationships ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_document_relationships FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_document_relationships_tenant_isolation ON deal_document_relationships;

CREATE POLICY deal_document_relationships_tenant_isolation ON deal_document_relationships FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_document_relationships_admin_bypass ON deal_document_relationships;

DROP POLICY IF EXISTS deal_document_relationships_worker_access ON deal_document_relationships;

CREATE POLICY deal_document_relationships_worker_access ON deal_document_relationships FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_intake_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_intake_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_intake_events_tenant_isolation ON deal_intake_events;

CREATE POLICY deal_intake_events_tenant_isolation ON deal_intake_events FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_intake_events_admin_bypass ON deal_intake_events;

DROP POLICY IF EXISTS deal_intake_events_worker_access ON deal_intake_events;

CREATE POLICY deal_intake_events_worker_access ON deal_intake_events FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_intake_files ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_intake_files FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_intake_files_tenant_isolation ON deal_intake_files;

CREATE POLICY deal_intake_files_tenant_isolation ON deal_intake_files FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_intake_files_admin_bypass ON deal_intake_files;

DROP POLICY IF EXISTS deal_intake_files_worker_access ON deal_intake_files;

CREATE POLICY deal_intake_files_worker_access ON deal_intake_files FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_intakes ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_intakes FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_intakes_tenant_isolation ON deal_intakes;

CREATE POLICY deal_intakes_tenant_isolation ON deal_intakes FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_intakes_admin_bypass ON deal_intakes;

DROP POLICY IF EXISTS deal_intakes_worker_access ON deal_intakes;

CREATE POLICY deal_intakes_worker_access ON deal_intakes FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_origins ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_origins FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_origins_tenant_isolation ON deal_origins;

CREATE POLICY deal_origins_tenant_isolation ON deal_origins FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_origins_admin_bypass ON deal_origins;

DROP POLICY IF EXISTS deal_origins_worker_access ON deal_origins;

CREATE POLICY deal_origins_worker_access ON deal_origins FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_participants ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_participants FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_participants_tenant_isolation ON deal_participants;

CREATE POLICY deal_participants_tenant_isolation ON deal_participants FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_participants_admin_bypass ON deal_participants;

DROP POLICY IF EXISTS deal_participants_worker_access ON deal_participants;

CREATE POLICY deal_participants_worker_access ON deal_participants FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_policy_evaluations ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_policy_evaluations FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_policy_evaluations_tenant_isolation ON deal_policy_evaluations;

CREATE POLICY deal_policy_evaluations_tenant_isolation ON deal_policy_evaluations FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_policy_evaluations_admin_bypass ON deal_policy_evaluations;

DROP POLICY IF EXISTS deal_policy_evaluations_worker_access ON deal_policy_evaluations;

CREATE POLICY deal_policy_evaluations_worker_access ON deal_policy_evaluations FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_policy_exceptions ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_policy_exceptions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_policy_exceptions_tenant_isolation ON deal_policy_exceptions;

CREATE POLICY deal_policy_exceptions_tenant_isolation ON deal_policy_exceptions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_policy_exceptions_admin_bypass ON deal_policy_exceptions;

DROP POLICY IF EXISTS deal_policy_exceptions_worker_access ON deal_policy_exceptions;

CREATE POLICY deal_policy_exceptions_worker_access ON deal_policy_exceptions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_production_exceptions ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_production_exceptions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_production_exceptions_tenant_isolation ON deal_production_exceptions;

CREATE POLICY deal_production_exceptions_tenant_isolation ON deal_production_exceptions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_production_exceptions_admin_bypass ON deal_production_exceptions;

DROP POLICY IF EXISTS deal_production_exceptions_worker_access ON deal_production_exceptions;

CREATE POLICY deal_production_exceptions_worker_access ON deal_production_exceptions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_production_deliverables ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_production_deliverables FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_production_deliverables_tenant_isolation ON deal_production_deliverables;

CREATE POLICY deal_production_deliverables_tenant_isolation ON deal_production_deliverables FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_production_deliverables_admin_bypass ON deal_production_deliverables;

DROP POLICY IF EXISTS deal_production_deliverables_worker_access ON deal_production_deliverables;

CREATE POLICY deal_production_deliverables_worker_access ON deal_production_deliverables FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_property_links ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_property_links FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_property_links_tenant_isolation ON deal_property_links;

CREATE POLICY deal_property_links_tenant_isolation ON deal_property_links FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_property_links_admin_bypass ON deal_property_links;

DROP POLICY IF EXISTS deal_property_links_worker_access ON deal_property_links;

CREATE POLICY deal_property_links_worker_access ON deal_property_links FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_diligence_issues ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_diligence_issues FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_diligence_issues_tenant_isolation ON deal_diligence_issues;

CREATE POLICY deal_diligence_issues_tenant_isolation ON deal_diligence_issues FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_diligence_issues_admin_bypass ON deal_diligence_issues;

DROP POLICY IF EXISTS deal_diligence_issues_worker_access ON deal_diligence_issues;

CREATE POLICY deal_diligence_issues_worker_access ON deal_diligence_issues FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_approval_checkpoints ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_approval_checkpoints FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_approval_checkpoints_tenant_isolation ON deal_approval_checkpoints;

CREATE POLICY deal_approval_checkpoints_tenant_isolation ON deal_approval_checkpoints FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_approval_checkpoints_admin_bypass ON deal_approval_checkpoints;

DROP POLICY IF EXISTS deal_approval_checkpoints_worker_access ON deal_approval_checkpoints;

CREATE POLICY deal_approval_checkpoints_worker_access ON deal_approval_checkpoints FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_decision_packages ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_decision_packages FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_decision_packages_tenant_isolation ON deal_decision_packages;

CREATE POLICY deal_decision_packages_tenant_isolation ON deal_decision_packages FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_decision_packages_admin_bypass ON deal_decision_packages;

DROP POLICY IF EXISTS deal_decision_packages_worker_access ON deal_decision_packages;

CREATE POLICY deal_decision_packages_worker_access ON deal_decision_packages FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_investment_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_investment_decisions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_investment_decisions_tenant_isolation ON deal_investment_decisions;

CREATE POLICY deal_investment_decisions_tenant_isolation ON deal_investment_decisions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_investment_decisions_admin_bypass ON deal_investment_decisions;

DROP POLICY IF EXISTS deal_investment_decisions_worker_access ON deal_investment_decisions;

CREATE POLICY deal_investment_decisions_worker_access ON deal_investment_decisions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_review_table_rows ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_review_table_rows FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_review_table_rows_tenant_isolation ON deal_review_table_rows;

CREATE POLICY deal_review_table_rows_tenant_isolation ON deal_review_table_rows FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_review_table_rows_admin_bypass ON deal_review_table_rows;

DROP POLICY IF EXISTS deal_review_table_rows_worker_access ON deal_review_table_rows;

CREATE POLICY deal_review_table_rows_worker_access ON deal_review_table_rows FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_cell_revisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_cell_revisions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_cell_revisions_tenant_isolation ON tabular_cell_revisions;

CREATE POLICY tabular_cell_revisions_tenant_isolation ON tabular_cell_revisions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_cell_revisions_admin_bypass ON tabular_cell_revisions;

DROP POLICY IF EXISTS tabular_cell_revisions_worker_access ON tabular_cell_revisions;

CREATE POLICY tabular_cell_revisions_worker_access ON tabular_cell_revisions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_cell_sources ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_cell_sources FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_cell_sources_tenant_isolation ON tabular_cell_sources;

CREATE POLICY tabular_cell_sources_tenant_isolation ON tabular_cell_sources FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_cell_sources_admin_bypass ON tabular_cell_sources;

DROP POLICY IF EXISTS tabular_cell_sources_worker_access ON tabular_cell_sources;

CREATE POLICY tabular_cell_sources_worker_access ON tabular_cell_sources FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_cells ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_cells FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_cells_tenant_isolation ON tabular_cells;

CREATE POLICY tabular_cells_tenant_isolation ON tabular_cells FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_cells_admin_bypass ON tabular_cells;

DROP POLICY IF EXISTS tabular_cells_worker_access ON tabular_cells;

CREATE POLICY tabular_cells_worker_access ON tabular_cells FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_columns ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_columns FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_columns_tenant_isolation ON tabular_columns;

CREATE POLICY tabular_columns_tenant_isolation ON tabular_columns FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_columns_admin_bypass ON tabular_columns;

DROP POLICY IF EXISTS tabular_columns_worker_access ON tabular_columns;

CREATE POLICY tabular_columns_worker_access ON tabular_columns FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_comments ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_comments FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_comments_tenant_isolation ON tabular_comments;

CREATE POLICY tabular_comments_tenant_isolation ON tabular_comments FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_comments_admin_bypass ON tabular_comments;

DROP POLICY IF EXISTS tabular_comments_worker_access ON tabular_comments;

CREATE POLICY tabular_comments_worker_access ON tabular_comments FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_activity ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_activity FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_activity_tenant_isolation ON tabular_activity;

CREATE POLICY tabular_activity_tenant_isolation ON tabular_activity FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_activity_admin_bypass ON tabular_activity;

DROP POLICY IF EXISTS tabular_activity_worker_access ON tabular_activity;

CREATE POLICY tabular_activity_worker_access ON tabular_activity FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_tables ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_tables FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_tables_tenant_isolation ON tabular_tables;

CREATE POLICY tabular_tables_tenant_isolation ON tabular_tables FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_tables_admin_bypass ON tabular_tables;

DROP POLICY IF EXISTS tabular_tables_worker_access ON tabular_tables;

CREATE POLICY tabular_tables_worker_access ON tabular_tables FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_subject_sources ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_subject_sources FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_subject_sources_tenant_isolation ON tabular_subject_sources;

CREATE POLICY tabular_subject_sources_tenant_isolation ON tabular_subject_sources FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_subject_sources_admin_bypass ON tabular_subject_sources;

DROP POLICY IF EXISTS tabular_subject_sources_worker_access ON tabular_subject_sources;

CREATE POLICY tabular_subject_sources_worker_access ON tabular_subject_sources FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_run_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_run_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_run_events_tenant_isolation ON tabular_run_events;

CREATE POLICY tabular_run_events_tenant_isolation ON tabular_run_events FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_run_events_admin_bypass ON tabular_run_events;

DROP POLICY IF EXISTS tabular_run_events_worker_access ON tabular_run_events;

CREATE POLICY tabular_run_events_worker_access ON tabular_run_events FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_runs_tenant_isolation ON tabular_runs;

CREATE POLICY tabular_runs_tenant_isolation ON tabular_runs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_runs_admin_bypass ON tabular_runs;

DROP POLICY IF EXISTS tabular_runs_worker_access ON tabular_runs;

CREATE POLICY tabular_runs_worker_access ON tabular_runs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tabular_subjects ENABLE ROW LEVEL SECURITY;

ALTER TABLE tabular_subjects FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tabular_subjects_tenant_isolation ON tabular_subjects;

CREATE POLICY tabular_subjects_tenant_isolation ON tabular_subjects FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tabular_subjects_admin_bypass ON tabular_subjects;

DROP POLICY IF EXISTS tabular_subjects_worker_access ON tabular_subjects;

CREATE POLICY tabular_subjects_worker_access ON tabular_subjects FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_underwriting_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_underwriting_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_underwriting_runs_tenant_isolation ON deal_underwriting_runs;

CREATE POLICY deal_underwriting_runs_tenant_isolation ON deal_underwriting_runs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_underwriting_runs_admin_bypass ON deal_underwriting_runs;

DROP POLICY IF EXISTS deal_underwriting_runs_worker_access ON deal_underwriting_runs;

CREATE POLICY deal_underwriting_runs_worker_access ON deal_underwriting_runs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_underwriting_precedents ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_underwriting_precedents FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_underwriting_precedents_tenant_isolation ON deal_underwriting_precedents;

CREATE POLICY deal_underwriting_precedents_tenant_isolation ON deal_underwriting_precedents FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_underwriting_precedents_admin_bypass ON deal_underwriting_precedents;

DROP POLICY IF EXISTS deal_underwriting_precedents_worker_access ON deal_underwriting_precedents;

CREATE POLICY deal_underwriting_precedents_worker_access ON deal_underwriting_precedents FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_underwriting_scenarios ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_underwriting_scenarios FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_underwriting_scenarios_tenant_isolation ON deal_underwriting_scenarios;

CREATE POLICY deal_underwriting_scenarios_tenant_isolation ON deal_underwriting_scenarios FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_underwriting_scenarios_admin_bypass ON deal_underwriting_scenarios;

DROP POLICY IF EXISTS deal_underwriting_scenarios_worker_access ON deal_underwriting_scenarios;

CREATE POLICY deal_underwriting_scenarios_worker_access ON deal_underwriting_scenarios FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_valuation_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_valuation_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_valuation_runs_tenant_isolation ON deal_valuation_runs;

CREATE POLICY deal_valuation_runs_tenant_isolation ON deal_valuation_runs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_valuation_runs_admin_bypass ON deal_valuation_runs;

DROP POLICY IF EXISTS deal_valuation_runs_worker_access ON deal_valuation_runs;

CREATE POLICY deal_valuation_runs_worker_access ON deal_valuation_runs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deal_variances ENABLE ROW LEVEL SECURITY;

ALTER TABLE deal_variances FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deal_variances_tenant_isolation ON deal_variances;

CREATE POLICY deal_variances_tenant_isolation ON deal_variances FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deal_variances_admin_bypass ON deal_variances;

DROP POLICY IF EXISTS deal_variances_worker_access ON deal_variances;

CREATE POLICY deal_variances_worker_access ON deal_variances FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deals ENABLE ROW LEVEL SECURITY;

ALTER TABLE deals FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deals_tenant_isolation ON deals;

CREATE POLICY deals_tenant_isolation ON deals FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deals_admin_bypass ON deals;

DROP POLICY IF EXISTS deals_worker_access ON deals;

CREATE POLICY deals_worker_access ON deals FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deliverable_acceptances ENABLE ROW LEVEL SECURITY;

ALTER TABLE deliverable_acceptances FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deliverable_acceptances_tenant_isolation ON deliverable_acceptances;

CREATE POLICY deliverable_acceptances_tenant_isolation ON deliverable_acceptances FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deliverable_acceptances_admin_bypass ON deliverable_acceptances;

DROP POLICY IF EXISTS deliverable_acceptances_worker_access ON deliverable_acceptances;

CREATE POLICY deliverable_acceptances_worker_access ON deliverable_acceptances FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE deliverable_evaluations ENABLE ROW LEVEL SECURITY;

ALTER TABLE deliverable_evaluations FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deliverable_evaluations_tenant_isolation ON deliverable_evaluations;

CREATE POLICY deliverable_evaluations_tenant_isolation ON deliverable_evaluations FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS deliverable_evaluations_admin_bypass ON deliverable_evaluations;

DROP POLICY IF EXISTS deliverable_evaluations_worker_access ON deliverable_evaluations;

CREATE POLICY deliverable_evaluations_worker_access ON deliverable_evaluations FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE document_entity_mentions ENABLE ROW LEVEL SECURITY;

ALTER TABLE document_entity_mentions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS document_entity_mentions_tenant_isolation ON document_entity_mentions;

CREATE POLICY document_entity_mentions_tenant_isolation ON document_entity_mentions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS document_entity_mentions_admin_bypass ON document_entity_mentions;

DROP POLICY IF EXISTS document_entity_mentions_worker_access ON document_entity_mentions;

CREATE POLICY document_entity_mentions_worker_access ON document_entity_mentions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE document_candidate_facts ENABLE ROW LEVEL SECURITY;

ALTER TABLE document_candidate_facts FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS document_candidate_facts_tenant_isolation ON document_candidate_facts;

CREATE POLICY document_candidate_facts_tenant_isolation ON document_candidate_facts FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS document_candidate_facts_admin_bypass ON document_candidate_facts;

DROP POLICY IF EXISTS document_candidate_facts_worker_access ON document_candidate_facts;

CREATE POLICY document_candidate_facts_worker_access ON document_candidate_facts FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE document_candidate_fact_sources ENABLE ROW LEVEL SECURITY;

ALTER TABLE document_candidate_fact_sources FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS document_candidate_fact_sources_tenant_isolation ON document_candidate_fact_sources;

CREATE POLICY document_candidate_fact_sources_tenant_isolation ON document_candidate_fact_sources FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS document_candidate_fact_sources_admin_bypass ON document_candidate_fact_sources;

DROP POLICY IF EXISTS document_candidate_fact_sources_worker_access ON document_candidate_fact_sources;

CREATE POLICY document_candidate_fact_sources_worker_access ON document_candidate_fact_sources FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE extracted_field_sources ENABLE ROW LEVEL SECURITY;

ALTER TABLE extracted_field_sources FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS extracted_field_sources_tenant_isolation ON extracted_field_sources;

CREATE POLICY extracted_field_sources_tenant_isolation ON extracted_field_sources FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS extracted_field_sources_admin_bypass ON extracted_field_sources;

DROP POLICY IF EXISTS extracted_field_sources_worker_access ON extracted_field_sources;

CREATE POLICY extracted_field_sources_worker_access ON extracted_field_sources FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE extracted_fields ENABLE ROW LEVEL SECURITY;

ALTER TABLE extracted_fields FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS extracted_fields_tenant_isolation ON extracted_fields;

CREATE POLICY extracted_fields_tenant_isolation ON extracted_fields FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS extracted_fields_admin_bypass ON extracted_fields;

DROP POLICY IF EXISTS extracted_fields_worker_access ON extracted_fields;

CREATE POLICY extracted_fields_worker_access ON extracted_fields FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE evaluation_findings ENABLE ROW LEVEL SECURITY;

ALTER TABLE evaluation_findings FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS evaluation_findings_tenant_isolation ON evaluation_findings;

CREATE POLICY evaluation_findings_tenant_isolation ON evaluation_findings FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS evaluation_findings_admin_bypass ON evaluation_findings;

DROP POLICY IF EXISTS evaluation_findings_worker_access ON evaluation_findings;

CREATE POLICY evaluation_findings_worker_access ON evaluation_findings FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_intelligence_records ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_intelligence_records FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_intelligence_records_tenant_isolation ON firm_intelligence_records;

CREATE POLICY firm_intelligence_records_tenant_isolation ON firm_intelligence_records FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_intelligence_records_admin_bypass ON firm_intelligence_records;

DROP POLICY IF EXISTS firm_intelligence_records_worker_access ON firm_intelligence_records;

CREATE POLICY firm_intelligence_records_worker_access ON firm_intelligence_records FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_policy_rules ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_policy_rules FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_policy_rules_tenant_isolation ON firm_policy_rules;

CREATE POLICY firm_policy_rules_tenant_isolation ON firm_policy_rules FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_policy_rules_admin_bypass ON firm_policy_rules;

DROP POLICY IF EXISTS firm_policy_rules_worker_access ON firm_policy_rules;

CREATE POLICY firm_policy_rules_worker_access ON firm_policy_rules FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_policy_sets ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_policy_sets FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_policy_sets_tenant_isolation ON firm_policy_sets;

CREATE POLICY firm_policy_sets_tenant_isolation ON firm_policy_sets FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_policy_sets_admin_bypass ON firm_policy_sets;

DROP POLICY IF EXISTS firm_policy_sets_worker_access ON firm_policy_sets;

CREATE POLICY firm_policy_sets_worker_access ON firm_policy_sets FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_policy_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_policy_versions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_policy_versions_tenant_isolation ON firm_policy_versions;

CREATE POLICY firm_policy_versions_tenant_isolation ON firm_policy_versions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_policy_versions_admin_bypass ON firm_policy_versions;

DROP POLICY IF EXISTS firm_policy_versions_worker_access ON firm_policy_versions;

CREATE POLICY firm_policy_versions_worker_access ON firm_policy_versions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_standard_candidates ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_standard_candidates FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_standard_candidates_tenant_isolation ON firm_standard_candidates;

CREATE POLICY firm_standard_candidates_tenant_isolation ON firm_standard_candidates FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_standard_candidates_admin_bypass ON firm_standard_candidates;

DROP POLICY IF EXISTS firm_standard_candidates_worker_access ON firm_standard_candidates;

CREATE POLICY firm_standard_candidates_worker_access ON firm_standard_candidates FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_tabular_templates ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_tabular_templates FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_tabular_templates_tenant_isolation ON firm_tabular_templates;

CREATE POLICY firm_tabular_templates_tenant_isolation ON firm_tabular_templates FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_tabular_templates_admin_bypass ON firm_tabular_templates;

DROP POLICY IF EXISTS firm_tabular_templates_worker_access ON firm_tabular_templates;

CREATE POLICY firm_tabular_templates_worker_access ON firm_tabular_templates FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_house_style ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_house_style FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_house_style_tenant_isolation ON firm_house_style;

CREATE POLICY firm_house_style_tenant_isolation ON firm_house_style FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_house_style_admin_bypass ON firm_house_style;

DROP POLICY IF EXISTS firm_house_style_worker_access ON firm_house_style;

CREATE POLICY firm_house_style_worker_access ON firm_house_style FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_document_mappings ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_document_mappings FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_document_mappings_tenant_isolation ON firm_document_mappings;

CREATE POLICY firm_document_mappings_tenant_isolation ON firm_document_mappings FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_document_mappings_admin_bypass ON firm_document_mappings;

DROP POLICY IF EXISTS firm_document_mappings_worker_access ON firm_document_mappings;

CREATE POLICY firm_document_mappings_worker_access ON firm_document_mappings FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE firm_knowledge_ingest_queue ENABLE ROW LEVEL SECURITY;

ALTER TABLE firm_knowledge_ingest_queue FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS firm_knowledge_ingest_queue_tenant_isolation ON firm_knowledge_ingest_queue;

CREATE POLICY firm_knowledge_ingest_queue_tenant_isolation ON firm_knowledge_ingest_queue FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS firm_knowledge_ingest_queue_admin_bypass ON firm_knowledge_ingest_queue;

DROP POLICY IF EXISTS firm_knowledge_ingest_queue_worker_access ON firm_knowledge_ingest_queue;

CREATE POLICY firm_knowledge_ingest_queue_worker_access ON firm_knowledge_ingest_queue FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE folder_classifications ENABLE ROW LEVEL SECURITY;

ALTER TABLE folder_classifications FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS folder_classifications_tenant_isolation ON folder_classifications;

CREATE POLICY folder_classifications_tenant_isolation ON folder_classifications FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS folder_classifications_admin_bypass ON folder_classifications;

DROP POLICY IF EXISTS folder_classifications_worker_access ON folder_classifications;

CREATE POLICY folder_classifications_worker_access ON folder_classifications FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE gdpr_purge_locks ENABLE ROW LEVEL SECURITY;

ALTER TABLE gdpr_purge_locks FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS gdpr_purge_locks_tenant_isolation ON gdpr_purge_locks;

CREATE POLICY gdpr_purge_locks_tenant_isolation ON gdpr_purge_locks FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS gdpr_purge_locks_admin_bypass ON gdpr_purge_locks;

DROP POLICY IF EXISTS gdpr_purge_locks_worker_access ON gdpr_purge_locks;

CREATE POLICY gdpr_purge_locks_worker_access ON gdpr_purge_locks FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE invitations ENABLE ROW LEVEL SECURITY;

ALTER TABLE invitations FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS invitations_tenant_isolation ON invitations;

CREATE POLICY invitations_tenant_isolation ON invitations FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS invitations_admin_bypass ON invitations;

DROP POLICY IF EXISTS invitations_worker_access ON invitations;

CREATE POLICY invitations_worker_access ON invitations FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS invitations_identity_lookup ON invitations;

CREATE POLICY invitations_identity_lookup ON invitations FOR SELECT USING (current_user = 'cyrenza_identity');

DROP POLICY IF EXISTS invitations_platform_access ON invitations;

CREATE POLICY invitations_platform_access ON invitations FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE human_review_sessions ENABLE ROW LEVEL SECURITY;

ALTER TABLE human_review_sessions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS human_review_sessions_tenant_isolation ON human_review_sessions;

CREATE POLICY human_review_sessions_tenant_isolation ON human_review_sessions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS human_review_sessions_admin_bypass ON human_review_sessions;

DROP POLICY IF EXISTS human_review_sessions_worker_access ON human_review_sessions;

CREATE POLICY human_review_sessions_worker_access ON human_review_sessions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE lease_records ENABLE ROW LEVEL SECURITY;

ALTER TABLE lease_records FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS lease_records_tenant_isolation ON lease_records;

CREATE POLICY lease_records_tenant_isolation ON lease_records FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS lease_records_admin_bypass ON lease_records;

DROP POLICY IF EXISTS lease_records_worker_access ON lease_records;

CREATE POLICY lease_records_worker_access ON lease_records FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE leases ENABLE ROW LEVEL SECURITY;

ALTER TABLE leases FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS leases_tenant_isolation ON leases;

CREATE POLICY leases_tenant_isolation ON leases FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS leases_admin_bypass ON leases;

DROP POLICY IF EXISTS leases_worker_access ON leases;

CREATE POLICY leases_worker_access ON leases FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE memories ENABLE ROW LEVEL SECURITY;

ALTER TABLE memories FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS memories_tenant_isolation ON memories;

CREATE POLICY memories_tenant_isolation ON memories FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS memories_admin_bypass ON memories;

DROP POLICY IF EXISTS memories_worker_access ON memories;

CREATE POLICY memories_worker_access ON memories FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE messages ENABLE ROW LEVEL SECURITY;

ALTER TABLE messages FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS messages_tenant_isolation ON messages;

CREATE POLICY messages_tenant_isolation ON messages FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS messages_admin_bypass ON messages;

DROP POLICY IF EXISTS messages_worker_access ON messages;

CREATE POLICY messages_worker_access ON messages FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE operating_statement_lines ENABLE ROW LEVEL SECURITY;

ALTER TABLE operating_statement_lines FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS operating_statement_lines_tenant_isolation ON operating_statement_lines;

CREATE POLICY operating_statement_lines_tenant_isolation ON operating_statement_lines FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS operating_statement_lines_admin_bypass ON operating_statement_lines;

DROP POLICY IF EXISTS operating_statement_lines_worker_access ON operating_statement_lines;

CREATE POLICY operating_statement_lines_worker_access ON operating_statement_lines FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE pending_ingestions ENABLE ROW LEVEL SECURITY;

ALTER TABLE pending_ingestions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS pending_ingestions_tenant_isolation ON pending_ingestions;

CREATE POLICY pending_ingestions_tenant_isolation ON pending_ingestions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS pending_ingestions_admin_bypass ON pending_ingestions;

DROP POLICY IF EXISTS pending_ingestions_worker_access ON pending_ingestions;

CREATE POLICY pending_ingestions_worker_access ON pending_ingestions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE properties ENABLE ROW LEVEL SECURITY;

ALTER TABLE properties FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS properties_tenant_isolation ON properties;

CREATE POLICY properties_tenant_isolation ON properties FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS properties_admin_bypass ON properties;

DROP POLICY IF EXISTS properties_worker_access ON properties;

CREATE POLICY properties_worker_access ON properties FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE property_asset_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE property_asset_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS property_asset_events_tenant_isolation ON property_asset_events;

CREATE POLICY property_asset_events_tenant_isolation ON property_asset_events FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS property_asset_events_admin_bypass ON property_asset_events;

DROP POLICY IF EXISTS property_asset_events_worker_access ON property_asset_events;

CREATE POLICY property_asset_events_worker_access ON property_asset_events FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE property_business_plan_milestones ENABLE ROW LEVEL SECURITY;

ALTER TABLE property_business_plan_milestones FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS property_business_plan_milestones_tenant_isolation ON property_business_plan_milestones;

CREATE POLICY property_business_plan_milestones_tenant_isolation ON property_business_plan_milestones FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS property_business_plan_milestones_admin_bypass ON property_business_plan_milestones;

DROP POLICY IF EXISTS property_business_plan_milestones_worker_access ON property_business_plan_milestones;

CREATE POLICY property_business_plan_milestones_worker_access ON property_business_plan_milestones FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE property_covenant_definitions ENABLE ROW LEVEL SECURITY;

ALTER TABLE property_covenant_definitions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS property_covenant_definitions_tenant_isolation ON property_covenant_definitions;

CREATE POLICY property_covenant_definitions_tenant_isolation ON property_covenant_definitions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS property_covenant_definitions_admin_bypass ON property_covenant_definitions;

DROP POLICY IF EXISTS property_covenant_definitions_worker_access ON property_covenant_definitions;

CREATE POLICY property_covenant_definitions_worker_access ON property_covenant_definitions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE property_covenant_results ENABLE ROW LEVEL SECURITY;

ALTER TABLE property_covenant_results FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS property_covenant_results_tenant_isolation ON property_covenant_results;

CREATE POLICY property_covenant_results_tenant_isolation ON property_covenant_results FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS property_covenant_results_admin_bypass ON property_covenant_results;

DROP POLICY IF EXISTS property_covenant_results_worker_access ON property_covenant_results;

CREATE POLICY property_covenant_results_worker_access ON property_covenant_results FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE property_lifecycle_deal_links ENABLE ROW LEVEL SECURITY;

ALTER TABLE property_lifecycle_deal_links FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS property_lifecycle_deal_links_tenant_isolation ON property_lifecycle_deal_links;

CREATE POLICY property_lifecycle_deal_links_tenant_isolation ON property_lifecycle_deal_links FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS property_lifecycle_deal_links_admin_bypass ON property_lifecycle_deal_links;

DROP POLICY IF EXISTS property_lifecycle_deal_links_worker_access ON property_lifecycle_deal_links;

CREATE POLICY property_lifecycle_deal_links_worker_access ON property_lifecycle_deal_links FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE property_performance_periods ENABLE ROW LEVEL SECURITY;

ALTER TABLE property_performance_periods FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS property_performance_periods_tenant_isolation ON property_performance_periods;

CREATE POLICY property_performance_periods_tenant_isolation ON property_performance_periods FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS property_performance_periods_admin_bypass ON property_performance_periods;

DROP POLICY IF EXISTS property_performance_periods_worker_access ON property_performance_periods;

CREATE POLICY property_performance_periods_worker_access ON property_performance_periods FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE property_surveillance_reviews ENABLE ROW LEVEL SECURITY;

ALTER TABLE property_surveillance_reviews FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS property_surveillance_reviews_tenant_isolation ON property_surveillance_reviews;

CREATE POLICY property_surveillance_reviews_tenant_isolation ON property_surveillance_reviews FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS property_surveillance_reviews_admin_bypass ON property_surveillance_reviews;

DROP POLICY IF EXISTS property_surveillance_reviews_worker_access ON property_surveillance_reviews;

CREATE POLICY property_surveillance_reviews_worker_access ON property_surveillance_reviews FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE production_corrections ENABLE ROW LEVEL SECURITY;

ALTER TABLE production_corrections FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS production_corrections_tenant_isolation ON production_corrections;

CREATE POLICY production_corrections_tenant_isolation ON production_corrections FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS production_corrections_admin_bypass ON production_corrections;

DROP POLICY IF EXISTS production_corrections_worker_access ON production_corrections;

CREATE POLICY production_corrections_worker_access ON production_corrections FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE production_deliverable_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE production_deliverable_versions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS production_deliverable_versions_tenant_isolation ON production_deliverable_versions;

CREATE POLICY production_deliverable_versions_tenant_isolation ON production_deliverable_versions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS production_deliverable_versions_admin_bypass ON production_deliverable_versions;

DROP POLICY IF EXISTS production_deliverable_versions_worker_access ON production_deliverable_versions;

CREATE POLICY production_deliverable_versions_worker_access ON production_deliverable_versions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE production_learning_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE production_learning_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS production_learning_events_tenant_isolation ON production_learning_events;

CREATE POLICY production_learning_events_tenant_isolation ON production_learning_events FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS production_learning_events_admin_bypass ON production_learning_events;

DROP POLICY IF EXISTS production_learning_events_worker_access ON production_learning_events;

CREATE POLICY production_learning_events_worker_access ON production_learning_events FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE production_role_cost_rates ENABLE ROW LEVEL SECURITY;

ALTER TABLE production_role_cost_rates FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS production_role_cost_rates_tenant_isolation ON production_role_cost_rates;

CREATE POLICY production_role_cost_rates_tenant_isolation ON production_role_cost_rates FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS production_role_cost_rates_admin_bypass ON production_role_cost_rates;

DROP POLICY IF EXISTS production_role_cost_rates_worker_access ON production_role_cost_rates;

CREATE POLICY production_role_cost_rates_worker_access ON production_role_cost_rates FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_tenant_isolation ON professional_work;

CREATE POLICY professional_work_tenant_isolation ON professional_work FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_admin_bypass ON professional_work;

DROP POLICY IF EXISTS professional_work_worker_access ON professional_work;

CREATE POLICY professional_work_worker_access ON professional_work FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_acceptances ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_acceptances FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_acceptances_tenant_isolation ON professional_work_acceptances;

CREATE POLICY professional_work_acceptances_tenant_isolation ON professional_work_acceptances FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_acceptances_admin_bypass ON professional_work_acceptances;

DROP POLICY IF EXISTS professional_work_acceptances_worker_access ON professional_work_acceptances;

CREATE POLICY professional_work_acceptances_worker_access ON professional_work_acceptances FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_components ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_components FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_components_tenant_isolation ON professional_work_components;

CREATE POLICY professional_work_components_tenant_isolation ON professional_work_components FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_components_admin_bypass ON professional_work_components;

DROP POLICY IF EXISTS professional_work_components_worker_access ON professional_work_components;

CREATE POLICY professional_work_components_worker_access ON professional_work_components FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_candidate_fact_sources ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_candidate_fact_sources FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_candidate_fact_sources_tenant_isolation ON professional_work_candidate_fact_sources;

CREATE POLICY professional_work_candidate_fact_sources_tenant_isolation ON professional_work_candidate_fact_sources FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_candidate_fact_sources_admin_bypass ON professional_work_candidate_fact_sources;

DROP POLICY IF EXISTS professional_work_candidate_fact_sources_worker_access ON professional_work_candidate_fact_sources;

CREATE POLICY professional_work_candidate_fact_sources_worker_access ON professional_work_candidate_fact_sources FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_candidate_facts ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_candidate_facts FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_candidate_facts_tenant_isolation ON professional_work_candidate_facts;

CREATE POLICY professional_work_candidate_facts_tenant_isolation ON professional_work_candidate_facts FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_candidate_facts_admin_bypass ON professional_work_candidate_facts;

DROP POLICY IF EXISTS professional_work_candidate_facts_worker_access ON professional_work_candidate_facts;

CREATE POLICY professional_work_candidate_facts_worker_access ON professional_work_candidate_facts FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_document_interpretation_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_document_interpretation_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_document_interpretation_runs_tenant_isolation ON professional_work_document_interpretation_runs;

CREATE POLICY professional_work_document_interpretation_runs_tenant_isolation ON professional_work_document_interpretation_runs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_document_interpretation_runs_admin_bypass ON professional_work_document_interpretation_runs;

DROP POLICY IF EXISTS professional_work_document_interpretation_runs_worker_access ON professional_work_document_interpretation_runs;

CREATE POLICY professional_work_document_interpretation_runs_worker_access ON professional_work_document_interpretation_runs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_document_relationships ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_document_relationships FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_document_relationships_tenant_isolation ON professional_work_document_relationships;

CREATE POLICY professional_work_document_relationships_tenant_isolation ON professional_work_document_relationships FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_document_relationships_admin_bypass ON professional_work_document_relationships;

DROP POLICY IF EXISTS professional_work_document_relationships_worker_access ON professional_work_document_relationships;

CREATE POLICY professional_work_document_relationships_worker_access ON professional_work_document_relationships FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_economics_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_economics_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_economics_events_tenant_isolation ON professional_work_economics_events;

CREATE POLICY professional_work_economics_events_tenant_isolation ON professional_work_economics_events FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_economics_events_admin_bypass ON professional_work_economics_events;

DROP POLICY IF EXISTS professional_work_economics_events_worker_access ON professional_work_economics_events;

CREATE POLICY professional_work_economics_events_worker_access ON professional_work_economics_events FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_evidence ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_evidence FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_evidence_tenant_isolation ON professional_work_evidence;

CREATE POLICY professional_work_evidence_tenant_isolation ON professional_work_evidence FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_evidence_admin_bypass ON professional_work_evidence;

DROP POLICY IF EXISTS professional_work_evidence_worker_access ON professional_work_evidence;

CREATE POLICY professional_work_evidence_worker_access ON professional_work_evidence FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_exceptions ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_exceptions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_exceptions_tenant_isolation ON professional_work_exceptions;

CREATE POLICY professional_work_exceptions_tenant_isolation ON professional_work_exceptions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_exceptions_admin_bypass ON professional_work_exceptions;

DROP POLICY IF EXISTS professional_work_exceptions_worker_access ON professional_work_exceptions;

CREATE POLICY professional_work_exceptions_worker_access ON professional_work_exceptions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_external_references ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_external_references FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_external_references_tenant_isolation ON professional_work_external_references;

CREATE POLICY professional_work_external_references_tenant_isolation ON professional_work_external_references FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_external_references_admin_bypass ON professional_work_external_references;

DROP POLICY IF EXISTS professional_work_external_references_worker_access ON professional_work_external_references;

CREATE POLICY professional_work_external_references_worker_access ON professional_work_external_references FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_fact_sources ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_fact_sources FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_fact_sources_tenant_isolation ON professional_work_fact_sources;

CREATE POLICY professional_work_fact_sources_tenant_isolation ON professional_work_fact_sources FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_fact_sources_admin_bypass ON professional_work_fact_sources;

DROP POLICY IF EXISTS professional_work_fact_sources_worker_access ON professional_work_fact_sources;

CREATE POLICY professional_work_fact_sources_worker_access ON professional_work_fact_sources FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_facts ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_facts FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_facts_tenant_isolation ON professional_work_facts;

CREATE POLICY professional_work_facts_tenant_isolation ON professional_work_facts FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_facts_admin_bypass ON professional_work_facts;

DROP POLICY IF EXISTS professional_work_facts_worker_access ON professional_work_facts;

CREATE POLICY professional_work_facts_worker_access ON professional_work_facts FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_output_acceptances ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_output_acceptances FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_output_acceptances_tenant_isolation ON professional_work_output_acceptances;

CREATE POLICY professional_work_output_acceptances_tenant_isolation ON professional_work_output_acceptances FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_output_acceptances_admin_bypass ON professional_work_output_acceptances;

DROP POLICY IF EXISTS professional_work_output_acceptances_worker_access ON professional_work_output_acceptances;

CREATE POLICY professional_work_output_acceptances_worker_access ON professional_work_output_acceptances FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_outputs ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_outputs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_outputs_tenant_isolation ON professional_work_outputs;

CREATE POLICY professional_work_outputs_tenant_isolation ON professional_work_outputs FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_outputs_admin_bypass ON professional_work_outputs;

DROP POLICY IF EXISTS professional_work_outputs_worker_access ON professional_work_outputs;

CREATE POLICY professional_work_outputs_worker_access ON professional_work_outputs FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_revisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_revisions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_revisions_tenant_isolation ON professional_work_revisions;

CREATE POLICY professional_work_revisions_tenant_isolation ON professional_work_revisions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_revisions_admin_bypass ON professional_work_revisions;

DROP POLICY IF EXISTS professional_work_revisions_worker_access ON professional_work_revisions;

CREATE POLICY professional_work_revisions_worker_access ON professional_work_revisions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE professional_work_subjects ENABLE ROW LEVEL SECURITY;

ALTER TABLE professional_work_subjects FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS professional_work_subjects_tenant_isolation ON professional_work_subjects;

CREATE POLICY professional_work_subjects_tenant_isolation ON professional_work_subjects FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS professional_work_subjects_admin_bypass ON professional_work_subjects;

DROP POLICY IF EXISTS professional_work_subjects_worker_access ON professional_work_subjects;

CREATE POLICY professional_work_subjects_worker_access ON professional_work_subjects FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE rent_roll_entries ENABLE ROW LEVEL SECURITY;

ALTER TABLE rent_roll_entries FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS rent_roll_entries_tenant_isolation ON rent_roll_entries;

CREATE POLICY rent_roll_entries_tenant_isolation ON rent_roll_entries FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS rent_roll_entries_admin_bypass ON rent_roll_entries;

DROP POLICY IF EXISTS rent_roll_entries_worker_access ON rent_roll_entries;

CREATE POLICY rent_roll_entries_worker_access ON rent_roll_entries FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE routing_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE routing_decisions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS routing_decisions_tenant_isolation ON routing_decisions;

CREATE POLICY routing_decisions_tenant_isolation ON routing_decisions FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS routing_decisions_admin_bypass ON routing_decisions;

DROP POLICY IF EXISTS routing_decisions_worker_access ON routing_decisions;

CREATE POLICY routing_decisions_worker_access ON routing_decisions FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE security_audit_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE security_audit_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS security_audit_events_tenant_isolation ON security_audit_events;

CREATE POLICY security_audit_events_tenant_isolation ON security_audit_events FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS security_audit_events_admin_bypass ON security_audit_events;

DROP POLICY IF EXISTS security_audit_events_worker_access ON security_audit_events;

CREATE POLICY security_audit_events_worker_access ON security_audit_events FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS security_audit_events_platform_access ON security_audit_events;

CREATE POLICY security_audit_events_platform_access ON security_audit_events FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE streaming_message_snapshots ENABLE ROW LEVEL SECURITY;

ALTER TABLE streaming_message_snapshots FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS streaming_message_snapshots_tenant_isolation ON streaming_message_snapshots;

CREATE POLICY streaming_message_snapshots_tenant_isolation ON streaming_message_snapshots FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS streaming_message_snapshots_admin_bypass ON streaming_message_snapshots;

DROP POLICY IF EXISTS streaming_message_snapshots_worker_access ON streaming_message_snapshots;

CREATE POLICY streaming_message_snapshots_worker_access ON streaming_message_snapshots FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tenant_embedding_budgets ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_embedding_budgets FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_embedding_budgets_tenant_isolation ON tenant_embedding_budgets;

CREATE POLICY tenant_embedding_budgets_tenant_isolation ON tenant_embedding_budgets FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tenant_embedding_budgets_admin_bypass ON tenant_embedding_budgets;

DROP POLICY IF EXISTS tenant_embedding_budgets_worker_access ON tenant_embedding_budgets;

CREATE POLICY tenant_embedding_budgets_worker_access ON tenant_embedding_budgets FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tenant_quotas ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_quotas FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_quotas_tenant_isolation ON tenant_quotas;

CREATE POLICY tenant_quotas_tenant_isolation ON tenant_quotas FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tenant_quotas_admin_bypass ON tenant_quotas;

DROP POLICY IF EXISTS tenant_quotas_worker_access ON tenant_quotas;

CREATE POLICY tenant_quotas_worker_access ON tenant_quotas FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS tenant_quotas_platform_access ON tenant_quotas;

CREATE POLICY tenant_quotas_platform_access ON tenant_quotas FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE tenant_template_overrides ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_template_overrides FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_template_overrides_tenant_isolation ON tenant_template_overrides;

CREATE POLICY tenant_template_overrides_tenant_isolation ON tenant_template_overrides FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tenant_template_overrides_admin_bypass ON tenant_template_overrides;

DROP POLICY IF EXISTS tenant_template_overrides_worker_access ON tenant_template_overrides;

CREATE POLICY tenant_template_overrides_worker_access ON tenant_template_overrides FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tenant_trust_overrides ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_trust_overrides FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_trust_overrides_tenant_isolation ON tenant_trust_overrides;

CREATE POLICY tenant_trust_overrides_tenant_isolation ON tenant_trust_overrides FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tenant_trust_overrides_admin_bypass ON tenant_trust_overrides;

DROP POLICY IF EXISTS tenant_trust_overrides_worker_access ON tenant_trust_overrides;

CREATE POLICY tenant_trust_overrides_worker_access ON tenant_trust_overrides FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE tool_invocation_audit ENABLE ROW LEVEL SECURITY;

ALTER TABLE tool_invocation_audit FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tool_invocation_audit_tenant_isolation ON tool_invocation_audit;

CREATE POLICY tool_invocation_audit_tenant_isolation ON tool_invocation_audit FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tool_invocation_audit_admin_bypass ON tool_invocation_audit;

DROP POLICY IF EXISTS tool_invocation_audit_worker_access ON tool_invocation_audit;

CREATE POLICY tool_invocation_audit_worker_access ON tool_invocation_audit FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE upload_byte_ledger ENABLE ROW LEVEL SECURITY;

ALTER TABLE upload_byte_ledger FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS upload_byte_ledger_tenant_isolation ON upload_byte_ledger;

CREATE POLICY upload_byte_ledger_tenant_isolation ON upload_byte_ledger FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS upload_byte_ledger_admin_bypass ON upload_byte_ledger;

DROP POLICY IF EXISTS upload_byte_ledger_worker_access ON upload_byte_ledger;

CREATE POLICY upload_byte_ledger_worker_access ON upload_byte_ledger FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS upload_byte_ledger_platform_access ON upload_byte_ledger;

CREATE POLICY upload_byte_ledger_platform_access ON upload_byte_ledger FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE usage_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS usage_events_tenant_isolation ON usage_events;

CREATE POLICY usage_events_tenant_isolation ON usage_events FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS usage_events_admin_bypass ON usage_events;

DROP POLICY IF EXISTS usage_events_worker_access ON usage_events;

CREATE POLICY usage_events_worker_access ON usage_events FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS usage_events_platform_access ON usage_events;

CREATE POLICY usage_events_platform_access ON usage_events FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE user_action_requests ENABLE ROW LEVEL SECURITY;

ALTER TABLE user_action_requests FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS user_action_requests_tenant_isolation ON user_action_requests;

CREATE POLICY user_action_requests_tenant_isolation ON user_action_requests FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS user_action_requests_admin_bypass ON user_action_requests;

DROP POLICY IF EXISTS user_action_requests_worker_access ON user_action_requests;

CREATE POLICY user_action_requests_worker_access ON user_action_requests FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE users ENABLE ROW LEVEL SECURITY;

ALTER TABLE users FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS users_tenant_isolation ON users;

CREATE POLICY users_tenant_isolation ON users FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS users_admin_bypass ON users;

DROP POLICY IF EXISTS users_worker_access ON users;

CREATE POLICY users_worker_access ON users FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS users_identity_lookup ON users;

CREATE POLICY users_identity_lookup ON users FOR SELECT USING (current_user = 'cyrenza_identity');

DROP POLICY IF EXISTS users_platform_access ON users;

CREATE POLICY users_platform_access ON users FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE vault_files ENABLE ROW LEVEL SECURITY;

ALTER TABLE vault_files FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS vault_files_tenant_isolation ON vault_files;

CREATE POLICY vault_files_tenant_isolation ON vault_files FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS vault_files_admin_bypass ON vault_files;

DROP POLICY IF EXISTS vault_files_worker_access ON vault_files;

CREATE POLICY vault_files_worker_access ON vault_files FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE vault_document_pages ENABLE ROW LEVEL SECURITY;

ALTER TABLE vault_document_pages FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS vault_document_pages_tenant_isolation ON vault_document_pages;

CREATE POLICY vault_document_pages_tenant_isolation ON vault_document_pages FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS vault_document_pages_admin_bypass ON vault_document_pages;

DROP POLICY IF EXISTS vault_document_pages_worker_access ON vault_document_pages;

CREATE POLICY vault_document_pages_worker_access ON vault_document_pages FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE vault_document_structures ENABLE ROW LEVEL SECURITY;

ALTER TABLE vault_document_structures FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS vault_document_structures_tenant_isolation ON vault_document_structures;

CREATE POLICY vault_document_structures_tenant_isolation ON vault_document_structures FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS vault_document_structures_admin_bypass ON vault_document_structures;

DROP POLICY IF EXISTS vault_document_structures_worker_access ON vault_document_structures;

CREATE POLICY vault_document_structures_worker_access ON vault_document_structures FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE vault_folder_import_items ENABLE ROW LEVEL SECURITY;

ALTER TABLE vault_folder_import_items FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS vault_folder_import_items_tenant_isolation ON vault_folder_import_items;

CREATE POLICY vault_folder_import_items_tenant_isolation ON vault_folder_import_items FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS vault_folder_import_items_admin_bypass ON vault_folder_import_items;

DROP POLICY IF EXISTS vault_folder_import_items_worker_access ON vault_folder_import_items;

CREATE POLICY vault_folder_import_items_worker_access ON vault_folder_import_items FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE vault_folder_imports ENABLE ROW LEVEL SECURITY;

ALTER TABLE vault_folder_imports FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS vault_folder_imports_tenant_isolation ON vault_folder_imports;

CREATE POLICY vault_folder_imports_tenant_isolation ON vault_folder_imports FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS vault_folder_imports_admin_bypass ON vault_folder_imports;

DROP POLICY IF EXISTS vault_folder_imports_worker_access ON vault_folder_imports;

CREATE POLICY vault_folder_imports_worker_access ON vault_folder_imports FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE vault_folders ENABLE ROW LEVEL SECURITY;

ALTER TABLE vault_folders FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS vault_folders_tenant_isolation ON vault_folders;

CREATE POLICY vault_folders_tenant_isolation ON vault_folders FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS vault_folders_admin_bypass ON vault_folders;

DROP POLICY IF EXISTS vault_folders_worker_access ON vault_folders;

CREATE POLICY vault_folders_worker_access ON vault_folders FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE walls ENABLE ROW LEVEL SECURITY;

ALTER TABLE walls FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS walls_tenant_isolation ON walls;

CREATE POLICY walls_tenant_isolation ON walls FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS walls_admin_bypass ON walls;

DROP POLICY IF EXISTS walls_worker_access ON walls;

CREATE POLICY walls_worker_access ON walls FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE workspace_members ENABLE ROW LEVEL SECURITY;

ALTER TABLE workspace_members FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS workspace_members_tenant_isolation ON workspace_members;

CREATE POLICY workspace_members_tenant_isolation ON workspace_members FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS workspace_members_admin_bypass ON workspace_members;

DROP POLICY IF EXISTS workspace_members_worker_access ON workspace_members;

CREATE POLICY workspace_members_worker_access ON workspace_members FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

ALTER TABLE workspaces ENABLE ROW LEVEL SECURITY;

ALTER TABLE workspaces FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS workspaces_tenant_isolation ON workspaces;

CREATE POLICY workspaces_tenant_isolation ON workspaces FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS workspaces_admin_bypass ON workspaces;

DROP POLICY IF EXISTS workspaces_worker_access ON workspaces;

CREATE POLICY workspaces_worker_access ON workspaces FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS workspaces_platform_access ON workspaces;

CREATE POLICY workspaces_platform_access ON workspaces FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenants FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenants_tenant_isolation ON tenants;

CREATE POLICY tenants_tenant_isolation ON tenants FOR ALL USING (id = current_setting('app.current_tenant_id', true)) WITH CHECK (id = current_setting('app.current_tenant_id', true));

DROP POLICY IF EXISTS tenants_admin_bypass ON tenants;

DROP POLICY IF EXISTS tenants_worker_access ON tenants;

CREATE POLICY tenants_worker_access ON tenants FOR ALL USING (current_user = 'cyrenza_worker') WITH CHECK (current_user = 'cyrenza_worker');

DROP POLICY IF EXISTS tenants_identity_lookup ON tenants;

CREATE POLICY tenants_identity_lookup ON tenants FOR SELECT USING (current_user = 'cyrenza_identity');

DROP POLICY IF EXISTS tenants_platform_access ON tenants;

CREATE POLICY tenants_platform_access ON tenants FOR ALL USING (current_user = 'cyrenza_platform') WITH CHECK (current_user = 'cyrenza_platform');

CREATE OR REPLACE FUNCTION reject_security_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'security_audit_events is append-only'; END; $$;

DROP TRIGGER IF EXISTS security_audit_events_append_only ON security_audit_events;

CREATE TRIGGER security_audit_events_append_only BEFORE UPDATE OR DELETE ON security_audit_events FOR EACH ROW EXECUTE FUNCTION reject_security_audit_mutation();

CREATE OR REPLACE FUNCTION reject_professional_work_history_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END; $$;

DROP TRIGGER IF EXISTS professional_work_revisions_append_only ON professional_work_revisions;

CREATE TRIGGER professional_work_revisions_append_only BEFORE UPDATE OR DELETE ON professional_work_revisions FOR EACH ROW EXECUTE FUNCTION reject_professional_work_history_mutation();

DROP TRIGGER IF EXISTS professional_work_acceptances_append_only ON professional_work_acceptances;

CREATE TRIGGER professional_work_acceptances_append_only BEFORE UPDATE OR DELETE ON professional_work_acceptances FOR EACH ROW EXECUTE FUNCTION reject_professional_work_history_mutation();

DROP TRIGGER IF EXISTS professional_work_output_acceptances_append_only ON professional_work_output_acceptances;

CREATE TRIGGER professional_work_output_acceptances_append_only BEFORE UPDATE OR DELETE ON professional_work_output_acceptances FOR EACH ROW EXECUTE FUNCTION reject_professional_work_history_mutation();

DROP TRIGGER IF EXISTS professional_work_economics_events_append_only ON professional_work_economics_events;

CREATE TRIGGER professional_work_economics_events_append_only BEFORE UPDATE OR DELETE ON professional_work_economics_events FOR EACH ROW EXECUTE FUNCTION reject_professional_work_history_mutation();

INSERT INTO alembic_version (version_num) VALUES ('001') RETURNING alembic_version.version_num;

COMMIT;
