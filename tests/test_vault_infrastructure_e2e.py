"""Combined live infrastructure proof for the secure Vault boundary."""

from __future__ import annotations

import hashlib
import io
import os
import uuid
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

pytestmark = pytest.mark.vault_infra


def _require_environment() -> tuple[str, str, str, str]:
    if os.getenv("CYRENZA_VAULT_INFRA") != "1":
        pytest.skip("set CYRENZA_VAULT_INFRA=1 to run live Vault infrastructure")
    return (
        os.environ["CYRENZA_TEST_DB_URL"],
        os.environ["CYRENZA_TEST_S3_ENDPOINT"],
        os.environ["CYRENZA_TEST_CLAMAV_HOST"],
        os.environ.get("CYRENZA_TEST_CLAMAV_PORT", "3310"),
    )


def _scanned_cre_pdf() -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1700, 1000), "white")
    draw = ImageDraw.Draw(image)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    if not Path(font_path).is_file():
        font_path = "/System/Library/Fonts/Supplemental/Arial.ttf"
    font = ImageFont.truetype(font_path, 52)
    lines = (
        "ATLANTIC QUARTER RENT ROLL",
        "ATLANTIC GROCER SUITE G01",
        "MONTHLY RENT R367,500",
        "LEASE EXPIRY 30 JUNE 2031",
    )
    for index, line in enumerate(lines):
        draw.text((90, 100 + index * 160), line, fill="black", font=font)
    image_buffer = io.BytesIO()
    image.convert("RGB").save(image_buffer, format="PDF", resolution=150)
    return image_buffer.getvalue()


class _Upload:
    filename = "atlantic-quarter-rent-roll.pdf"
    content_type = "application/pdf"

    def __init__(self, payload: bytes):
        self._payload = payload
        self._offset = 0

    async def read(self, size: int = -1) -> bytes:
        if self._offset >= len(self._payload):
            return b""
        end = len(self._payload) if size < 0 else self._offset + size
        chunk = self._payload[self._offset:end]
        self._offset += len(chunk)
        return chunk


@pytest.mark.asyncio
async def test_live_upload_quarantine_scan_promote_ocr_and_download(
    monkeypatch, request,
):
    database_url, endpoint, clamav_host, clamav_port = _require_environment()

    from cyrenza.config import Settings
    from cyrenza.models import (
        PendingIngestionRow,
        TenantRow,
        UserRow,
        VaultDocumentPageRow,
        VaultFileRow,
        WorkspaceRow,
    )
    from cyrenza.vault.ingestion_task import ingest_vault_file
    from cyrenza.vault.malware import check_clamav_health
    from cyrenza.vault.parser_boundary import validate_linux_parser_sandbox
    from cyrenza.vault.storage import (
        _s3_client,
        file_chunk_iterator,
        stage_upload,
        store_staged_file,
    )

    run_id = uuid.uuid4().hex[:12]
    quarantine_bucket = f"cyrenza-quarantine-{run_id}"
    trusted_bucket = f"cyrenza-trusted-{run_id}"
    settings = Settings(
        storage_backend="s3",
        s3_endpoint_url=endpoint,
        s3_region="us-east-1",
        s3_access_key=os.environ["CYRENZA_TEST_S3_ACCESS_KEY"],
        s3_secret_key=os.environ["CYRENZA_TEST_S3_SECRET_KEY"],
        s3_quarantine_bucket=quarantine_bucket,
        s3_trusted_bucket=trusted_bucket,
        vault_malware_scan_mode="clamav",
        vault_clamav_host=clamav_host,
        vault_clamav_port=int(clamav_port),
        vault_clamav_timeout_seconds=30.0,
        vault_clamav_max_signature_age_hours=48,
        vault_parser_timeout_seconds=120,
        vault_parser_memory_mb=1024,
        vault_parser_max_output_mb=50,
        vault_parser_isolation_mode=os.environ.get(
            "CYRENZA_TEST_PARSER_ISOLATION", "resource",
        ),
        vault_parser_require_seccomp=(
            os.environ.get("CYRENZA_TEST_PARSER_SECCOMP") == "1"
        ),
        weaviate_url=os.environ.get(
            "CYRENZA_TEST_WEAVIATE_URL", "http://127.0.0.1:8080",
        ),
        weaviate_api_key=os.environ.get("CYRENZA_TEST_WEAVIATE_API_KEY", ""),
        weaviate_grpc_port=int(
            os.environ.get("CYRENZA_TEST_WEAVIATE_GRPC_PORT", "50051"),
        ),
    )
    health = await check_clamav_health(settings)
    assert health.signature_age_seconds <= 48 * 3600
    client = _s3_client(settings)
    client.create_bucket(Bucket=quarantine_bucket)
    client.create_bucket(Bucket=trusted_bucket)
    client.put_bucket_versioning(
        Bucket=trusted_bucket,
        VersioningConfiguration={"Status": "Enabled"},
    )

    def clean_test_buckets() -> None:
        for bucket in (quarantine_bucket, trusted_bucket):
            try:
                versions = client.list_object_versions(Bucket=bucket)
                retained = [
                    *versions.get("Versions", []),
                    *versions.get("DeleteMarkers", []),
                ]
                if retained:
                    client.delete_objects(
                        Bucket=bucket,
                        Delete={
                            "Objects": [
                                {"Key": item["Key"], "VersionId": item["VersionId"]}
                                for item in retained
                            ],
                            "Quiet": True,
                        },
                    )
                client.delete_bucket(Bucket=bucket)
            except Exception:
                # The primary failure is more useful than cleanup noise when an
                # infrastructure service has already become unavailable.
                pass

    request.addfinalizer(clean_test_buckets)

    monkeypatch.setattr("cyrenza.vault.storage.get_settings", lambda: settings)
    monkeypatch.setattr("cyrenza.vault.malware.get_settings", lambda: settings)
    monkeypatch.setattr("cyrenza.vault.parser_boundary.get_settings", lambda: settings)
    if settings.vault_parser_isolation_mode == "bubblewrap":
        sandbox_controls = await validate_linux_parser_sandbox()
        assert all(sandbox_controls.values())
    platform_stack = os.environ.get("CYRENZA_PLATFORM_STACK") == "1"
    if platform_stack:
        from cyrenza.rag.vector_store import close_vector_store

        await close_vector_store()
        monkeypatch.setattr("cyrenza.rag.ingestion.get_settings", lambda: settings)
        monkeypatch.setattr("cyrenza.rag.vector_store.get_settings", lambda: settings)

        async def deterministic_embeddings(texts: list[str]) -> list[list[float]]:
            return [
                [
                    1.0,
                    float("RENT" in text.upper()),
                    float("LEASE" in text.upper()),
                    0.5,
                ]
                for text in texts
            ]

        monkeypatch.setattr(
            "cyrenza.rag.ingestion.async_embed_batch",
            deterministic_embeddings,
        )
    else:
        monkeypatch.setattr(
            "cyrenza.rag.ingestion.ingest_document",
            AsyncMock(return_value=1),
        )
    monkeypatch.setattr(
        "cyrenza.knowledge.document_graph.extract_and_store_entities",
        AsyncMock(return_value=0),
    )

    engine = create_async_engine(database_url, pool_pre_ping=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr("cyrenza.db._worker_session_factory", sessions)

    tenant_id = f"tenant-{run_id}"
    user_id = f"user-{run_id}"
    workspace_id = f"workspace-{run_id}"
    async with sessions() as session:
        session.add(TenantRow(id=tenant_id, name="Vault Infra Firm", slug=tenant_id))
        session.add(UserRow(
            id=user_id, tenant_id=tenant_id, email=f"{user_id}@example.test",
        ))
        await session.flush()
        session.add(WorkspaceRow(
            id=workspace_id,
            tenant_id=tenant_id,
            name="Vault Infrastructure",
            slug=workspace_id,
            owner_id=user_id,
        ))
        await session.commit()

        payload = _scanned_cre_pdf()
        staged = await stage_upload(_Upload(payload))
        try:
            uploaded = await store_staged_file(
                staged=staged,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                folder_id=None,
                db=session,
            )
        finally:
            await staged.cleanup()
        row = await session.get(VaultFileRow, uploaded.file_id)
        assert row is not None
        assert row.status == "quarantined"
        assert row.storage_path.startswith("quarantine/")
        pending = PendingIngestionRow(
            file_id=row.id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            storage_path=row.storage_path,
            filename=row.filename,
            document_type=row.document_type,
            status="pending",
        )
        session.add(pending)
        await session.commit()
        pending_id = pending.id

    await ingest_vault_file(pending_id)

    async with sessions() as session:
        row = await session.get(VaultFileRow, uploaded.file_id)
        pending = await session.get(PendingIngestionRow, pending_id)
        assert row is not None and pending is not None
        assert row.status == "ready"
        assert row.security_status == "clean"
        assert "clamav" in (row.security_scan_engine or "")
        assert row.storage_path.startswith("trusted/")
        assert row.is_indexed is True
        assert pending.status == "completed"
        page = await session.scalar(
            __import__("sqlalchemy").select(VaultDocumentPageRow).where(
                VaultDocumentPageRow.vault_file_id == row.id,
            )
        )
        assert page is not None
        assert page.processing_state == "ocr_complete"
        assert page.text_length > 50
        assert page.extraction_version == "reader-v3"
        assert any(
            "ATLANTIC" in str(region.get("text") or "").upper()
            for region in page.layout_regions
        )
        assert all(
            len(region.get("bbox") or ()) == 4
            for region in page.layout_regions
        )

        downloaded = bytearray()
        async for chunk in file_chunk_iterator(
            row.storage_path, backend=row.storage_backend,
        ):
            downloaded.extend(chunk)
        assert bytes(downloaded) == payload
        assert hashlib.sha256(downloaded).hexdigest() == row.content_hash

        if platform_stack:
            from cyrenza.rag.vector_store import get_vector_store

            store = await get_vector_store()
            results = await store.search(
                query_vector=[1.0, 1.0, 1.0, 0.5],
                tenant_id=tenant_id,
                query_text="Atlantic Quarter monthly rent lease expiry",
                source_ids=[row.id],
                top_k=10,
                min_score=0.0,
            )
            assert results
            assert {result["source_id"] for result in results} == {row.id}
            assert any("ATLANTIC" in result["content"].upper() for result in results)

    if platform_stack:
        from redis.asyncio import from_url as redis_from_url

        redis_url = os.environ["CYRENZA_TEST_REDIS_URL"]
        redis = redis_from_url(redis_url, decode_responses=True)
        key = f"platform-proof:{tenant_id}:{uploaded.file_id}"
        try:
            assert await redis.set(key, uploaded.file_id, ex=60, nx=True) is True
            assert await redis.get(key) == uploaded.file_id
        finally:
            await redis.delete(key)
            await redis.aclose()

    quarantine_objects = client.list_objects_v2(
        Bucket=quarantine_bucket,
    ).get("Contents", [])
    trusted_objects = client.list_objects_v2(
        Bucket=trusted_bucket,
    ).get("Contents", [])
    assert quarantine_objects == []
    assert len(trusted_objects) == 1
    # Prove that the exact trusted Vault object can be recovered through the
    # versioned-storage contract rather than merely re-uploaded from a client.
    trusted_key = trusted_objects[0]["Key"]
    retained_versions = client.list_object_versions(
        Bucket=trusted_bucket,
        Prefix=trusted_key,
    ).get("Versions", [])
    assert len(retained_versions) == 1
    client.delete_object(Bucket=trusted_bucket, Key=trusted_key)
    from botocore.exceptions import ClientError

    with pytest.raises(ClientError):
        client.head_object(Bucket=trusted_bucket, Key=trusted_key)
    delete_markers = client.list_object_versions(
        Bucket=trusted_bucket,
        Prefix=trusted_key,
    ).get("DeleteMarkers", [])
    assert len(delete_markers) == 1
    client.delete_object(
        Bucket=trusted_bucket,
        Key=trusted_key,
        VersionId=delete_markers[0]["VersionId"],
    )
    restored_payload = client.get_object(
        Bucket=trusted_bucket,
        Key=trusted_key,
    )["Body"].read()
    assert restored_payload == payload
    assert hashlib.sha256(restored_payload).hexdigest() == row.content_hash

    if platform_stack:
        from cyrenza.rag.vector_store import (
            COLLECTION_NAME,
            close_vector_store,
            get_vector_store,
        )

        store = await get_vector_store()
        backup_id = f"cyrenza-recovery-{run_id}"
        created = store._client.backup.create(
            backup_id=backup_id,
            backend="filesystem",
            include_collections=[COLLECTION_NAME],
            wait_for_completion=True,
        )
        assert "SUCCESS" in str(created.status).upper()
        store._client.collections.delete(COLLECTION_NAME)
        assert store._client.collections.exists(COLLECTION_NAME) is False
        restored = store._client.backup.restore(
            backup_id=backup_id,
            backend="filesystem",
            include_collections=[COLLECTION_NAME],
            wait_for_completion=True,
        )
        assert "SUCCESS" in str(restored.status).upper()
        assert store._client.collections.exists(COLLECTION_NAME) is True
        restored_results = await store.search(
            query_vector=[1.0, 1.0, 1.0, 0.5],
            tenant_id=tenant_id,
            query_text="Atlantic Quarter monthly rent lease expiry",
            source_ids=[row.id],
            top_k=10,
            min_score=0.0,
        )
        assert restored_results
        assert {result["source_id"] for result in restored_results} == {row.id}
        await store.delete_by_source(uploaded.file_id, tenant_id)
        await close_vector_store()
    await engine.dispose()
