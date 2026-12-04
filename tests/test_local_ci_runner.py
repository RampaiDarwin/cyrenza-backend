"""Regression tests for the local CI command builder."""

from __future__ import annotations

from scripts.run_ci import STANDARD_GATES


def test_unit_test_marker_expression_is_one_argument() -> None:
    gate = next(gate for gate in STANDARD_GATES if gate.name == "unit-tests")
    marker_index = len(gate.argv) - 1 - gate.argv[::-1].index("-m")

    assert gate.argv[marker_index + 1] == (
        "not integration and not chaos and not real_db "
        "and not real_redis and not real_weaviate and not vault_infra "
        "and not e2e"
    )
    assert "--cov=cyrenza" in gate.argv
    assert "--cov-branch" in gate.argv
    assert "--cov-fail-under=65" in gate.argv
