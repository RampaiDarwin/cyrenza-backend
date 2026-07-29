"""Unsupported compliance material cannot appear customer-ready."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPLIANCE = ROOT / "docs" / "compliance"
MARKER = "QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE."


def test_every_historical_compliance_document_is_quarantined():
    missing = []
    for path in COMPLIANCE.rglob("*.md"):
        if path == COMPLIANCE / "README.md":
            continue
        if MARKER not in path.read_text()[:500]:
            missing.append(str(path.relative_to(ROOT)))

    assert not missing, (
        "Compliance documents missing the quarantine marker:\n"
        + "\n".join(missing)
    )


def test_quarantine_readme_prohibits_customer_use():
    text = (COMPLIANCE / "README.md").read_text()

    assert "**Status:** QUARANTINED" in text
    assert "sent to a customer" in text
    assert "security_control_register.md" in text
