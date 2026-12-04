"""Print the empirical CRE Tabular readiness report as JSON."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from cyrenza.quality.tabular_readiness import evaluate_tabular_corpus


async def _measure(args: argparse.Namespace) -> dict:
    from cyrenza.db import bind_tenant_to_session, clear_current_tenant, close_db, get_session_factory, init_db
    from cyrenza.quality.tabular_run_evidence import measure_tabular_run
    from cyrenza.vault.storage import read_file_bytes

    truth = json.loads(args.truth.read_text(encoding="utf-8"))
    await init_db()
    try:
        async with get_session_factory()() as session:
            await bind_tenant_to_session(session, args.tenant_id)

            async def read_source(file):
                return await read_file_bytes(file.storage_path, backend=file.storage_backend)

            return await measure_tabular_run(
                session, tenant_id=args.tenant_id, workspace_id=args.workspace_id,
                run_id=args.run_id, ground_truth=truth, read_source=read_source,
            )
    finally:
        clear_current_tenant()
        await close_db()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "manifest",
        nargs="?",
        type=Path,
        default=Path("tests/fixtures/tabular/manifest.json"),
    )
    parser.add_argument("--run-id", help="Measure a persisted run instead of submitted aggregate counts")
    parser.add_argument("--truth", type=Path, help="Cell-level adjudication, tabular-run-truth-v1")
    parser.add_argument("--tenant-id")
    parser.add_argument("--workspace-id")
    parser.add_argument(
        "--compare-independent",
        type=Path,
        help="Independent tabular-run-observation-v1 receipt",
    )
    parser.add_argument(
        "--compare-deal",
        type=Path,
        help="Deal-context tabular-run-observation-v1 receipt",
    )
    args = parser.parse_args()
    if args.compare_independent or args.compare_deal:
        if not (args.compare_independent and args.compare_deal):
            parser.error("Context comparison requires both observation receipts")
        from cyrenza.quality.tabular_run_evidence import compare_tabular_context_observations

        receipt = compare_tabular_context_observations(
            json.loads(args.compare_independent.read_text(encoding="utf-8")),
            json.loads(args.compare_deal.read_text(encoding="utf-8")),
        )
        print(json.dumps(receipt, indent=2, sort_keys=True))
        return 0
    if any((args.run_id, args.truth, args.tenant_id, args.workspace_id)):
        if not all((args.run_id, args.truth, args.tenant_id, args.workspace_id)):
            parser.error("Run measurement requires --run-id, --truth, --tenant-id and --workspace-id")
        observation = asyncio.run(_measure(args))
        print(json.dumps(observation, indent=2, sort_keys=True))
        return 0 if observation["correct_cell_count"] == observation["expected_cell_count"] else 2
    report = evaluate_tabular_corpus(args.manifest)
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    return 0 if report.production_ready else 2


if __name__ == "__main__":
    raise SystemExit(main())
