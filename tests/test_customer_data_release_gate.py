"""Customer-data deployment authorization remains evidence-backed and closed."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from cyrenza.security.customer_data_release import (
    REQUIRED_CONTROLS,
    verify_customer_data_release,
)
from tests.release_signing import PUBLIC_KEYS, sign_release


@pytest.fixture(autouse=True)
def test_release_trust(monkeypatch):
    monkeypatch.setattr("cyrenza.security.release_signatures.get_settings",
        lambda:SimpleNamespace(release_signing_public_keys_json=json.dumps(PUBLIC_KEYS)))

def _bundle(tmp_path: Path) -> Path:
    controls = []
    for control_id in sorted(REQUIRED_CONTROLS):
        evidence = tmp_path / f"{control_id}.txt"
        evidence.write_text(f"independent evidence for {control_id}\n")
        controls.append({
            "control_id": control_id,
            "status": "accepted",
            "owner": f"owner-{control_id}",
            "reviewer": f"reviewer-{control_id}",
            "expires_at": "2027-01-01T00:00:00Z",
            "evidence_path": evidence.name,
            "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
        })
    manifest = tmp_path / "release-evidence.json"
    manifest.write_text(json.dumps(sign_release({
        "release_id": "release-2026-08-30",
        "commit_sha": "a"*40,
        "environment": "production-us",
        "prepared_by": "release-engineer",
        "reviewed_by": "security-owner",
        "expires_at": "2027-01-01T00:00:00Z",
        "controls": controls,
    })))
    return manifest


def _closed_ledger(root: Path) -> Path:
    ledger = root / "closed-remediation-ledger.json"
    source = json.loads(Path(
        "cyrenza/security/platform_remediation_ledger.json",
    ).read_text())
    for finding in source["findings"]:
        if finding["status"] != "closed":
            finding["status"] = "closed"
            finding["proof"] = [f"tests/closure/{finding['id']}"]
    ledger.write_text(json.dumps(source))
    return ledger


def _verify(manifest: Path):
    ledger = _closed_ledger(manifest.parent)
    return verify_customer_data_release(
        manifest,
        expected_commit="a"*40,
        expected_environment="production-us",
        now=datetime(2026, 8, 30, tzinfo=UTC),
        remediation_ledger_path=ledger,
    )


def test_complete_independently_reviewed_bundle_authorizes_exact_release(
    tmp_path: Path,
) -> None:
    result = _verify(_bundle(tmp_path))
    assert result.release_id == "release-2026-08-30"
    assert set(result.controls) == REQUIRED_CONTROLS


def test_missing_or_tampered_evidence_refuses_release(tmp_path: Path) -> None:
    manifest = _bundle(tmp_path)
    payload = json.loads(manifest.read_text())
    payload["controls"].pop()
    manifest.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="required release evidence is missing"):
        _verify(manifest)

    manifest = _bundle(tmp_path)
    evidence = tmp_path / f"{sorted(REQUIRED_CONTROLS)[0]}.txt"
    evidence.write_text("tampered\n")
    with pytest.raises(ValueError, match="evidence digest mismatch"):
        _verify(manifest)


def test_wrong_release_expiry_and_self_review_are_refused(tmp_path: Path) -> None:
    manifest = _bundle(tmp_path)
    with pytest.raises(ValueError, match="promoted commit"):
        verify_customer_data_release(
            manifest,
            expected_commit="b"*40,
            expected_environment="production-us",
            now=datetime(2026, 8, 30, tzinfo=UTC),
            remediation_ledger_path=_closed_ledger(manifest.parent),
        )

    payload = json.loads(manifest.read_text())
    payload["expires_at"] = "2026-08-29T00:00:00Z"
    manifest.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="manifest has expired"):
        _verify(manifest)

    manifest = _bundle(tmp_path)
    payload = json.loads(manifest.read_text())
    payload["reviewed_by"] = payload["prepared_by"]
    manifest.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="independent preparation and review"):
        _verify(manifest)
