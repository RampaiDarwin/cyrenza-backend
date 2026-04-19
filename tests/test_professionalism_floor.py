"""Phase 2 — static professionalism floor.

Per-agent static checks that catch register drift. These run fast and produce
specific failure messages so authors can fix the offending agent in one pass.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml


DEFINITIONS_ROOT = Path("cyrenza/agents/definitions")
YAMLS = sorted(
    p for p in DEFINITIONS_ROOT.rglob("*.yaml")
    if "_system" not in p.parts   # Tranche 10: skip internal agents
)


@pytest.mark.parametrize("yaml_path", YAMLS, ids=lambda p: p.stem)
class TestProfessionalismFloor:
    """One parameterised instance per agent — failures identify the exact YAML."""

    def test_no_defensive_opener(self, yaml_path: Path):
        """System prompts must not OPEN with 'You are NOT a …' — a defensive
        posture that undermines expert framing. The pattern can appear later
        in the prompt (e.g. scope boundaries) but not as the first line."""
        with open(yaml_path) as f:
            spec = yaml.safe_load(f) or {}
        sp = (spec.get("system_prompt") or "").strip()
        if not sp:
            pytest.skip("no system_prompt in this YAML")
        first_100 = sp[:120]
        assert not re.search(r"^\s*you are NOT\b", first_100, re.IGNORECASE), (
            f"{yaml_path}: system_prompt opens with 'You are NOT' — replace with "
            f"a confident role statement; move boundaries deeper into the prompt"
        )

    def test_limited_i_cannot(self, yaml_path: Path):
        """Prefer bracketed flags like [SPECIALIST REVIEW] over 'I cannot'."""
        with open(yaml_path) as f:
            spec = yaml.safe_load(f) or {}
        sp = spec.get("system_prompt") or ""
        hits = len(re.findall(r"\bI cannot\b", sp, re.IGNORECASE))
        assert hits < 3, (
            f"{yaml_path}: 'I cannot' appears {hits} times — prefer "
            f"[SPECIALIST REVIEW] or [VERIFY] flags"
        )


class TestAggregateSanity:
    def test_exactly_eighty_agents(self):
        assert len(YAMLS) == 80
