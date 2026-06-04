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
    """The pipeline-layer gate converts a 'successful' tool result with
    missing artifact fields into a safety warning rather than an SSE
    artifact block.

    Phase 11 M9 fix: the per-round tool execution loop (including the
    artifact field-validation gate) was extracted from `pipeline/stream.py`
    into `pipeline/_tool_execution.py`. The contract still holds, just
    in the new file. Test now searches both files so it survives further
    refactors that may re-inline.
    """
    from pathlib import Path
    candidate_paths = [
        Path("cyrenza/pipeline/_tool_execution.py"),
        Path("cyrenza/pipeline/stream.py"),
    ]
    src_combined = ""
    for p in candidate_paths:
        if p.exists():
            src_combined += p.read_text()

    assert '"artifact_id"' in src_combined
    assert '"title"' in src_combined
    assert '"format"' in src_combined
    assert '"size_bytes"' in src_combined
    assert '"download_url"' in src_combined
    assert '"filename"' in src_combined
    assert "artifact_event_skipped_incomplete_result" in src_combined


def test_prompt_narration_contract_is_no_prose():
    """Phase H.8 narration contract — the model MUST NOT narrate tool
    calls in prose. Server-rendered chips replace inline narration so
    the visible response stays focused on the deliverable, not on
    "I'm searching the vault…" status text."""
    from pathlib import Path
    prompt_src = Path("cyrenza/pipeline/prompt.py").read_text()
    # Hard prohibition against prose narration.
    assert "DO NOT narrate your tool calls in prose" in prompt_src
    # Server-rendered chip contract documented in the source.
    assert "SERVER-RENDERED" in prompt_src
    # Old binding-narration heading must be gone.
    assert "TOOL NARRATION (BINDING)" not in prompt_src
    # Old "use as a guide" advisory phrasing must still be gone (was
    # removed in Phase A; preserved here to lock the regression).
    assert "Use these templates as a guide" not in prompt_src


def test_integrity_thresholds_stable():
    """Pin the thresholds so changing them is an explicit decision."""
    from cyrenza.tools.artifact_integrity import (
        MIN_ARTIFACT_BYTES,
        MIN_SYNTHESIS_WORDS,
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


def test_narration_templates_server_rendered_heading():
    """Phase H.8 — narration moved out of visible content. The block
    is now informational ("server-rendered chip") not binding ("emit
    a sentence"). The model must NOT narrate in prose; the system
    surfaces the chip text via tool_executing_event.display_label."""
    from pathlib import Path
    src = Path("cyrenza/pipeline/prompt.py").read_text()
    # New heading.
    assert "TOOL PROGRESS CHIPS (SERVER-RENDERED, INFORMATIONAL)" in src
    # New contract — model must NOT narrate.
    assert "DO NOT narrate your tool calls in prose" in src
    # Old binding heading must be gone.
    assert "TOOL NARRATION (BINDING)" not in src


def test_audit_summary_shape():
    """_audit_summary builds the replay blob used by tool_audit."""
    from cyrenza.tools.base import ToolResult
    from cyrenza.tools.create_artifact import CreateArtifactTool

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
    from cyrenza.tools.base import ToolResult
    from cyrenza.tools.create_artifact import CreateArtifactTool

    err = ToolResult.error("synthesis blew up", code="synthesis_failed")
    summary = CreateArtifactTool._audit_summary(
        {"artifact_type": "memo", "audience": "board", "format": "docx"},
        err,
    )
    assert summary["outcome"].startswith("synthesis")
