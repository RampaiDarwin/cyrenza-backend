"""Artifact-renderer characterisation goldens (T12.P4a).

Byte-level regression fixtures for every output format every
renderer produces, given a fixed ``RenderSpec`` input. These
goldens anchor the renderers' behaviour so the upcoming T12.P2
(quality-gate tightening), T12.P3 (PPTX deep render), and T12.P4b
(create_artifact.execute collapse) changes are detectable — if any
of them shifts byte output for a given fixture, the
characterisation test fails and the operator either fixes the
regression or runs ``GOLDEN_UPDATE=1 pytest tests/test_artifact_characterisation.py``
to intentionally re-baseline.

Per-format nondeterminism (timestamps, GUIDs, rId ordering) is
stripped by :mod:`tests.golden_fixtures._normalise` so the goldens
are stable across re-renders. The normalisation rules are
conservative — they strip provably-variable bytes (creation
dates, modification dates, random rIds) but nothing semantic.

Fixtures live in :mod:`tests.golden_fixtures.specs`. Each fixture
is a ``(name, RenderSpec)`` pair; the test parametrises over
fixtures × formats.
"""

from __future__ import annotations
