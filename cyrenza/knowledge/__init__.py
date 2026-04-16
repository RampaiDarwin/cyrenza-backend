"""Firm knowledge moat (Tranche 8 Loop A).

Turns every finalized artifact into retrievable firm-generated RAG
content. Public surface:

* :mod:`cyrenza.knowledge.policies` — quality + retention + scope
  enums and per-tenant lookup helpers.
* :mod:`cyrenza.knowledge.ingest` — ingest_artifact(): chunk, embed,
  store into Weaviate with ``source_type='firm_generated'``.
* :mod:`cyrenza.knowledge.retrieval` — firm_knowledge_search(): the
  boost-aware retrieval wrapper that callers (agent tools, rag_query)
  use when firm-knowledge retrieval is enabled for the tenant.

Everything is opt-in per tenant via
``tenant_quotas.firm_knowledge_auto_index``. Default OFF.
"""

from __future__ import annotations

from cyrenza.knowledge.policies import (  # noqa: F401
    DEFAULT_RETENTION_DAYS,
    DISCOVERABILITY_LEVELS,
    FIRM_GENERATED_SOURCE_TYPE,
    QUALITY_LEVELS,
    FirmKnowledgeQuality,
    FirmKnowledgeSettings,
    get_tenant_settings,
)
