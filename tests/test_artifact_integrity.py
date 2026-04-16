"""Tests for the artifact integrity gate (Tranche 6 Phase A)."""

from __future__ import annotations

import pytest


def test_verify_empty_output_rejected():
    from cyrenza.tools.artifact_integrity import verify_artifact_produced

    check = verify_artifact_produced(
        file_bytes=b"x" * 100,  # well below MIN_ARTIFACT_BYTES
        synthesis_used=False,
        format="docx",
    )
    assert not check.ok
    assert check.reason == "empty_output"
    assert "effectively empty" in check.detail.lower() or "empty" in check.detail.lower()
    assert check.measured_bytes == 100


def test_verify_synthesis_too_short_rejected():
    from cyrenza.tools.artifact_integrity import verify_artifact_produced

    check = verify_artifact_produced(
        file_bytes=b"x" * 2000,                    # bytes OK
        synthesis_used=True,
        synthesis_word_count=30,                    # below MIN_SYNTHESIS_WORDS
        format="docx",
    )
    assert not check.ok
    assert check.reason == "empty_synthesis_output"
    assert check.measured_words == 30


def test_verify_legacy_with_enough_bytes_ok():
    from cyrenza.tools.artifact_integrity import verify_artifact_produced

    check = verify_artifact_produced(
        file_bytes=b"x" * 5000,                     # > MIN_ARTIFACT_BYTES
        synthesis_used=False,                       # legacy path
        format="docx",
    )
    assert check.ok


def test_verify_synthesis_with_enough_words_ok():
    from cyrenza.tools.artifact_integrity import verify_artifact_produced

    check = verify_artifact_produced(
        file_bytes=b"x" * 10000,
        synthesis_used=True,
        synthesis_word_count=500,
        format="docx",
    )
    assert check.ok


def test_count_words_handles_none_and_empty():
    from cyrenza.tools.artifact_integrity import count_words

    assert count_words(None) == 0
    assert count_words("") == 0
    assert count_words("   ") == 0
    assert count_words("one two three") == 3
    assert count_words("multi\n   line\ttext") == 3


def test_stream_defensive_gate_missing_required_fields(monkeypatch):
    """The stream-layer gate converts a 'successful' tool result with
    missing artifact fields into a safety warning rather than an SSE
    artifact block."""
    # This is an integration point — direct unit test would need the
    # full SSE plumbing. Just verify the field-list contract is
    # documented where it should be: in stream.py the `_required`
    # tuple names the six fields. If that list changes without
    # updating the FE, this test will remind us.
    from pathlib import Path
    stream_src = Path("cyrenza/pipeline/stream.py").read_text()
    assert '"artifact_id"' in stream_src
    assert '"title"' in stream_src
    assert '"format"' in stream_src
    assert '"size_bytes"' in stream_src
    assert '"download_url"' in stream_src
    assert '"filename"' in stream_src
    assert "artifact_event_skipped_incomplete_result" in stream_src


def test_prompt_narration_is_binding():
    """Phase A narration contract rewrite must include the binding
    keywords — not 'use as a guide'."""
    from pathlib import Path
    prompt_src = Path("cyrenza/pipeline/prompt.py").read_text()
    assert "MUST" in prompt_src
    assert "IMMEDIATELY" in prompt_src
    assert "Use these templates as a guide" not in prompt_src
    assert "BINDING" in prompt_src or "binding" in prompt_src.lower()


def test_integrity_thresholds_stable():
    """Pin the thresholds so changing them is an explicit decision."""
    from cyrenza.tools.artifact_integrity import (
        MIN_ARTIFACT_BYTES, MIN_SYNTHESIS_WORDS,
    )
    assert MIN_ARTIFACT_BYTES == 500
    assert MIN_SYNTHESIS_WORDS == 100


def test_integrity_check_carries_measurements():
    from cyrenza.tools.artifact_integrity import verify_artifact_produced

    check = verify_artifact_produced(
        file_bytes=b"x" * 200,
        synthesis_used=True,
        synthesis_word_count=20,
    )
    # Even on failure, the caller gets the actual numbers so the
    # error message can include them.
    assert check.measured_bytes == 200
    assert check.measured_words == 20


def test_create_artifact_fail_loud_on_synthesis_error():
    """Phase A contract: create_artifact.py no longer has a silent
    'log warning + fall through to legacy' path when synthesis fails
    AND no legacy content was provided."""
    from pathlib import Path
    src = Path("cyrenza/tools/create_artifact.py").read_text()
    # The new fail-loud shape: ToolResult.error with synthesis_failed code.
    assert "synthesis_failed" in src
    # The old silent-degrade comment should be replaced.
    assert "Fall through to legacy renderer; the artifact still ships" not in src
    # Integrity gate must be wired.
    assert "verify_artifact_produced" in src


def test_narration_templates_binding_heading():
    """The narration block's heading now reads 'BINDING' so the model
    parses the contract as mandatory rather than advisory."""
    from pathlib import Path
    src = Path("cyrenza/pipeline/prompt.py").read_text()
    assert "TOOL NARRATION (BINDING)" in src


def test_audit_summary_shape():
    """_audit_summary builds the replay blob used by tool_audit."""
    from cyrenza.tools.create_artifact import CreateArtifactTool
    from cyrenza.tools.base import ToolResult

    result = ToolResult.success({
        "artifact_id": "a-1", "title": "T", "format": "docx",
        "size_bytes": 1000, "download_url": "/d", "filename": "t.docx",
        "synthesis": {"used": True, "model": "haiku", "retried": False,
                      "word_count": 500, "quality_score": 0.82},
    })
    summary = CreateArtifactTool._audit_summary(
        {"artifact_type": "memo", "audience": "board", "format": "docx"},
        result,
    )
    assert summary["artifact_type"] == "memo"
    assert summary["synthesis_used"] is True
    assert summary["word_count"] == 500
    assert summary["quality_score"] == 0.82
    assert summary["outcome"] == "ok"


def test_audit_summary_on_error():
    from cyrenza.tools.create_artifact import CreateArtifactTool
    from cyrenza.tools.base import ToolResult

    err = ToolResult.error("synthesis blew up", code="synthesis_failed")
    summary = CreateArtifactTool._audit_summary(
        {"artifact_type": "memo", "audience": "board", "format": "docx"},
        err,
    )
    assert summary["outcome"].startswith("synthesis")
