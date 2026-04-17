"""T12.P4b scope #1 — post-render orphan-sentinel scanner tests.

The helper extracted from create_artifact._execute_impl. Tests
lock in the (bytes → issues) contract so the future full
create_artifact.execute collapse (gated on the 500-artifact
replay per D10) doesn't silently lose the orphan-detection
behaviour.
"""

from __future__ import annotations

import pytest

from cyrenza.tools._orphan_scan import scan_orphan_sentinels
from cyrenza.tools.artifact_synthesis.provenance import ORPHAN_SENTINEL


class TestScanOrphanSentinels:
    def test_empty_bytes_returns_empty(self):
        assert scan_orphan_sentinels(b"", render_format="docx") == []
        assert scan_orphan_sentinels(None, render_format="docx") == []

    def test_clean_render_returns_empty(self):
        clean = b"Regular document content with no sentinels."
        assert scan_orphan_sentinels(clean, render_format="docx") == []

    def test_single_sentinel_promotes_to_major_issue(self):
        body = b"Prefix " + ORPHAN_SENTINEL.encode("utf-8") + b" suffix"
        issues = scan_orphan_sentinels(
            body, render_format="docx", artifact_id="a-1",
        )
        assert len(issues) == 1
        iss = issues[0]
        assert iss["severity"] == "major"
        assert iss["code"] == "prov_marker_orphan_rendered"
        assert "docx" in iss["location"]
        assert "1 citation marker" in iss["description"]

    def test_multiple_sentinels_counted(self):
        body = (ORPHAN_SENTINEL.encode("utf-8") + b" ") * 5
        issues = scan_orphan_sentinels(body, render_format="pdf")
        assert len(issues) == 1  # one aggregate issue, not one per hit
        assert "5 citation marker" in issues[0]["description"]

    def test_format_label_in_location(self):
        body = ORPHAN_SENTINEL.encode("utf-8")
        for fmt in ("docx", "pdf", "pptx", "xlsx", "html"):
            issues = scan_orphan_sentinels(body, render_format=fmt)
            assert fmt in issues[0]["location"]

    def test_issue_carries_suggested_fix(self):
        body = ORPHAN_SENTINEL.encode("utf-8")
        issues = scan_orphan_sentinels(body, render_format="docx")
        assert "suggested_fix" in issues[0]
        assert len(issues[0]["suggested_fix"]) > 0

    def test_scan_tolerates_bad_input(self):
        # Exotic but plausible bytes — should not raise.
        assert scan_orphan_sentinels(
            b"\x00\xff\x01\x02", render_format="pdf",
        ) == []
