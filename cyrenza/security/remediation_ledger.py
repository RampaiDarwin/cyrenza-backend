"""Executable platform-audit closure ledger.

The ledger prevents a prose audit from becoming stale institutional memory.
Every finding has one stable identifier and closure condition. A hosted
customer-data release is impossible while a release-blocking finding remains
anything other than ``closed``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

LEDGER_PATH = Path(__file__).with_name("platform_remediation_ledger.json")
_STATUSES = frozenset({"open", "in_progress", "closed", "external"})
_SEVERITIES = frozenset({"P0", "P1", "P2", "P3"})


@dataclass(frozen=True)
class RemediationFinding:
    finding_id: str
    area: str
    severity: str
    release_blocking: bool
    status: str
    finding: str
    closure: str
    proof: tuple[str, ...] = ()


def load_remediation_ledger(
    path: Path = LEDGER_PATH,
) -> tuple[RemediationFinding, ...]:
    try:
        payload: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("platform remediation ledger is unreadable") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("unsupported platform remediation ledger schema")
    records = payload.get("findings")
    if not isinstance(records, list) or not records:
        raise ValueError("platform remediation ledger has no findings")

    findings: list[RemediationFinding] = []
    seen: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("every remediation finding must be an object")
        finding_id = str(record.get("id") or "").strip()
        if not finding_id or finding_id in seen:
            raise ValueError(f"invalid or duplicate remediation id: {finding_id!r}")
        seen.add(finding_id)
        severity = str(record.get("severity") or "")
        status = str(record.get("status") or "")
        if severity not in _SEVERITIES:
            raise ValueError(f"{finding_id} has invalid severity")
        if status not in _STATUSES:
            raise ValueError(f"{finding_id} has invalid status")
        area = str(record.get("area") or "").strip()
        finding = str(record.get("finding") or "").strip()
        closure = str(record.get("closure") or "").strip()
        if not area or not finding or not closure:
            raise ValueError(f"{finding_id} is missing required text")
        proof_value = record.get("proof") or []
        if not isinstance(proof_value, list) or not all(
            isinstance(item, str) and item.strip() for item in proof_value
        ):
            raise ValueError(f"{finding_id} has invalid proof entries")
        if status == "closed" and not proof_value:
            raise ValueError(f"{finding_id} is closed without executable proof")
        findings.append(RemediationFinding(
            finding_id=finding_id,
            area=area,
            severity=severity,
            release_blocking=record.get("release_blocking") is True,
            status=status,
            finding=finding,
            closure=closure,
            proof=tuple(proof_value),
        ))
    return tuple(findings)


def open_release_blockers(
    path: Path = LEDGER_PATH,
) -> tuple[RemediationFinding, ...]:
    return tuple(
        finding for finding in load_remediation_ledger(path)
        if finding.release_blocking and finding.status != "closed"
    )


def require_closed_release_ledger(path: Path = LEDGER_PATH) -> None:
    blockers = open_release_blockers(path)
    if blockers:
        ids = ", ".join(finding.finding_id for finding in blockers)
        raise ValueError(f"open platform remediation blockers: {ids}")


__all__ = [
    "LEDGER_PATH",
    "RemediationFinding",
    "load_remediation_ledger",
    "open_release_blockers",
    "require_closed_release_ledger",
]
