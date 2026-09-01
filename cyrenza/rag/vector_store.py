"""Weaviate vector storage with native tenant isolation."""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)

# Native-tenant collection names. The unversioned collections used a shared
# shard and remain read-only rollback sources after migration.
LEGACY_COLLECTION_NAME = "CyrenzaDocuments"
LEGACY_MEMORY_COLLECTION = "CyrenzaMemories"
COLLECTION_NAME = "CyrenzaDocumentsV2"
MEMORY_COLLECTION = "CyrenzaMemoriesV2"

# Properties for CyrenzaDocuments (original + Phase 4 forward-compat)
_DOC_PROPERTIES = [
    ("content", "TEXT"),
    ("tenant_id", "TEXT"),
    ("source_id", "TEXT"),
    ("source_name", "TEXT"),
    ("chunk_index", "INT"),
    ("domain", "TEXT"),
    # Phase 4: hierarchical chunking
    ("parent_chunk_id", "TEXT"),
    ("chunk_type", "TEXT"),       # "parent" | "child" | "standard"
    ("context_header", "TEXT"),
    ("section_path", "TEXT"),
    # Tranche 8 — Loop A firm-knowledge tags. Optional; vault ingests
    # leave them empty. Populated by
    # ``cyrenza/knowledge/ingest.py::_ingest_to_vector_store`` when a
    # finalized artifact rolls into the tenant's RAG corpus.
    ("source_type", "TEXT"),                  # "firm_generated" | ""
    ("firm_knowledge_quality", "TEXT"),       # "high" | "medium" | "low"
    ("firm_knowledge_artifact_id", "TEXT"),
    ("firm_knowledge_agent_id", "TEXT"),
    ("firm_knowledge_audience", "TEXT"),
    ("firm_knowledge_format", "TEXT"),
    ("firm_knowledge_discoverable_by", "TEXT"),  # tenant_wide | workspace_only | creator_only
    ("firm_knowledge_creator_id", "TEXT"),
    ("firm_knowledge_workspace_id", "TEXT"),
    # Phase H (2026-05-16) — two-column firm-knowledge classification.
    # ``provenance_source`` — HOW the chunk reached the corpus.
    # ``firm_knowledge_class`` — WHAT KIND of content it is from the
    # firm's perspective. Both default to empty string for back-compat
    # with chunks ingested pre-Phase-H; Firm Intelligence retrieval and
    # denial-verification treat empty +
    # "unclassified" identically. See
    # ``cyrenza.knowledge.policies.ProvenanceSource`` +
    # ``cyrenza.knowledge.policies.FirmKnowledgeClass`` for the
    # complete enumerations.
    ("provenance_source", "TEXT"),
    ("firm_knowledge_class", "TEXT"),
]

_MEMORY_PROPERTIES = [
    ("content", "TEXT"),
    ("tenant_id", "TEXT"),
    ("user_id", "TEXT"),
    ("memory_id", "TEXT"),
    ("memory_type", "TEXT"),
]


class VectorStoreUnavailable(Exception):  # noqa: N818
    """Raised when the Weaviate client is unavailable — either disconnected
    at startup or short-circuited by the runtime circuit breaker.

    Phase 4: ingestion tasks catch this and keep the file in
    indexing_status='pending' so the retry loop picks it up when the
    breaker closes again. A real per-file failure (VaultReadError,
    extraction error) routes to 'failed' instead.
    """


class TenantIsolationError(RuntimeError):
    """Raised when a vector-store call is missing the tenant_id filter.

    Phase D3 turns cross-tenant leakage into a loud runtime failure: any
    :class:`VectorStore` method that accepts a ``tenant_id`` validates it
    is a non-empty string BEFORE building any filter. A missing / empty /
    ``None`` tenant_id is a product-ending bug class — we'd rather crash
    the request than let a search scan across tenants.
    """


class VectorStoreConfigurationError(RuntimeError):
    """Raised when Weaviate cannot enforce Cyrenza's isolation contract."""


def _require_tenant_id(tenant_id: Any, method: str) -> None:
    """Hard assertion: the caller passed a real, non-empty tenant_id.

    Catches ``None``, ``""``, and non-string values. Raises
    :class:`TenantIsolationError` with the offending method name so the
    stack trace points directly at the call site.
    """
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise TenantIsolationError(
            f"VectorStore.{method}() called without a tenant_id "
            f"(got {tenant_id!r}) — refusing to execute a search "
            "that could cross tenant boundaries."
        )


class _CircuitBreaker:
    """In-process breaker. Opens after `threshold` consecutive failures and
    blocks further calls for `reset_seconds` before allowing one probe.

    Not thread-safe; fine for a single asyncio loop. Swap for a Redis-backed
    implementation if Cyrenza ever horizontally scales beyond one instance.
    """

    def __init__(self, threshold: int, reset_seconds: float) -> None:
        self.threshold = threshold
        self.reset_seconds = reset_seconds
        self._consecutive_failures = 0
        self._opened_at: float | None = None

    def is_open(self) -> bool:
        import time
        if self._opened_at is None:
            return False
        if (time.monotonic() - self._opened_at) >= self.reset_seconds:
            # Half-open: allow one probe. Reset bookkeeping so a success
            # closes the circuit; a failure re-opens it.
            self._opened_at = None
            self._consecutive_failures = self.threshold - 1
            return False
        return True

    def record_success(self) -> None:
        self._consecutive_failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        import time
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.threshold and self._opened_at is None:
            self._opened_at = time.monotonic()
            logger.warning(
                "vector_store_circuit_open",
                threshold=self.threshold,
                reset_seconds=self.reset_seconds,
            )


class VectorStore:
    """Weaviate vector store with tenant isolation and hybrid search."""

    def __init__(self) -> None:
        self._client: Any = None
        # Phase 4: runtime circuit breaker for write failures.
        from cyrenza.config import get_settings
        _s = get_settings()
        self._breaker = _CircuitBreaker(
            threshold=_s.weaviate_breaker_threshold,
            reset_seconds=_s.weaviate_breaker_reset_seconds,
        )

    async def connect(self) -> None:
        """Connect to Weaviate with API key auth."""
        settings = get_settings()
        try:
            import weaviate
            import weaviate.classes as wvc

            auth = wvc.init.Auth.api_key(settings.weaviate_api_key) if settings.weaviate_api_key else None

            self._client = weaviate.connect_to_local(
                host=settings.weaviate_url.replace("http://", "").split(":")[0],
                port=int(settings.weaviate_url.split(":")[-1]) if ":" in settings.weaviate_url else 8080,
                grpc_port=settings.weaviate_grpc_port,
                auth_credentials=auth,
            )
            self._ensure_collections()
            logger.info("Connected to Weaviate")
        # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
        except Exception as e:
            client = self._client
            self._client = None
            if client is not None:
                try:
                    client.close()
                # rationale: third-party client cleanup must not mask the connection failure
                except Exception:
                    pass
            logger.warning(f"Weaviate connection failed: {e}. RAG will be unavailable.")

    def _ensure_collections(self) -> None:
        """Create native multi-tenant collections or reject old shared ones."""
        if self._client is None:
            return
        try:
            import weaviate.classes.config as wvc_config

            dt_map = {
                "TEXT": wvc_config.DataType.TEXT,
                "INT": wvc_config.DataType.INT,
            }

            # Documents collection
            if not self._client.collections.exists(COLLECTION_NAME):
                self._client.collections.create(
                    name=COLLECTION_NAME,
                    properties=[
                        wvc_config.Property(name=name, data_type=dt_map[dtype])
                        for name, dtype in _DOC_PROPERTIES
                    ],
                    vector_config=wvc_config.Configure.Vectors.self_provided(),
                    multi_tenancy_config=wvc_config.Configure.multi_tenancy(
                        enabled=True,
                        auto_tenant_creation=False,
                        auto_tenant_activation=False,
                    ),
                )
            else:
                self._migrate_collection(COLLECTION_NAME, _DOC_PROPERTIES, dt_map, wvc_config)

            # Memories collection
            if not self._client.collections.exists(MEMORY_COLLECTION):
                self._client.collections.create(
                    name=MEMORY_COLLECTION,
                    properties=[
                        wvc_config.Property(name=name, data_type=dt_map[dtype])
                        for name, dtype in _MEMORY_PROPERTIES
                    ],
                    vector_config=wvc_config.Configure.Vectors.self_provided(),
                    multi_tenancy_config=wvc_config.Configure.multi_tenancy(
                        enabled=True,
                        auto_tenant_creation=False,
                        auto_tenant_activation=False,
                    ),
                )
            else:
                self._migrate_collection(
                    MEMORY_COLLECTION,
                    _MEMORY_PROPERTIES,
                    dt_map,
                    wvc_config,
                )
        # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
        except Exception as e:
            raise VectorStoreConfigurationError(
                "Weaviate collections must use native multi-tenancy; rebuild "
                f"legacy shared collections before starting Cyrenza: {e}"
            ) from e

    def _migrate_collection(self, name: str, expected: list, dt_map: dict, wvc_config: Any) -> None:
        """Add missing properties to an existing collection."""
        collection = self._client.collections.get(name)
        config = collection.config.get()
        multi_tenancy = getattr(config, "multi_tenancy_config", None)
        if not multi_tenancy or not bool(getattr(multi_tenancy, "enabled", False)):
            raise VectorStoreConfigurationError(
                f"{name} is a legacy shared collection"
            )
        existing = {p.name for p in config.properties}
        for prop_name, dtype in expected:
            if prop_name not in existing:
                collection.config.add_property(
                    wvc_config.Property(name=prop_name, data_type=dt_map[dtype])
                )
                logger.info(f"Added property '{prop_name}' to {name}")

    def _tenant_collection(
        self,
        name: str,
        tenant_id: str,
        *,
        create: bool,
    ) -> Any | None:
        """Return a collection view physically scoped to one Weaviate tenant."""
        _require_tenant_id(tenant_id, "_tenant_collection")
        if self._client is None:
            return None
        collection = self._client.collections.get(name)
        exists = bool(collection.tenants.exists(tenant_id))
        if not exists:
            if not create:
                return None
            try:
                collection.tenants.create(tenant_id)
            # rationale: Weaviate exposes concurrent tenant-creation races through multiple exception types
            except Exception:
                # Concurrent first writes may race on tenant creation.
                if not bool(collection.tenants.exists(tenant_id)):
                    raise
        return collection.with_tenant(tenant_id)

    # -----------------------------------------------------------------
    # Document storage
    # -----------------------------------------------------------------

    async def store(
        self,
        chunks: list[dict[str, Any]],
        vectors: list[list[float]],
        tenant_id: str,
    ) -> int:
        """Store document chunks with embeddings. Supports hierarchical chunk properties.

        Phase 4: guarded by an in-process circuit breaker. When Weaviate
        experiences N consecutive write failures the breaker opens and
        subsequent calls raise VectorStoreUnavailable without even hitting
        the network — ingestion tasks catch that and keep their files
        queued for the retry loop.
        """
        _require_tenant_id(tenant_id, "store")
        # Circuit breaker gate — fail fast when open.
        if self._breaker.is_open():
            raise VectorStoreUnavailable("vector store circuit open")

        if self._client is None:
            await self.connect()
            if self._client is None:
                # Treat connection inability as a write failure so the
                # breaker learns and stops hammering the endpoint.
                self._breaker.record_failure()
                raise VectorStoreUnavailable("vector store not connected")

        # Phase 7 H4: deterministic UUIDs for chunks so re-ingestion is
        # an idempotent upsert. UUIDv5 in the DNS namespace keyed on
        # ``tenant_id:source_id:chunk_id`` — the tenant prefix keeps
        # cross-tenant UUIDs disjoint even if chunk_id collides.
        import uuid as _uuid

        from cyrenza.config import get_settings as _gs
        deterministic = getattr(
            _gs(), "vault_deterministic_chunk_uuids_enabled", True,
        )

        def _sync_store() -> int:
            collection = self._tenant_collection(
                COLLECTION_NAME,
                tenant_id,
                create=True,
            )
            if collection is None:
                raise VectorStoreUnavailable("tenant collection unavailable")
            stored = 0
            with collection.batch.dynamic() as batch:
                for chunk, vector in zip(chunks, vectors, strict=True):
                    props = {
                        "content": chunk["content"],
                        "tenant_id": tenant_id,
                        "source_id": chunk.get("source_id", ""),
                        "source_name": chunk.get("source_name", ""),
                        "chunk_index": chunk.get("chunk_index", 0),
                        "domain": chunk.get("domain", ""),
                        "chunk_type": chunk.get("chunk_type", "standard"),
                        "parent_chunk_id": chunk.get("parent_chunk_id", ""),
                        "context_header": chunk.get("context_header", ""),
                        "section_path": chunk.get("section_path", ""),
                        # Tranche 8: firm-knowledge tags. Empty strings
                        # for vault content; populated by Loop A ingest.
                        "source_type": chunk.get("source_type", ""),
                        "firm_knowledge_quality": chunk.get(
                            "firm_knowledge_quality", "",
                        ),
                        "firm_knowledge_artifact_id": chunk.get(
                            "firm_knowledge_artifact_id", "",
                        ),
                        "firm_knowledge_agent_id": chunk.get(
                            "firm_knowledge_agent_id", "",
                        ),
                        "firm_knowledge_audience": chunk.get(
                            "firm_knowledge_audience", "",
                        ),
                        "firm_knowledge_format": chunk.get(
                            "firm_knowledge_format", "",
                        ),
                        "firm_knowledge_discoverable_by": chunk.get(
                            "firm_knowledge_discoverable_by", "",
                        ),
                        "firm_knowledge_creator_id": chunk.get(
                            "firm_knowledge_creator_id", "",
                        ),
                        "firm_knowledge_workspace_id": chunk.get(
                            "firm_knowledge_workspace_id", "",
                        ),
                        # Phase H — two-column classification. Empty
                        # string default keeps back-compat with chunks
                        # ingested pre-Phase-H; the auto-classifier +
                        # connector / seeding paths populate these.
                        "provenance_source": chunk.get(
                            "provenance_source", "",
                        ),
                        "firm_knowledge_class": chunk.get(
                            "firm_knowledge_class", "",
                        ),
                    }
                    kwargs: dict[str, Any] = {"properties": props, "vector": vector}
                    if deterministic:
                        # Prefer an explicit ``chunk_id`` key when the
                        # caller supplied one; fall back to
                        # ``source_id:chunk_index`` which is unique
                        # within a document by construction.
                        cid = chunk.get("chunk_id") or (
                            f"{chunk.get('source_id', '')}:{chunk.get('chunk_index', 0)}"
                        )
                        seed = f"{tenant_id}:{cid}"
                        kwargs["uuid"] = str(
                            _uuid.uuid5(_uuid.NAMESPACE_DNS, seed),
                        )
                    batch.add_object(**kwargs)
                    stored += 1
            return stored

        try:
            result = await asyncio.to_thread(_sync_store)
            self._breaker.record_success()
            return result
        # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
        except Exception as e:
            self._breaker.record_failure()
            # Re-raise so the caller (ingestion task) can distinguish infra
            # failure from per-file failure via VectorStoreUnavailable.
            raise VectorStoreUnavailable(f"vector store write failed: {e}") from e

    # -----------------------------------------------------------------
    # Hybrid search (BM25 + semantic)
    # -----------------------------------------------------------------

    async def search(
        self,
        query_vector: list[float],
        tenant_id: str,
        query_text: str = "",
        top_k: int = 10,
        domain: str | None = None,
        source_ids: list[str] | None = None,
        min_score: float = 0.0,
        alpha: float | None = None,
        chunk_types: list[str] | None = None,
        source_types: list[str] | None = None,
        firm_classes: list[str] | None = None,
        firm_visibility_user_id: str | None = None,
        firm_visibility_workspace_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Hybrid search: combines BM25 keyword matching with vector similarity.
        Falls back to pure vector search if hybrid is unavailable.

        Args:
            query_vector: Embedding of the query
            tenant_id: Tenant isolation
            query_text: Raw query text for BM25 component
            top_k: Number of results
            domain: Optional industry filter
            source_ids: Optional file IDs to search within
            min_score: Minimum relevance threshold
            alpha: Semantic vs keyword weight (0=pure BM25, 1=pure vector)
            chunk_types: Optional filter for chunk_type (e.g. ["child", "standard"])
        """
        _require_tenant_id(tenant_id, "search")
        if self._client is None:
            await self.connect()
            if self._client is None:
                return []

        settings = get_settings()
        if alpha is None:
            alpha = settings.rag_hybrid_alpha

        def _sync_search() -> list[dict[str, Any]]:
            import weaviate.classes.query as wq

            collection = self._tenant_collection(
                COLLECTION_NAME,
                tenant_id,
                create=False,
            )
            if collection is None:
                return []

            # Build filters
            filters = wq.Filter.by_property("tenant_id").equal(tenant_id)
            if domain:
                filters = filters & wq.Filter.by_property("domain").equal(domain)
            if source_ids:
                filters = filters & wq.Filter.by_property("source_id").contains_any(source_ids)
            if chunk_types:
                filters = filters & wq.Filter.by_property("chunk_type").contains_any(chunk_types)
            source_type_filter = None
            if source_types:
                source_type_filter = wq.Filter.by_property(
                    "source_type",
                ).contains_any(source_types)
            firm_class_filter = None
            if firm_classes:
                firm_class_filter = wq.Filter.by_property(
                    "firm_knowledge_class",
                ).contains_any(firm_classes)
            if source_type_filter is not None and firm_class_filter is not None:
                filters = filters & (source_type_filter | firm_class_filter)
            elif source_type_filter is not None:
                filters = filters & source_type_filter
            elif firm_class_filter is not None:
                filters = filters & firm_class_filter

            if (
                firm_visibility_user_id is not None
                or firm_visibility_workspace_id is not None
            ):
                visibility = wq.Filter.by_property(
                    "firm_knowledge_discoverable_by",
                ).equal("tenant_wide")
                if firm_visibility_workspace_id:
                    visibility = visibility | (
                        wq.Filter.by_property(
                            "firm_knowledge_discoverable_by",
                        ).equal("workspace_only")
                        & wq.Filter.by_property(
                            "firm_knowledge_workspace_id",
                        ).equal(firm_visibility_workspace_id)
                    )
                if firm_visibility_user_id:
                    visibility = visibility | (
                        wq.Filter.by_property(
                            "firm_knowledge_discoverable_by",
                        ).equal("creator_only")
                        & wq.Filter.by_property(
                            "firm_knowledge_creator_id",
                        ).equal(firm_visibility_user_id)
                    )
                filters = filters & visibility

            # Try hybrid search first, fall back to near_vector
            try:
                if query_text:
                    import weaviate.classes.query as wq_hybrid
                    fusion = getattr(wq_hybrid, "HybridFusion", None)
                    # RELATIVE_SCORE normalises the fused score to 0–1, which is
                    # the scale every threshold in the pipeline assumes
                    # (semantic_search min_score=0.3, the 1.0-distance near_vector
                    # fallback). RANKED/RECIPROCAL_RANKED emit rank-fusion scores
                    # (~1/(60+rank) ≈ 0.016) that silently fail those thresholds
                    # and return zero results. Fall back to rank fusion only if
                    # the client lacks RELATIVE_SCORE.
                    fusion_type = None
                    if fusion is not None:
                        fusion_type = (
                            getattr(fusion, "RELATIVE_SCORE", None)
                            or getattr(fusion, "RANKED", None)
                            or getattr(fusion, "RECIPROCAL_RANKED", None)
                        )

                    hybrid_kwargs = dict(
                        query=query_text,
                        vector=query_vector,
                        alpha=alpha,
                        filters=filters,
                        limit=top_k,
                        return_metadata=wq.MetadataQuery(score=True),
                    )
                    if fusion_type is not None:
                        hybrid_kwargs["fusion_type"] = fusion_type

                    response = collection.query.hybrid(**hybrid_kwargs)
                else:
                    response = collection.query.near_vector(
                        near_vector=query_vector,
                        filters=filters,
                        limit=top_k,
                        return_metadata=wq.MetadataQuery(distance=True),
                    )
            # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
            except Exception as hybrid_err:
                logger.warning(f"Hybrid search failed, falling back to vector: {hybrid_err}")
                response = collection.query.near_vector(
                    near_vector=query_vector,
                    filters=filters,
                    limit=top_k,
                    return_metadata=wq.MetadataQuery(distance=True),
                )

            results = []
            for obj in response.objects:
                # Hybrid returns score directly; near_vector returns distance
                if hasattr(obj.metadata, "score") and obj.metadata.score is not None:
                    score = obj.metadata.score
                else:
                    distance = obj.metadata.distance or 0.0
                    score = 1.0 - distance

                if score >= min_score:
                    results.append({
                        "content": obj.properties.get("content", ""),
                        "score": score,
                        "source_id": obj.properties.get("source_id"),
                        "source_name": obj.properties.get("source_name"),
                        "chunk_id": str(obj.uuid),
                        "chunk_index": obj.properties.get("chunk_index", 0),
                        "domain": obj.properties.get("domain"),
                        "chunk_type": obj.properties.get("chunk_type", "standard"),
                        "parent_chunk_id": obj.properties.get("parent_chunk_id", ""),
                        "context_header": obj.properties.get("context_header", ""),
                        "section_path": obj.properties.get("section_path", ""),
                        # Tranche 8 — firm-knowledge tags. Empty for
                        # vault content; callers use source_type to
                        # branch.
                        "source_type": obj.properties.get("source_type", ""),
                        "firm_knowledge_quality": obj.properties.get(
                            "firm_knowledge_quality", "",
                        ),
                        "firm_knowledge_artifact_id": obj.properties.get(
                            "firm_knowledge_artifact_id", "",
                        ),
                        "firm_knowledge_agent_id": obj.properties.get(
                            "firm_knowledge_agent_id", "",
                        ),
                        "firm_knowledge_audience": obj.properties.get(
                            "firm_knowledge_audience", "",
                        ),
                        "firm_knowledge_format": obj.properties.get(
                            "firm_knowledge_format", "",
                        ),
                        "firm_knowledge_discoverable_by": obj.properties.get(
                            "firm_knowledge_discoverable_by", "",
                        ),
                        "firm_knowledge_creator_id": obj.properties.get(
                            "firm_knowledge_creator_id", "",
                        ),
                        "firm_knowledge_workspace_id": obj.properties.get(
                            "firm_knowledge_workspace_id", "",
                        ),
                        # Phase H — two-column classification. Empty
                        # default for back-compat with pre-Phase-H
                        # chunks. Firm Intelligence retrieval reads these
                        # to gate citation and denial-check semantics.
                        "provenance_source": obj.properties.get(
                            "provenance_source", "",
                        ),
                        "firm_knowledge_class": obj.properties.get(
                            "firm_knowledge_class", "",
                        ),
                    })

            return results

        try:
            return await asyncio.to_thread(_sync_search)
        # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            return []

    # -----------------------------------------------------------------
    # Parent expansion: search children, return parents for context
    # -----------------------------------------------------------------

    async def search_with_parent_expansion(
        self,
        query_vector: list[float],
        tenant_id: str,
        query_text: str = "",
        top_k: int = 10,
        **kwargs,
    ) -> list[dict[str, Any]]:
        """
        Search child chunks, then expand to parent chunks for richer context.
        Falls back to standard search if no hierarchical chunks exist.
        """
        _require_tenant_id(tenant_id, "search_with_parent_expansion")
        # Search children first (over-fetch 2x to ensure enough unique parents)
        child_results = await self.search(
            query_vector=query_vector,
            tenant_id=tenant_id,
            query_text=query_text,
            top_k=top_k * 2,
            chunk_types=["child", "standard"],
            **kwargs,
        )

        if not child_results:
            return []

        # Collect parent IDs from matched children AND the source_ids
        # those children came from. Phase 7 M12: we pass the whitelist
        # to _fetch_by_chunk_ids so a crafted parent_chunk_id can't
        # pull back a parent chunk belonging to a different document.
        parent_ids = set()
        source_id_whitelist: set[str] = set()
        standard_results = []
        child_scores: dict[str, float] = {}

        for r in child_results:
            src = r.get("source_id")
            if src:
                source_id_whitelist.add(str(src))
            pid = r.get("parent_chunk_id", "")
            if pid and r.get("chunk_type") == "child":
                if pid not in child_scores or r["score"] > child_scores[pid]:
                    child_scores[pid] = r["score"]
                parent_ids.add(pid)
            else:
                standard_results.append(r)

        if not parent_ids:
            return child_results[:top_k]

        # Fetch parent chunks by their chunk_ids, gated on source_id.
        parents = await self._fetch_by_chunk_ids(
            list(parent_ids), tenant_id,
            source_id_whitelist=source_id_whitelist or None,
        )

        # Merge parents with their best child scores
        for parent in parents:
            cid = parent.get("chunk_id", "")
            parent["score"] = child_scores.get(cid, parent.get("score", 0.5))

        # Combine parents + standard, sort by score, return top_k
        combined = parents + standard_results
        combined.sort(key=lambda x: x["score"], reverse=True)
        return combined[:top_k]

    async def get_chunks_by_ids(
        self,
        chunk_ids: list[str],
        tenant_id: str,
    ) -> dict[str, dict[str, Any]] | None:
        """Fetch chunks by Weaviate UUID for ANY chunk_type.

        Phase A4 — provenance resolution. Returns a dict keyed on the
        canonical chunk_id (UUID string) so the caller can detect missing
        chunks via key absence.

        2026-06-11 tri-state contract: returns ``None`` when the store is
        UNAVAILABLE (no client / query error — caller must SKIP
        validation), and ``{}`` when the store answered and none of the
        ids exist (legitimately means every queried id is fabricated —
        caller should FAIL those markers). The old contract conflated the
        two, so fabricated citations were skipped as "unavailable".

        Unlike :meth:`_fetch_by_chunk_ids` this does NOT filter by
        ``chunk_type`` — a PROV marker may point at a parent, child,
        or standard chunk and all are legitimate citation anchors.
        """
        _require_tenant_id(tenant_id, "get_chunks_by_ids")
        if self._client is None:
            return None
        if not chunk_ids:
            return {}

        dedup_ids = list(dict.fromkeys(chunk_ids))  # preserve order, drop dupes

        def _sync() -> dict[str, dict[str, Any]] | None:
            import weaviate.classes.query as wq
            collection = self._tenant_collection(
                COLLECTION_NAME,
                tenant_id,
                create=False,
            )
            if collection is None:
                return {}

            results: dict[str, dict[str, Any]] = {}
            try:
                # 2026-06-11 — the pre-fix query fetched the first N chunks
                # of the WHOLE TENANT and intersected with the wanted ids:
                # for any tenant with more chunks than the page size the
                # queried ids almost never sat inside that arbitrary page,
                # so PROV validation reported "weaviate_unavailable" while
                # Weaviate was up and the chunks existed. Filter by the
                # ids themselves — UUID-shaped ids via by_id(), anything
                # else via the chunk_id_str property, arms OR'd together.
                import uuid as _uuid

                def _is_uuid(v: str) -> bool:
                    try:
                        _uuid.UUID(v)
                        return True
                    except (ValueError, AttributeError, TypeError):
                        return False

                # NOTE: chunk_id_str is NOT a schema property on
                # CyrenzaDocuments (filtering on it hard-fails with a GRPC
                # schema error — live-verified 2026-06-11); ids resolve by
                # Weaviate UUID only. Non-UUID ids can't resolve — same
                # outcome as pre-fix, now explicit.
                uuid_ids = [i for i in dedup_ids if _is_uuid(i)]
                if not uuid_ids:
                    return {}
                filters = (
                    wq.Filter.by_property("tenant_id").equal(tenant_id)
                    & wq.Filter.by_id().contains_any(uuid_ids)
                )
                response = collection.query.fetch_objects(
                    filters=filters,
                    limit=max(len(dedup_ids) * 2, 50),
                )
                wanted = set(dedup_ids)
                for obj in response.objects:
                    uuid_str = str(obj.uuid)
                    alt_id = obj.properties.get("chunk_id_str", "") or ""
                    matched_id = uuid_str if uuid_str in wanted else (
                        alt_id if alt_id in wanted else None
                    )
                    if matched_id is None:
                        continue
                    results[matched_id] = {
                        "chunk_id": uuid_str,
                        "source_id": obj.properties.get("source_id"),
                        "source_name": obj.properties.get("source_name"),
                        "chunk_type": obj.properties.get("chunk_type"),
                        "chunk_index": obj.properties.get("chunk_index", 0),
                        "content_preview": (
                            obj.properties.get("content", "")[:200]
                        ),
                    }
            # rationale: vector store best-effort; tri-state contract — None signals "store unavailable, skip validation"
            except Exception as e:
                logger.warning(
                    "get_chunks_by_ids_failed",
                    error=str(e)[:200], tenant_id=tenant_id,
                )
                return None

            return results

        return await asyncio.to_thread(_sync)

    async def _fetch_by_chunk_ids(
        self,
        chunk_ids: list[str],
        tenant_id: str,
        *,
        source_id_whitelist: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch specific chunks by their Weaviate UUIDs.

        Phase 7 M12: when *source_id_whitelist* is provided, only
        chunks whose ``source_id`` appears in the whitelist are
        returned. Protects against a crafted ``parent_chunk_id`` on a
        child chunk pulling a parent from a different document.
        """
        _require_tenant_id(tenant_id, "_fetch_by_chunk_ids")
        if self._client is None or not chunk_ids:
            return []

        def _sync():
            import weaviate.classes.query as wq
            collection = self._tenant_collection(
                COLLECTION_NAME,
                tenant_id,
                create=False,
            )
            if collection is None:
                return []

            # Filter by chunk_type=parent and tenant
            filters = (
                wq.Filter.by_property("tenant_id").equal(tenant_id)
                & wq.Filter.by_property("chunk_type").equal("parent")
            )

            results = []
            try:
                response = collection.query.fetch_objects(
                    filters=filters,
                    limit=len(chunk_ids) + 10,
                )
                for obj in response.objects:
                    uuid_match = (
                        str(obj.uuid) in chunk_ids
                        or obj.properties.get("chunk_id_str", "") in chunk_ids
                    )
                    if not uuid_match:
                        continue
                    src_id = obj.properties.get("source_id")
                    # Phase 7 M12: enforce source_id whitelist when set.
                    if source_id_whitelist is not None:
                        if not src_id or str(src_id) not in source_id_whitelist:
                            continue
                    results.append({
                        "content": obj.properties.get("content", ""),
                        "score": 0.0,
                        "source_id": src_id,
                        "source_name": obj.properties.get("source_name"),
                        "chunk_id": str(obj.uuid),
                        "chunk_index": obj.properties.get("chunk_index", 0),
                        "domain": obj.properties.get("domain"),
                        "chunk_type": "parent",
                        "context_header": obj.properties.get("context_header", ""),
                        "section_path": obj.properties.get("section_path", ""),
                    })
            # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
            except Exception as e:
                logger.warning(f"Parent chunk fetch failed: {e}")

            return results

        return await asyncio.to_thread(_sync)

    # -----------------------------------------------------------------
    # Delete
    # -----------------------------------------------------------------

    async def delete_by_source(self, source_id: str, tenant_id: str) -> int:
        """Delete all chunks for a given source document."""
        _require_tenant_id(tenant_id, "delete_by_source")
        if self._client is None:
            return 0

        def _sync_delete() -> int:
            import weaviate.classes.query as wq
            collection = self._tenant_collection(
                COLLECTION_NAME,
                tenant_id,
                create=False,
            )
            if collection is None:
                return 0
            result = collection.data.delete_many(
                where=wq.Filter.by_property("source_id").equal(source_id)
                & wq.Filter.by_property("tenant_id").equal(tenant_id)
            )
            return result.successful if hasattr(result, "successful") else 0

        try:
            return await asyncio.to_thread(_sync_delete)
        # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
        except Exception as e:
            logger.error(f"Failed to delete vectors: {e}")
            return 0

    async def list_source_ids(
        self,
        tenant_id: str,
        *,
        source_type: str | None = None,
    ) -> set[str]:
        """Return the distinct ``source_id`` values stored in Weaviate for
        a tenant. Phase 7 H3: used by the vault reconciler to detect
        orphan chunks whose VaultFileRow is hard-deleted (e.g. Postgres
        purged but Weaviate cascade failed).

        Weaviate doesn't expose a native DISTINCT query; we page the
        collection with a cheap single-property fetch and de-dup on
        the client. Bounded-memory: the expected result set is the
        live source-id count for the tenant, which is far below
        per-worker RAM budgets.
        """
        _require_tenant_id(tenant_id, "list_source_ids")
        if self._client is None:
            return set()

        def _sync_list() -> set[str]:
            collection = self._tenant_collection(
                COLLECTION_NAME,
                tenant_id,
                create=False,
            )
            if collection is None:
                return set()
            seen: set[str] = set()
            # Weaviate returns up to ``limit`` per call; we page until
            # no more results come back. 500 per page is comfortable on
            # a reasonable connection and caps memory at ~50 KB per page.
            iterator = collection.iterator(
                include_vector=False,
                return_properties=["source_id", "source_type", "tenant_id"],
            )
            for obj in iterator:
                props = getattr(obj, "properties", None) or {}
                src = props.get("source_id")
                _tid = props.get("tenant_id")
                if _tid and _tid != tenant_id:
                    continue
                if source_type is not None and str(
                    props.get("source_type") or "",
                ) != source_type:
                    continue
                if src:
                    seen.add(str(src))
            return seen

        try:
            return await asyncio.to_thread(_sync_list)
        # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
        except Exception as e:
            logger.warning(f"list_source_ids failed: {e}")
            return set()

    async def firm_knowledge_corpus_audit(
        self,
        tenant_id: str,
        *,
        firm_knowledge_class: str | None = None,
        provenance_source: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Admin transparency over the firm-knowledge corpus (M4 Phase 1).

        Returns server-side aggregate counts grouped by
        ``firm_knowledge_class`` and ``provenance_source`` (cheap +
        accurate — the headline "what's indexed" numbers), plus a
        document-level sample page (deduped by ``source_id``) honouring
        the optional class / provenance filter. Read-only; never mutates
        the index.
        """
        _require_tenant_id(tenant_id, "firm_knowledge_corpus_audit")
        _empty = {
            "counts_by_class": {}, "counts_by_provenance": {},
            "total": 0, "items": [], "truncated": False,
        }
        if self._client is None:
            await self.connect()
            if self._client is None:
                return dict(_empty)

        def _sync() -> dict[str, Any]:
            import weaviate.classes.aggregate as wa
            import weaviate.classes.query as wq

            collection = self._tenant_collection(
                COLLECTION_NAME,
                tenant_id,
                create=False,
            )
            if collection is None:
                return dict(_empty)
            base = wq.Filter.by_property("tenant_id").equal(tenant_id)

            def _grouped(prop: str) -> dict[str, int]:
                try:
                    res = collection.aggregate.over_all(
                        filters=base,
                        group_by=wa.GroupByAggregate(prop=prop),
                        total_count=True,
                    )
                    out: dict[str, int] = {}
                    for g in res.groups:
                        key = g.grouped_by.value if g.grouped_by else ""
                        out[str(key) if key else "(unset)"] = int(
                            g.total_count or 0
                        )
                    return out
                # rationale: aggregate best-effort; an empty group map degrades the audit, not the request
                except Exception as e:
                    logger.warning(f"corpus_audit aggregate {prop} failed: {e}")
                    return {}

            counts_by_class = _grouped("firm_knowledge_class")
            counts_by_provenance = _grouped("provenance_source")
            total = sum(counts_by_class.values()) if counts_by_class else 0

            # Document-level browse page. Apply optional filters, then
            # dedup chunks → one row per source_id (over-fetch so the
            # deduped page can still fill ``limit``).
            filt = base
            if firm_knowledge_class:
                filt = filt & wq.Filter.by_property(
                    "firm_knowledge_class"
                ).equal(firm_knowledge_class)
            if provenance_source:
                filt = filt & wq.Filter.by_property(
                    "provenance_source"
                ).equal(provenance_source)

            page = max(1, int(limit))
            fetch_limit = page * 4
            resp = collection.query.fetch_objects(
                filters=filt,
                limit=fetch_limit,
                return_properties=[
                    "source_id", "source_name", "firm_knowledge_class",
                    "provenance_source", "domain", "content",
                    "firm_knowledge_artifact_id",
                ],
            )
            seen: dict[str, dict] = {}
            for obj in resp.objects:
                p = obj.properties or {}
                sid = str(p.get("source_id") or "")
                if not sid:
                    continue
                if sid in seen:
                    seen[sid]["chunk_count"] += 1
                    continue
                content = p.get("content") or ""
                seen[sid] = {
                    "source_id": sid,
                    "source_name": p.get("source_name") or "",
                    "firm_knowledge_class": p.get("firm_knowledge_class") or "",
                    "provenance_source": p.get("provenance_source") or "",
                    "domain": p.get("domain") or "",
                    "artifact_id": p.get("firm_knowledge_artifact_id") or "",
                    "preview": content[:200],
                    "chunk_count": 1,
                }
            items = list(seen.values())[:page]
            return {
                "counts_by_class": counts_by_class,
                "counts_by_provenance": counts_by_provenance,
                "total": total,
                "items": items,
                "truncated": len(resp.objects) >= fetch_limit,
            }

        try:
            return await asyncio.to_thread(_sync)
        # rationale: vector store best-effort; an empty audit is acceptable when Weaviate is degraded
        except Exception as e:
            logger.warning(f"firm_knowledge_corpus_audit failed: {e}")
            return dict(_empty)

    # -----------------------------------------------------------------
    # Memory-specific operations (CyrenzaMemories collection)
    # -----------------------------------------------------------------

    async def store_memory_vector(
        self,
        memory_id: str,
        content: str,
        tenant_id: str,
        user_id: str,
        memory_type: str,
        vector: list[float],
    ) -> bool:
        """Store a single memory embedding in the memories collection."""
        _require_tenant_id(tenant_id, "store_memory_vector")
        if self._client is None:
            await self.connect()
            if self._client is None:
                return False

        try:
            def _sync():
                collection = self._tenant_collection(
                    MEMORY_COLLECTION,
                    tenant_id,
                    create=True,
                )
                if collection is None:
                    raise VectorStoreUnavailable("memory collection unavailable")
                collection.data.insert(
                    properties={
                        "content": content,
                        "tenant_id": tenant_id,
                        "user_id": user_id,
                        "memory_id": memory_id,
                        "memory_type": memory_type,
                    },
                    vector=vector,
                )
                return True

            return await asyncio.to_thread(_sync)
        # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
        except Exception as e:
            logger.error("memory_vector_store_failed", memory_id=memory_id, error=str(e))
            return False

    async def search_memories(
        self,
        query_vector: list[float],
        tenant_id: str,
        user_id: str,
        top_k: int = 20,
        min_score: float = 0.2,
    ) -> list[dict[str, Any]]:
        """Semantic search across user's memories. Filtered by tenant + user."""
        _require_tenant_id(tenant_id, "search_memories")
        if self._client is None:
            await self.connect()
            if self._client is None:
                return []

        try:
            import weaviate.classes.query as wq

            def _sync():
                collection = self._tenant_collection(
                    MEMORY_COLLECTION,
                    tenant_id,
                    create=False,
                )
                if collection is None:
                    return []
                filters = (
                    wq.Filter.by_property("tenant_id").equal(tenant_id)
                    & wq.Filter.by_property("user_id").equal(user_id)
                )
                response = collection.query.near_vector(
                    near_vector=query_vector,
                    filters=filters,
                    limit=top_k,
                    return_metadata=wq.MetadataQuery(distance=True),
                )
                results = []
                for obj in response.objects:
                    distance = obj.metadata.distance or 0.0
                    score = 1.0 - distance
                    if score >= min_score:
                        results.append({
                            "memory_id": obj.properties.get("memory_id", ""),
                            "content": obj.properties.get("content", ""),
                            "score": score,
                            "memory_type": obj.properties.get("memory_type", ""),
                        })
                return results

            return await asyncio.to_thread(_sync)
        # rationale: vector store best-effort; degraded retrieval is acceptable when alternate paths exist
        except Exception as e:
            logger.error("memory_vector_search_failed", error=str(e))
            return []

    async def close(self) -> None:
        client = self._client
        self._client = None
        if client:
            client.close()


# Module singleton
_store: VectorStore | None = None


async def get_vector_store() -> VectorStore:
    global _store
    if _store is None:
        _store = VectorStore()
        await _store.connect()
    return _store


async def close_vector_store() -> None:
    """Close and release the process-wide Weaviate client."""
    global _store
    store = _store
    _store = None
    if store is not None:
        await store.close()
