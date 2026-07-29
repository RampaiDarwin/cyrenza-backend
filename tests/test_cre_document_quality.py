"""The local CRE quality corpus is valid and meets its baseline thresholds."""

from __future__ import annotations

from pathlib import Path

from cyrenza.quality.cre_document_intelligence import (
    character_error_rate,
    recall_at_k,
    run_fixture_corpus,
    word_error_rate,
)


def test_edit_distance_metrics_detect_errors():
    assert character_error_rate("rent", "rent") == 0
    assert character_error_rate("rent", "rant") == 0.25
    assert word_error_rate("base rent", "market rent") == 0.5


def test_recall_at_k_is_bounded():
    assert recall_at_k(["a", "b"], {"a", "c"}, 1) == 0.5
    assert recall_at_k(["a", "c"], {"a", "c"}, 2) == 1.0


def test_local_cre_quality_corpus_passes():
    root = Path(__file__).parent / "fixtures" / "cre_quality"
    report = run_fixture_corpus(root)

    assert report.passed
    assert report.ocr
    assert report.extraction
    assert report.retrieval
    assert report.security
    assert all(not row["permission_leak"] for row in report.retrieval)
