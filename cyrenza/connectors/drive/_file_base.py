"""Phase H.5 batch 2 (2026-05-16) — shared file-connector primitives.

Every file connector (Google Drive / OneDrive / SharePoint / Box)
needs the same shape:

  1. A way to classify each file by ownership relative to the
     firm's domain set, so the chunk lands in Weaviate with the
     right ``firm_knowledge_class``.
  2. A normalised one-file-per-resource format that the vault
     ingestion task can consume.
  3. A subclass hook for the provider-specific list + download
     calls.

Classification heuristic (similar to email direction but for files):

  * File OWNER's email domain matches firm → ``firm_authored_legacy``.
    The firm produced + uploaded it; counts as firm work product.
  * Owner is external AND firm user has access (i.e., the file is
    shared INTO the firm) → ``firm_received``.
  * No discoverable owner (anonymous public file, system metadata
    missing) → ``unclassified`` (auto-classifier picks up).
"""

from __future__ import annotations

import logging
import re
from abc import abstractmethod
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass, field
from datetime import datetime

from cyrenza.connectors.base import BaseConnector, ConnectorContext
from cyrenza.knowledge.policies import FirmKnowledgeClass

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Ownership classification.
# ---------------------------------------------------------------------------


@dataclass
class FileOwnership:
    """Result of analysing a file's owner / shared-by metadata.

    The classification flows directly to ``firm_knowledge_class``:

      * ``firm_owned`` → ``firm_authored_legacy`` (firm produced it)
      * ``firm_received`` → ``firm_received`` (external party shared it
        with the firm)
      * ``unknown`` → ``unclassified`` (auto-classifier picks up)
    """
    direction: str  # firm_owned | firm_received | unknown
    owner_domain: str | None = None

    @property
    def firm_knowledge_class(self) -> str:
        if self.direction == "firm_owned":
            return FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
        if self.direction == "firm_received":
            return FirmKnowledgeClass.FIRM_RECEIVED.value
        return FirmKnowledgeClass.UNCLASSIFIED.value


_EMAIL_DOMAIN_RE = re.compile(
    r"@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})", re.IGNORECASE,
)


def _domain_of(email: str | None) -> str | None:
    if not email:
        return None
    m = _EMAIL_DOMAIN_RE.search(email)
    return m.group(1).lower() if m else None


def classify_file_ownership(
    *,
    owner_email: str | None,
    shared_by_email: str | None = None,
    firm_domains: Iterable[str],
) -> FileOwnership:
    """Classify a file by owner direction relative to firm domains.

    Rules (in precedence order):

      1. Owner-email domain matches firm → ``firm_owned``.
      2. Owner-email domain is external AND shared_by_email is
         from the firm (i.e., the firm user has the file via
         someone shared it back) → ``firm_received``.
      3. Owner is external + no firm signal → ``firm_received``
         (a tenant connecting their drive only sees files they
         can access; presence in the listing implies access).
      4. No owner info at all → ``unknown`` → auto-classifier
         picks up.
    """
    firm_set = {d.strip().lower() for d in firm_domains if d}
    owner_dom = _domain_of(owner_email)
    if owner_dom and owner_dom in firm_set:
        return FileOwnership(direction="firm_owned", owner_domain=owner_dom)
    if owner_dom and owner_dom not in firm_set:
        # External owner. If shared_by is also external (or unknown)
        # we still classify firm_received because the file is in
        # the firm user's listing (they have access).
        return FileOwnership(direction="firm_received", owner_domain=owner_dom)
    # No owner info — pre-Phase-H upgrade path. Let the auto-
    # classifier pick this one up on ingest.
    return FileOwnership(direction="unknown", owner_domain=None)


# ---------------------------------------------------------------------------
# Normalised file shape.
# ---------------------------------------------------------------------------


@dataclass
class NormalisedFile:
    """One file resource normalised for vault ingestion.

    The provider-specific connector hands a NormalisedFile to the
    base sync loop; the base classifies + stages it.
    """
    file_id: str
    name: str
    mime_type: str
    content_bytes: bytes
    owner_email: str | None = None
    shared_by_email: str | None = None
    folder_path: str | None = None
    modified_at_iso: str | None = None
    metadata: dict = field(default_factory=dict)

    def doc_type(self) -> str:
        """Best-effort mapping from MIME or filename → vault doc_type."""
        mt = (self.mime_type or "").lower()
        name = (self.name or "").lower()
        if "pdf" in mt or name.endswith(".pdf"):
            return "pdf"
        if "wordprocessingml" in mt or name.endswith((".docx", ".doc")):
            return "docx"
        if "spreadsheetml" in mt or name.endswith((".xlsx", ".xls")):
            return "xlsx"
        if "presentationml" in mt or name.endswith((".pptx", ".ppt")):
            return "pptx"
        if name.endswith((".md", ".markdown")) or "markdown" in mt:
            return "markdown"
        if name.endswith(".csv") or "csv" in mt:
            return "csv"
        if name.endswith((".html", ".htm")) or "html" in mt:
            return "html"
        if name.endswith(".json") or "json" in mt:
            return "json"
        return "txt"


# ---------------------------------------------------------------------------
# FileConnectorBase — shared sync orchestration.
# ---------------------------------------------------------------------------


class FileConnectorBase(BaseConnector):
    """Shared sync orchestration for every file connector.

    Subclasses implement:

      * ``connector_type`` / ``display_name``
        — connector metadata.
      * ``authenticate`` / ``test_connection`` /
        ``list_resources`` — provider-specific API integration.
      * ``_authenticated_user_email`` — return the OAuth-connected
        user's email for firm-domain derivation.
      * ``_fetch_files`` — yield NormalisedFile objects with
        ``content_bytes`` already populated.

    The base ``sync`` implementation:

      1. Resolves the firm-domain set via the user's email.
      2. Iterates files from ``_fetch_files``.
      3. Classifies each by ownership (firm_owned / firm_received /
         unknown).
      4. Stages via ``_store_synced_file`` with the matching class.
      5. Tracks per-class counts in ``SyncResult.source_metadata``.
    """

    async def get_firm_domains(self, ctx: ConnectorContext) -> set[str]:
        """Default firm-domain resolution: the OAuth user's email."""
        user_email = await self._authenticated_user_email(ctx)
        if user_email:
            d = _domain_of(user_email)
            return {d} if d else set()
        return set()

    async def _authenticated_user_email(
        self, ctx: ConnectorContext,
    ) -> str | None:
        """Return the email of the user the OAuth tokens belong to.
        Default returns None → classification falls back to
        ``unknown`` for every file."""
        return None

    @abstractmethod
    def _fetch_files(
        self, ctx: ConnectorContext,
        *,
        since: datetime | None = None,
        resource_ids: list[str] | None = None,
    ) -> AsyncIterator[NormalisedFile]:
        """Yield files with provider-specific pagination and download."""
        ...

    async def sync(
        self, ctx: ConnectorContext, options: object,
    ):
        from cyrenza.connectors.base import SyncResult

        result = SyncResult()
        firm_domains = await self.get_firm_domains(ctx)
        per_class_counts: dict[str, int] = {}
        per_direction_counts: dict[str, int] = {}
        imported_files: list[dict[str, object]] = []

        since = getattr(options, "since", None)
        resource_ids = getattr(options, "resource_ids", None) or None

        async for f in self._fetch_files(
            ctx, since=since, resource_ids=resource_ids,
        ):
            try:
                ownership = classify_file_ownership(
                    owner_email=f.owner_email,
                    shared_by_email=f.shared_by_email,
                    firm_domains=firm_domains,
                )
                cls = ownership.firm_knowledge_class
                per_class_counts[cls] = per_class_counts.get(cls, 0) + 1
                per_direction_counts[ownership.direction] = (
                    per_direction_counts.get(ownership.direction, 0) + 1
                )
                file_id = await self._store_synced_file(
                    filename=f.name,
                    content_bytes=f.content_bytes,
                    document_type=f.doc_type(),
                    ctx=ctx,
                    folder=(
                        f"_connectors/{self.connector_type}/"
                        + (f.folder_path or "files").strip("/")
                    ),
                    source_reference=f.file_id,
                    source_path=f.folder_path,
                    firm_knowledge_class=cls,
                )
                result.files_synced += 1
                result.total_bytes += len(f.content_bytes)
                result.file_ids.append(file_id)
                imported_files.append({
                    "vault_file_id": file_id,
                    "source_reference": f.file_id,
                    "source_path": f.folder_path,
                    "metadata": dict(f.metadata or {}),
                })
            # rationale: per-file failure shouldn't sink the batch;
            # error logged + count incremented.
            except Exception as e:
                result.files_failed += 1
                result.errors.append(
                    f"file {f.file_id[:24]}: {type(e).__name__}: {e}"
                )
                logger.warning(
                    "file_connector_file_failed",
                    extra={
                        "connector": self.connector_type,
                        "file_id": f.file_id,
                        "error": str(e)[:200],
                    },
                )

        result.source_metadata = {
            "firm_domains": sorted(firm_domains),
            "per_class_counts": per_class_counts,
            "per_direction_counts": per_direction_counts,
            "imported_files": imported_files,
        }
        result.resources_synced = ["files"]
        return result


__all__ = [
    "FileConnectorBase",
    "FileOwnership",
    "NormalisedFile",
    "classify_file_ownership",
]
