"""Run the local CRE OCR, extraction, and retrieval fixture corpus."""

from __future__ import annotations

import json
from pathlib import Path

from cyrenza.quality.cre_document_intelligence import run_fixture_corpus


def main() -> int:
    root = Path(__file__).parents[1] / "tests" / "fixtures" / "cre_quality"
    report = run_fixture_corpus(root)
    print(json.dumps({
        "passed": report.passed,
        "ocr": report.ocr,
        "extraction": report.extraction,
        "retrieval": report.retrieval,
        "security": report.security,
    }, indent=2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
