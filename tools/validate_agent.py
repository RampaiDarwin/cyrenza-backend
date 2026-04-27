"""Fast Phase-8 CI gate validator. Bypasses pytest startup (~75s) by calling
the validator helpers directly. Drops single-agent CI iteration from ~75s
to <1s.

Usage:
    .venv/bin/python tools/validate_agent.py <yaml_path> [<yaml_path> ...]

Exit code 0 = all gates pass; 1 = any gate fails. Failures printed to stderr.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

from tests.test_agent_yaml_quality import _validate_yaml_file
from tests.test_agent_vocabulary_discipline import _validate_vocab_for_agent
from tests.test_few_shot_diversity import _validate_few_shot_diversity


def validate(yaml_path: Path) -> list[str]:
    with yaml_path.open() as fh:
        data = yaml.safe_load(fh)
    failures: list[str] = []
    failures += [f"[quality] {f}" for f in _validate_yaml_file(yaml_path, data)]
    failures += [f"[vocab] {f}" for f in _validate_vocab_for_agent(yaml_path)]
    failures += [f"[diversity] {f}" for f in _validate_few_shot_diversity(yaml_path)]
    return failures


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: validate_agent.py <yaml_path> [<yaml_path> ...]", file=sys.stderr)
        return 2
    any_fail = False
    for arg in sys.argv[1:]:
        path = Path(arg)
        failures = validate(path)
        if failures:
            any_fail = True
            print(f"FAIL {path}", file=sys.stderr)
            for f in failures:
                print(f"  - {f}", file=sys.stderr)
        else:
            print(f"PASS {path}")
    return 1 if any_fail else 0


if __name__ == "__main__":
    sys.exit(main())
