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

import datetime as _datetime_module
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

# --- frozen clock -------------------------------------------------
#
# The DOCX + PDF cover pages render ``datetime.now().strftime("%B %Y")``
# directly into body content (create_artifact.py — cover date line,
# both the docx and pdf builders). The normaliser strips *metadata*
# timestamps (core.xml, /CreationDate) but cannot reach a month-year
# stamp baked into the document body — in the PDF it sits inside a
# Flate-compressed content stream. Without a frozen clock, every
# fixture that renders a cover drifts on the 1st of each month and
# the goldens fail with a one-string diff ("June 2026" -> "July
# 2026") — the same re-breaks-later trap _normalise.py documents for
# the pptx body ISO dates.
#
# Both cover builders do a *function-local* ``from datetime import
# datetime``, so substituting ``datetime.datetime`` on the stdlib
# module at test time is picked up at render time. The frozen
# instant is pinned to June 2026 because that is the month the
# committed goldens encode — freezing there keeps the golden bytes
# valid without a re-bless. GOLDEN_UPDATE renders run under the same
# freeze, so future re-blesses stay date-stable too.


class _FrozenDatetime(_datetime_module.datetime):
    """datetime subclass with ``now()``/``today()`` pinned. A subclass
    (not a stub) so isinstance checks and strftime keep working in
    python-docx / reportlab code paths."""

    _FROZEN = (2026, 6, 15, 12, 0, 0)

    @classmethod
    def now(cls, tz=None):  # noqa: D102 — stdlib signature
        return cls(*cls._FROZEN, tzinfo=tz)

    @classmethod
    def today(cls):  # noqa: D102 — stdlib signature
        return cls(*cls._FROZEN)


_RENDER_STACK_WARMED = False


def _warm_render_stack() -> None:
    """Force every lazy renderer dependency (openpyxl, reportlab,
    python-docx, python-pptx, ...) into sys.modules BEFORE the clock
    patch is first applied. openpyxl in particular is imported inside
    ``_create_xlsx`` at first render; if that first import happens
    while ``datetime.datetime`` is patched, openpyxl's typed
    descriptors capture the frozen class as ``expected_type`` for the
    life of the process and every LATER unpatched xlsx render in the
    same pytest session fails with ``TypeError: expected
    _FrozenDatetime``. One throwaway render per format, unpatched,
    warms the whole dependency graph with real datetime bindings —
    self-maintaining, no hand-curated module list."""
    global _RENDER_STACK_WARMED
    if _RENDER_STACK_WARMED:
        return
    from tests.golden_fixtures.specs import SIMPLE_REPORT
    for _fmt in supported_formats():
        RENDERERS[_fmt].render(SIMPLE_REPORT)
    _RENDER_STACK_WARMED = True


@pytest.fixture(autouse=True)
def _freeze_render_clock(monkeypatch):
    """Pin the render-time clock for every test in this module so
    body-content date stamps (the professional cover's "%B %Y" line)
    are deterministic. Restored automatically after each test."""
    _warm_render_stack()
    monkeypatch.setattr(_datetime_module, "datetime", _FrozenDatetime)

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
            for i, (el, al) in enumerate(zip(exp_lines, act_lines, strict=False)):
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
    for _name, _, fmt in _PARAMS:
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
