"""CI gate: every artifact_type renders + passes integrity + reviewer-parses.

Runs :func:`cyrenza.tools.artifact_synthesis.smoke.run_all_artifact_smoke`
in-process with the reviewer stubbed. No LLM calls — fast.
"""

from __future__ import annotations

import pytest

from cyrenza.tools.artifact_synthesis.smoke import (
    ArtifactSmokeReport,
    run_all_artifact_smoke,
)
from cyrenza.tools.artifact_synthesis.templates import all_artifact_types


def test_all_artifact_types_pass_smoke():
    report: ArtifactSmokeReport = run_all_artifact_smoke(
        use_live_reviewer=False,
    )

    assert report.total >= 100, (
        f"Only {report.total} artifact_types registered — "
        "expected >= 100. Did template_specs/ get truncated?"
    )

    failures = [e for e in report.entries if not e.passed]
    if failures:
        detail = "\n".join(
            f"  - {e.artifact_type}: {e.error or 'unknown'}"
            for e in failures
        )
        pytest.fail(
            f"{len(failures)}/{report.total} artifact_types failed "
            f"the nightly smoke:\n{detail}"
        )


def test_smoke_covers_every_registered_type():
    report = run_all_artifact_smoke(use_live_reviewer=False)
    covered = {e.artifact_type for e in report.entries}
    registered = set(all_artifact_types())
    missing = registered - covered
    assert not missing, (
        f"Smoke runner did not exercise {len(missing)} "
        f"registered types: {sorted(missing)}"
    )
