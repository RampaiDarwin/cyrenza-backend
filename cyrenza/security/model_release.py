"""Operator-approved model releases at the existing outbound boundary.

This checks deployment authority and evidence integrity, not whether a model
is professionally competent. That judgment requires independent CRE review.
There is no model router, experiment scheduler or automatic promotion here.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cyrenza.config import get_settings
from cyrenza.security.ai_egress import LOCAL_ENVIRONMENTS, AIEgressDecision, AIEgressDeniedError, canonical_endpoint

_EVIDENCE_KINDS = {"cre_evaluation", "operational_acceptance", "provider_assurance"}
_MAX_EVIDENCE_BYTES = 5_000_000


def _text(record: dict, name: str) -> str:
    value = record.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Model release requires {name}")
    return value.strip()


def _timestamp(record: dict, name: str) -> datetime:
    value = datetime.fromisoformat(_text(record, name).replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Model release timestamps require timezones")
    return value.astimezone(UTC)


def _read_bounded(path: Path) -> bytes:
    with path.open("rb") as source:
        raw = source.read(_MAX_EVIDENCE_BYTES + 1)
    if len(raw) > _MAX_EVIDENCE_BYTES:
        raise ValueError("Model release evidence exceeds the size limit")
    return raw


def verify_model_release(
    path: Path, *, decision: AIEgressDecision, model_id: str,
    environment: str, commit_sha: str, now: datetime | None = None,
) -> dict[str, Any]:
    """Read a fresh bundle for every call; deletion/revocation is not cached."""
    raw = _read_bounded(path)
    bundle = json.loads(raw)
    if not isinstance(bundle, dict) or bundle.get("schema_version") != "model-release-v1":
        raise ValueError("Unsupported model release bundle")
    release_id = _text(bundle, "release_id")
    if not re.fullmatch(r"[a-f0-9]{40,64}", commit_sha) or bundle.get("commit_sha") != commit_sha:
        raise ValueError("Model release must match the exact deployed commit")
    if bundle.get("environment") != environment or environment in LOCAL_ENVIRONMENTS:
        raise ValueError("Model release environment does not match")
    if _text(bundle, "prepared_by").casefold() == _text(bundle, "approved_by").casefold():
        raise ValueError("Model release requires independent approval")
    checked = now or datetime.now(UTC)
    if checked.tzinfo is None or not (_timestamp(bundle, "issued_at") <= checked < _timestamp(bundle, "expires_at")):
        raise ValueError("Model release is expired or not yet effective")
    entries = bundle.get("models")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Model release needs exact model entries")
    by_identity = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Model release entries must be objects")
        identity = (_text(entry, "provider"), canonical_endpoint(_text(entry, "endpoint")), _text(entry, "model_id"))
        if identity in by_identity:
            raise ValueError("Duplicate model release identity")
        by_identity[identity] = entry
    entry = by_identity.get((decision.provider, canonical_endpoint(decision.endpoint), model_id))
    if entry is None or entry.get("state") not in {"approved", "canary"}:
        raise ValueError("The actual model is not approved for dispatch")
    purposes = entry.get("purposes")
    if not isinstance(purposes, list) or decision.purpose not in purposes:
        raise ValueError("The model is not approved for this purpose")
    if entry["state"] == "canary":
        firms = entry.get("pilot_tenant_ids")
        if not isinstance(firms, list) or not firms or any(not isinstance(firm, str) or not firm or "*" in firm for firm in firms):
            raise ValueError("A canary requires explicitly authorized pilot firms")
        if decision.tenant_id not in firms:
            raise ValueError("This firm is not in the authorized model pilot")
    evidence = entry.get("evidence")
    if not isinstance(evidence, list) or len(evidence) != len(_EVIDENCE_KINDS):
        raise ValueError("CRE, operational and provider evidence are required")
    verified = {}
    root = path.resolve().parent
    for record in evidence:
        if not isinstance(record, dict):
            raise ValueError("Model evidence records must be objects")
        kind = record.get("kind")
        if kind not in _EVIDENCE_KINDS or kind in verified:
            raise ValueError("Unknown or duplicated model evidence kind")
        evidence_path = (root / _text(record, "path")).resolve()
        if root not in evidence_path.parents:
            raise ValueError("Model evidence must remain inside its release bundle")
        expected = _text(record, "sha256")
        if not re.fullmatch(r"[a-f0-9]{64}", expected):
            raise ValueError("Model evidence requires a SHA-256 digest")
        if hashlib.sha256(_read_bounded(evidence_path)).hexdigest() != expected:
            raise ValueError("Model evidence digest does not match")
        verified[kind] = expected
    from cyrenza.security.release_signatures import verify_release_signature
    signer=verify_release_signature(bundle)
    return {
        "release_id": release_id, "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "signing_key_id":signer,
        "state": entry["state"], "approved_by": bundle["approved_by"],
        "commit_sha": commit_sha, "evidence_sha256": verified,
        "expires_at": bundle["expires_at"], "model_id": model_id,
    }


async def authorize_model_release(decision: AIEgressDecision, model_id: str) -> AIEgressDecision:
    settings = get_settings()
    if settings.environment in LOCAL_ENVIRONMENTS:
        return decision
    configured = getattr(settings, "model_release_manifest", "")
    if not configured:
        raise AIEgressDeniedError("No operator-approved model release is configured")
    try:
        release = await asyncio.to_thread(
            verify_model_release, Path(configured), decision=decision, model_id=model_id,
            environment=settings.environment, commit_sha=settings.release_commit_sha,
        )
    except (OSError, ValueError, TypeError) as exc:
        raise AIEgressDeniedError("Model release approval is unavailable or invalid") from exc
    return replace(decision, model_release=release)
