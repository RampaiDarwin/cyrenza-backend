"""The operational runbook index must never point responders at missing files."""

from __future__ import annotations

import re
from pathlib import Path


def test_every_local_runbook_index_link_exists() -> None:
    index = Path(__file__).resolve().parents[1] / "docs" / "runbooks" / "README.md"
    missing: list[str] = []
    for raw_target in re.findall(r"\[[^]]*\]\(([^)]+)\)", index.read_text()):
        target = raw_target.split("#", 1)[0]
        if not target or "://" in target or target.startswith("mailto:"):
            continue
        if not (index.parent / target).resolve().is_file():
            missing.append(target)
    assert not missing, f"Runbook index contains missing local targets: {missing}"
