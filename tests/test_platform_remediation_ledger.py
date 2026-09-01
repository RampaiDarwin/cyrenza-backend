from __future__ import annotations

import json
from pathlib import Path

import pytest

from cyrenza.security.remediation_ledger import (
    LEDGER_PATH,
    load_remediation_ledger,
    open_release_blockers,
    require_closed_release_ledger,
)


def test_authoritative_audit_ledger_is_valid_and_unique() -> None:
    findings = load_remediation_ledger()
    assert len(findings) >= 40
    assert len({finding.finding_id for finding in findings}) == len(findings)
    assert {"AUTH-001", "DEPTH-001", "OPS-001", "FE-001"} <= {
        finding.finding_id for finding in findings
    }


def test_current_open_findings_fail_the_customer_release_gate() -> None:
    blockers = open_release_blockers()
    assert blockers
    with pytest.raises(ValueError, match="open platform remediation blockers"):
        require_closed_release_ledger()


def test_a_fully_closed_ledger_can_pass_without_rerunning_the_audit(
    tmp_path: Path,
) -> None:
    payload = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    for finding in payload["findings"]:
        if finding["status"] != "closed":
            finding["status"] = "closed"
            finding["proof"] = [f"tests/closure/{finding['id']}"]
    closed_path = tmp_path / "closed-ledger.json"
    closed_path.write_text(json.dumps(payload), encoding="utf-8")
    require_closed_release_ledger(closed_path)
