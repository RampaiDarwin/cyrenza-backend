"""Fail closed unless a hosted release carries current independent evidence."""

from __future__ import annotations

import argparse
from pathlib import Path

from cyrenza.security.customer_data_release import verify_customer_data_release


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--environment", required=True)
    return parser.parse_args()


def main() -> None:
    args = _arguments()
    try:
        result = verify_customer_data_release(
            args.manifest,
            expected_commit=args.commit,
            expected_environment=args.environment,
        )
    except ValueError as exc:
        raise SystemExit(f"Customer-data release refused: {exc}") from exc
    print(
        f"Customer-data release authorized: {result.release_id} "
        f"({len(result.controls)} independent controls)"
    )


if __name__ == "__main__":
    main()
