"""Evidence-backed authorization for a hosted real-customer-data release."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REQUIRED_CONTROLS = frozenset({
    "SEC-006-hosted-identity",
    "SEC-011-incident-exercise",
    "SEC-013-hosted-infrastructure",
    "SEC-017-postgresql-recovery",
    "SEC-017-object-recovery",
    "SEC-017-vector-recovery",
    "SEC-019-penetration-test",
})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")


@dataclass(frozen=True)
class ReleaseEvidenceResult:
    release_id: str
    commit_sha: str
    environment: str
    controls: tuple[str, ...]


def _timestamp(value: Any, *, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(UTC)


def _required_text(record: dict[str, Any], field: str) -> str:
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required")
    return value.strip()


def _verify_evidence_file(
    record: dict[str, Any],
    *,
    manifest_root: Path,
) -> None:
    raw_path = _required_text(record, "evidence_path")
    path = Path(raw_path)
    if not path.is_absolute():
        path = manifest_root / path
    resolved_root = manifest_root.resolve()
    resolved = path.resolve()
    if resolved_root not in (resolved, *resolved.parents):
        raise ValueError("evidence_path must remain inside the evidence bundle")
    if not resolved.is_file():
        raise ValueError(f"evidence file does not exist: {raw_path}")
    expected = _required_text(record, "evidence_sha256").lower()
    if not _SHA256.fullmatch(expected):
        raise ValueError("evidence_sha256 must be a lowercase SHA-256 digest")
    actual = hashlib.sha256(resolved.read_bytes()).hexdigest()
    if actual != expected:
        raise ValueError(f"evidence digest mismatch: {raw_path}")


def verify_customer_data_release(
    manifest_path: Path,
    *,
    expected_commit: str,
    expected_environment: str,
    now: datetime | None = None,
    remediation_ledger_path: Path | None = None,
) -> ReleaseEvidenceResult:
    from cyrenza.security.remediation_ledger import (
        LEDGER_PATH,
        require_closed_release_ledger,
    )

    require_closed_release_ledger(remediation_ledger_path or LEDGER_PATH)
    if not manifest_path.is_file():
        raise ValueError("release evidence manifest does not exist")
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("release evidence manifest is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("release evidence manifest must be a JSON object")

    release_id = _required_text(payload, "release_id")
    commit_sha = _required_text(payload, "commit_sha").lower()
    environment = _required_text(payload, "environment")
    normalized_expected = expected_commit.strip().lower()
    if not _COMMIT.fullmatch(commit_sha) or not _COMMIT.fullmatch(normalized_expected):
        raise ValueError(
            "commit SHA values must be full 40- or 64-character hexadecimal digests"
        )
    if normalized_expected != commit_sha:
        raise ValueError("release manifest does not match the promoted commit")
    if environment != expected_environment:
        raise ValueError("release manifest does not match the promoted environment")
    if environment in {"development", "test", "local"}:
        raise ValueError(
            "customer-data release evidence is only valid for a hosted environment"
        )

    prepared_by = _required_text(payload, "prepared_by")
    reviewed_by = _required_text(payload, "reviewed_by")
    if prepared_by.casefold() == reviewed_by.casefold():
        raise ValueError(
            "release evidence requires independent preparation and review"
        )
    checked_at = (now or datetime.now(UTC)).astimezone(UTC)
    if _timestamp(payload.get("expires_at"), field="expires_at") <= checked_at:
        raise ValueError("release evidence manifest has expired")

    raw_controls = payload.get("controls")
    if not isinstance(raw_controls, list):
        raise ValueError("controls must be a list")
    controls: dict[str, dict[str, Any]] = {}
    for raw_record in raw_controls:
        if not isinstance(raw_record, dict):
            raise ValueError("every control must be an object")
        control_id = _required_text(raw_record, "control_id")
        if control_id in controls:
            raise ValueError(f"duplicate control evidence: {control_id}")
        controls[control_id] = raw_record

    missing = sorted(REQUIRED_CONTROLS - controls.keys())
    if missing:
        raise ValueError("required release evidence is missing: " + ", ".join(missing))
    unexpected = sorted(controls.keys() - REQUIRED_CONTROLS)
    if unexpected:
        raise ValueError("unsupported release controls: " + ", ".join(unexpected))

    for control_id in sorted(REQUIRED_CONTROLS):
        record = controls[control_id]
        if _required_text(record, "status") != "accepted":
            raise ValueError(f"{control_id} is not accepted")
        owner = _required_text(record, "owner")
        reviewer = _required_text(record, "reviewer")
        if owner.casefold() == reviewer.casefold():
            raise ValueError(f"{control_id} requires an independent reviewer")
        if _timestamp(
            record.get("expires_at"),
            field=f"{control_id}.expires_at",
        ) <= checked_at:
            raise ValueError(f"{control_id} evidence has expired")
        _verify_evidence_file(record, manifest_root=manifest_path.parent)

    from cyrenza.security.release_signatures import verify_release_signature
    verify_release_signature(payload)
    return ReleaseEvidenceResult(
        release_id=release_id,
        commit_sha=commit_sha,
        environment=environment,
        controls=tuple(sorted(controls)),
    )


__all__ = [
    "REQUIRED_CONTROLS",
    "ReleaseEvidenceResult",
    "verify_customer_data_release",
]
