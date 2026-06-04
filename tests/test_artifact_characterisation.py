"""Characterisation tests for the artifact renderers (T12.P4a).

Every fixture × format pair has a byte-level golden. Regressions
in T12.P2 / T12.P3 / T12.P4b must either be intentional (operator
re-baselines via ``GOLDEN_UPDATE=1``) or fix the unintended change
that shifted the bytes. No silent byte drift.

How to regenerate
-----------------
After a legitimate renderer change:

    GOLDEN_UPDATE=1 pytest tests/test_artifact_characterisation.py

This rewrites ``tests/golden_fixtures/expected/<name>.<fmt>`` from
the current renderer output (post-normalisation). Review the diff
in the commit, then commit the new bytes. No hidden regeneration
— the env var gate keeps the happy path byte-locked.

How it compares
---------------
The test normalises each renderer's output via
:func:`_normalise.normalise` (strips timestamps, rIds, PDF IDs,
etc.), then byte-compares against the saved golden. A mismatch
shows the offending format name plus a short byte-count delta —
the full diff of the non-normalised output isn't useful for
binary formats.

Coverage scope
--------------
Parametrised across ``ALL_FIXTURES`` × ``supported_formats()``.
Each fixture anchors a specific feature set (mixed citations +
trust tiers + FACT markers / legacy path / finance-vertical
web+PROV mix). The test count = |fixtures| × |formats|.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from cyrenza.tools.artifact_renderers import (
    RENDERERS,
    supported_formats,
)
from tests.golden_fixtures._normalise import normalise
from tests.golden_fixtures.specs import ALL_FIXTURES

GOLDEN_DIR = Path(__file__).parent / "golden_fixtures" / "expected"
GOLDEN_DIR.mkdir(parents=True, exist_ok=True)

# Formats that produce binary output — we write goldens as bytes
# and compare hashes. Text formats (markdown/html/json/csv/txt)
# also write as bytes but the diff message shows the actual
# content so small drifts are debuggable.
_BINARY_FORMATS = {"docx", "pdf", "pptx", "xlsx"}


def _golden_path(fixture_name: str, fmt: str) -> Path:
    return GOLDEN_DIR / f"{fixture_name}.{fmt}"


def _render(spec, fmt: str) -> bytes:
    """Render a fixture for a given format. Wrapped so a renderer
    raising surfaces as a test failure with a clear signal, not a
    mystery KeyError."""
    renderer = RENDERERS.get(fmt)
    assert renderer is not None, f"no renderer registered for format={fmt!r}"
    return renderer.render(spec)


def _format_size_delta(expected: bytes, actual: bytes) -> str:
    """Human-readable summary of a byte mismatch."""
    return (
        f"expected={len(expected):,} bytes, got={len(actual):,} bytes "
        f"(delta={len(actual) - len(expected):+,})"
    )


def _hash(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


# Parametrisation — one test row per (fixture, format) pair.
_PARAMS = [
    (name, spec, fmt)
    for name, spec in ALL_FIXTURES
    for fmt in supported_formats()
]


@pytest.mark.parametrize(
    "fixture_name,spec,fmt",
    _PARAMS,
    ids=[f"{name}-{fmt}" for name, _, fmt in _PARAMS],
)
def test_golden(fixture_name: str, spec, fmt: str) -> None:
    """Every (fixture, format) pair renders byte-identically to
    its saved golden after normalisation. Mismatches fail with a
    hint about the size delta + expected hash."""
    rendered = _render(spec, fmt)
    normalised = normalise(fmt, rendered)

    golden = _golden_path(fixture_name, fmt)
    if os.environ.get("GOLDEN_UPDATE") == "1":
        golden.write_bytes(normalised)
        return

    if not golden.exists():
        pytest.skip(
            f"golden missing: {golden}. "
            "Run `GOLDEN_UPDATE=1 pytest "
            "tests/test_artifact_characterisation.py` to generate."
        )

    expected = golden.read_bytes()
    if expected == normalised:
        return

    # Extra signal for text-like formats — surface the first
    # divergent line so the failure is debuggable at a glance.
    if fmt not in _BINARY_FORMATS:
        try:
            exp_text = expected.decode("utf-8", errors="replace")
            act_text = normalised.decode("utf-8", errors="replace")
            exp_lines = exp_text.splitlines()
            act_lines = act_text.splitlines()
            for i, (el, al) in enumerate(zip(exp_lines, act_lines)):
                if el != al:
                    pytest.fail(
                        f"golden drift in {fixture_name}.{fmt} at "
                        f"line {i + 1}:\n"
                        f"  expected: {el!r}\n"
                        f"  got:      {al!r}\n"
                        f"  {_format_size_delta(expected, normalised)}\n"
                        f"  (run GOLDEN_UPDATE=1 to re-baseline if "
                        "intentional)"
                    )
            if len(exp_lines) != len(act_lines):
                pytest.fail(
                    f"golden drift in {fixture_name}.{fmt}: line "
                    f"count changed ({len(exp_lines)} -> "
                    f"{len(act_lines)})"
                )
        except Exception:
            pass

    pytest.fail(
        f"golden drift in {fixture_name}.{fmt}: "
        f"{_format_size_delta(expected, normalised)}; "
        f"expected-hash={_hash(expected)} got-hash={_hash(normalised)}. "
        f"Run GOLDEN_UPDATE=1 to re-baseline if intentional."
    )


def test_every_format_has_fixture_coverage() -> None:
    """Regression guard — every registered renderer must be
    exercised by at least one golden. Catches a renderer that
    ships without a fixture (and therefore without
    characterisation protection)."""
    registered = set(supported_formats())
    covered: set[str] = set()
    for name, _, fmt in _PARAMS:
        covered.add(fmt)
    missing = registered - covered
    assert not missing, (
        f"formats without golden coverage: {sorted(missing)}. "
        "Add a fixture to ALL_FIXTURES."
    )


def test_normalise_docx_is_stable() -> None:
    """Re-normalising an already-normalised DOCX byte stream must
    produce the same bytes — the normalisation must be
    idempotent, otherwise byte goldens would drift by their own
    normalisation output."""
    # Use the smallest fixture to keep the test quick.
    from tests.golden_fixtures.specs import SIMPLE_REPORT
    raw = _render(SIMPLE_REPORT, "docx")
    n1 = normalise("docx", raw)
    n2 = normalise("docx", n1)
    assert n1 == n2, "normalise(docx, ...) is not idempotent"


def test_normalise_pdf_is_stable() -> None:
    """Same idempotency guarantee for PDFs. reportlab's variable
    bytes (CreationDate / ModDate / ID) must be pinned."""
    from tests.golden_fixtures.specs import SIMPLE_REPORT
    raw = _render(SIMPLE_REPORT, "pdf")
    n1 = normalise("pdf", raw)
    n2 = normalise("pdf", n1)
    assert n1 == n2, "normalise(pdf, ...) is not idempotent"
