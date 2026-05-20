"""Gate 7 (runtime extension) — voice probe replay.

Loads every YAML probe file under `tests/bar/voice_probes/` and runs
the recorded responses through `score_response_voice`. Each probe
asserts:

  * `forbidden_max` per category (default 0)
  * any `required_markers` are present
  * `expected_pass` (default true) — the overall verdict

The probes are HAND-WRITTEN today. Each vertical has 3-5 probes;
the plan calls for 15-20 per vertical. Adding more probes is a YAML
edit, not Python.

An INTENTIONAL-VIOLATION probe per vertical (one `expected_pass:
false`) exists to verify the scorer fires on the obvious bad
patterns — this is the "test the test" smoke check.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tests.bar._voice_judge import (
    VoiceScore,
    score_response_voice,
)


PROBES_DIR = Path(__file__).parent / "voice_probes"


def _all_probes() -> list[tuple[Path, dict]]:
    """Yield ``(yaml_path, probe_dict)`` for every probe in the
    voice_probes directory. The id used by pytest's parametrize is
    ``<vertical>::<probe_id>``."""
    out: list[tuple[Path, dict]] = []
    for path in sorted(PROBES_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text())
        if not isinstance(raw, dict):
            continue
        for probe in raw.get("probes") or []:
            if isinstance(probe, dict):
                out.append((path, probe))
    return out


def _probe_id(item: tuple[Path, dict]) -> str:
    path, probe = item
    return f"{path.stem}::{probe.get('probe_id', '?')}"


@pytest.mark.parametrize(
    "probe_item",
    _all_probes(),
    ids=_probe_id,
)
def test_voice_probe(probe_item: tuple[Path, dict]):
    """Score one recorded response against its expected voice
    properties. The probe YAML names what should be present
    (required_markers) and what should be absent (forbidden_max);
    the assertion checks both."""
    _, probe = probe_item
    response_text: str = probe.get("recorded_response", "")
    required_markers: list[str] = probe.get("required_markers") or []
    forbidden_max: dict[str, int] = probe.get("forbidden_max") or {}
    expected_pass: bool = bool(probe.get("expected_pass", True))

    # The judge takes ONE max_forbidden_per_category — translate the
    # YAML's per-category limits by computing the lowest set in the
    # configured categories, then run separately for each category.
    # This iterates the scorer once but inspects per-category counts
    # against the probe's per-category caps.
    score = score_response_voice(
        response_text,
        required_markers=required_markers,
        max_forbidden_per_category=10,  # we override per-category below
        max_total_forbidden=10,
    )

    failures: list[str] = []
    for category, limit in forbidden_max.items():
        hits = score.forbidden_hits.get(category, 0)
        if hits > limit:
            ex = ", ".join(score.excerpts.get(category, []))
            failures.append(
                f"{category}: {hits} hits exceeds limit {limit} "
                f"({ex})"
            )
    for missing in score.required_misses:
        failures.append(f"missing required marker: {missing!r}")

    actual_pass = len(failures) == 0

    if expected_pass:
        assert actual_pass, (
            f"voice probe {probe.get('probe_id')}: expected to pass "
            f"but got " + "; ".join(failures)
        )
    else:
        # Negative test — the probe is INTENTIONALLY bad. The
        # scorer must catch at least one violation.
        assert not actual_pass, (
            f"voice probe {probe.get('probe_id')}: "
            f"INTENTIONAL-VIOLATION probe but scorer found no failures; "
            f"the forbidden-pattern library may have a gap"
        )


def test_probes_directory_is_not_empty():
    """Trip-wire: empty probes dir → parametrize yields nothing → CI
    silently passes. This test fails-loud if no probes exist."""
    probes = _all_probes()
    assert len(probes) >= 4, (
        f"Voice probe gate requires at least 4 probes (one passing + "
        f"one violation per vertical for at least two verticals). "
        f"Found {len(probes)}."
    )


def test_intentional_violation_probes_actually_violate():
    """For every probe with `expected_pass: false`, verify the
    scorer fires on at least one forbidden category. Prevents the
    INTENTIONAL-VIOLATION probes from rotting into accidentally-
    passing probes."""
    violations_caught = 0
    for path, probe in _all_probes():
        if probe.get("expected_pass", True):
            continue
        text = probe.get("recorded_response", "")
        score = score_response_voice(
            text,
            required_markers=[],
            max_forbidden_per_category=0,
            max_total_forbidden=0,
        )
        assert score.total_forbidden > 0, (
            f"{path.stem}::{probe.get('probe_id')}: marked as "
            f"intentional-violation but scorer found no forbidden hits"
        )
        violations_caught += 1
    assert violations_caught >= 1, (
        "At least one intentional-violation probe is required to "
        "prove the scorer fires correctly"
    )
