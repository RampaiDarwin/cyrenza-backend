"""Print the CRE document-intelligence readiness report as JSON."""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from cyrenza.quality.document_execution import execute_document_corpus
from cyrenza.quality.document_readiness import evaluate_document_corpus


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "manifest",
        nargs="?",
        type=Path,
        default=Path("tests/fixtures/document_intelligence/manifest.json"),
    )
    parser.add_argument(
        "--static",
        action="store_true",
        help="Grade existing observations without executing source documents.",
    )
    parser.add_argument(
        "--allow-model",
        action="store_true",
        help="Enable configured model-assisted contract extraction.",
    )
    parser.add_argument(
        "--results",
        type=Path,
        help="Write source-bound case observations and the report to JSON.",
    )
    args = parser.parse_args()
    if args.static:
        if args.allow_model:
            parser.error("--allow-model requires source execution")
        report = evaluate_document_corpus(args.manifest)
        payload = {"report": report.to_dict()}
    else:
        execution = asyncio.run(execute_document_corpus(
            args.manifest,
            allow_model=args.allow_model,
        ))
        report = execution.report
        payload = execution.to_dict()
    if args.results:
        args.results.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if report.production_ready else 2


if __name__ == "__main__":
    raise SystemExit(main())
