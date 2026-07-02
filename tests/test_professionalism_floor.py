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


# Meta buckets under definitions/ that are NOT live production agents:
# reference specs, per-industry defaults, and decommissioned history. The
# professionalism floor above still runs over them (harmless), but the
# aggregate agent-count tripwire must count only real production agents.
_META_BUCKETS = frozenset({
    "_system", "_archived", "_archive_history", "_defaults",
    "_archetype_references",
})
PRODUCTION_YAMLS = sorted(
    p for p in DEFINITIONS_ROOT.rglob("*.yaml")
    if not (_META_BUCKETS & set(p.parts))
)


class TestAggregateSanity:
    def test_production_agent_count(self):
        # STALE-EXPECTATION FIX (2026-07-02): the old assertion `len(YAMLS) == 80`
        # was doubly obsolete — it predated both the 160-agent expansion and the
        # 2026-06 CRE-only refocus (see docs/CYRENZA_NORTH_STAR.md). The repo now
        # ships a focused CRE deal-desk suite: 19 commercial_real_estate agents +
        # 1 finance agent = 20 production specialists. `YAMLS` (used by the
        # parametrized floor above) intentionally still includes archived/reference
        # YAMLs, so this tripwire counts the production subset explicitly.
        assert len(PRODUCTION_YAMLS) == 20, (
            "Production agent count drifted — expected 20 (19 CRE + 1 finance). "
            f"Got {len(PRODUCTION_YAMLS)}: "
            f"{[p.relative_to(DEFINITIONS_ROOT).as_posix() for p in PRODUCTION_YAMLS]}"
        )
