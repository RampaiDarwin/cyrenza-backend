"""
Phase D6 — docs-match-code CI gate.

The docs in ``docs/`` decay silently. A flag gets renamed, a module moves,
a model ID rolls forward — and the reference in ``docs/product/phases.md``
or ``docs/frontend/*.md`` lingers. Over time the doc becomes a minefield
of stale names that mislead new contributors.

This test scans every ``.md`` under ``docs/`` for concrete code references
(file paths, class names, settings keys, model IDs) and fails when one
refers to something the current codebase doesn't contain.

Scope (deliberately narrow — false positives erode trust in a lint):

* **Module paths** — backtick-wrapped ``cyrenza/…`` or ``tests/…`` paths,
  verified with :func:`pathlib.Path.exists`.
* **Class / row names** — backtick-wrapped capitalised identifiers that
  look like ORM rows, agents, or protocols. Verified via grep across
  ``cyrenza/`` source.
* **Settings keys** — phrases like ``settings.foo_bar`` or
  ``CYRENZA_FOO_BAR`` — verified against ``cyrenza/config.py``.
* **Model IDs** — Cyrenza-family model strings — verified against
  :data:`cyrenza.llm.registry.MODELS`.

If a reference is genuinely external ("the Anthropic Claude Opus 4.6
model" is prose, not a code reference), wrap it so the regex doesn't
match — plain text works; only backticked / prefixed forms are scanned.
If a legitimate reference is being falsely flagged, extend
:data:`_REF_ALLOWLIST` below with a one-line justification.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_CYRENZA_ROOT = _REPO_ROOT / "cyrenza"
_DOCS_ROOT = _REPO_ROOT / "docs"


# Known-false-positive tokens. Every entry needs a justification —
# "we removed it in Dxx" keeps the allowlist pruneable.
_REF_ALLOWLIST: set[str] = {
    # Historical flag references preserved in changelog-style docs.
    "memory_correction_detection",
    # Commonly named example paths in tutorials.
    "cyrenza/agents/definitions/my_industry/my_agent.yaml",
    # Phase A (2026-05-15) dropped these orchestration-replay tables via
    # migration 080. Docs cite them in history notes so readers
    # understand what was retired.
    "ExecutionPlanRow",
    "ExecutionPhaseLogRow",
}


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------


# Backtick-wrapped file path inside the repo.
# Matches `cyrenza/...` or `tests/...` or `alembic/versions/...`.
_PATH_RE = re.compile(
    r"`((?:cyrenza|tests|alembic/versions|scripts|docs)/"
    r"[A-Za-z0-9_./\-]+\.(?:py|yaml|yml|md|sql))`"
)

# Backtick-wrapped ClassName / RowName / ConstantName.
# Must be a bare identifier — rules out call expressions and attribute
# access. "ClassName.method" lands as ClassName via the trailing dot
# being stripped during the scan.
_CLASS_RE = re.compile(r"`([A-Z][A-Za-z0-9_]{2,}(?:Row|Error|Result|Context|Spec|Tool|Event|Config|Registry|Store))`")

# settings.snake_case_key — targets a bare ``settings.foo`` reference to a
# Pydantic *config* attribute (verified against config.py).
#
# It must NOT match an attribute chain like ``tenant.settings.foo`` or
# ``workspace.settings.foo`` — those are JSONB dict keys on the Tenant /
# Workspace ORM rows (e.g. ``tenant.settings.disabled_agents``,
# ``workspace.settings.auto_promotion_days``), which are legitimately absent
# from config.py and are documented accurately. Excluding a preceding ``.``
# (and other identifier chars) keeps the lint honest: a genuinely-removed
# config field ``settings.foo`` is still caught; a live JSONB settings key is
# not a false positive. Root cause of the pre-2026-07 D6 false positives.
_SETTINGS_RE = re.compile(
    r"(?:^|[^A-Za-z0-9_.])settings\.([a-z][a-z0-9_]{3,})"
)

# Environment-variable style keys used in docs: CYRENZA_FOO_BAR.
# Deliberately narrow — only uppercase + underscores, 6+ chars.
_ENV_RE = re.compile(r"`(CYRENZA_[A-Z0-9_]{4,})`")

# Cyrenza-family model IDs — same shape as the D4 lint so the two
# stay in sync.
_MODEL_ID_RE = re.compile(
    r"`("
    r"claude-(?:opus|sonnet|haiku)-[0-9][A-Za-z0-9._-]*"
    r"|gpt-(?:5[.\-][0-9]+[A-Za-z0-9._-]*|4\.1[A-Za-z0-9._-]*|4o[A-Za-z0-9._-]*)"
    r"|gemini-[23]\.[0-9]+[A-Za-z0-9._-]*"
    r")`"
)


# ---------------------------------------------------------------------------
# Resolvers — "does this token exist in the codebase?"
# ---------------------------------------------------------------------------


def _path_exists(rel_path: str) -> bool:
    """Resolve a backticked repo-relative path."""
    return (_REPO_ROOT / rel_path).exists()


_CODE_SEARCH_CACHE: dict[str, bool] = {}


def _symbol_exists(name: str) -> bool:
    """Crude grep across ``cyrenza/`` source files for the identifier.

    We look for either a definition line (``class X``, ``def X``) or a
    bare occurrence. False positives are acceptable here — the goal is
    to catch docs that reference removed names, not to enforce perfect
    symbol resolution.
    """
    if name in _CODE_SEARCH_CACHE:
        return _CODE_SEARCH_CACHE[name]
    pattern = re.compile(rf"\b{re.escape(name)}\b")
    for path in _CYRENZA_ROOT.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        try:
            if pattern.search(path.read_text(encoding="utf-8")):
                _CODE_SEARCH_CACHE[name] = True
                return True
        except (OSError, UnicodeDecodeError):
            continue
    _CODE_SEARCH_CACHE[name] = False
    return False


_SETTINGS_TEXT_CACHE: str | None = None


def _settings_key_exists(key: str) -> bool:
    """Check whether a Pydantic settings attribute is declared in
    ``cyrenza/config.py``. A valid declaration looks like ``key: ...``.
    """
    global _SETTINGS_TEXT_CACHE
    if _SETTINGS_TEXT_CACHE is None:
        try:
            _SETTINGS_TEXT_CACHE = (
                _CYRENZA_ROOT / "config.py"
            ).read_text(encoding="utf-8")
        except OSError:
            _SETTINGS_TEXT_CACHE = ""
    return re.search(
        rf"^\s*{re.escape(key)}\s*:", _SETTINGS_TEXT_CACHE, re.MULTILINE,
    ) is not None


_OS_ENV_KEYS_CACHE: set[str] | None = None


def _os_env_keys() -> set[str]:
    """Every ``CYRENZA_*`` env var read directly via ``os.getenv(...)`` /
    ``os.environ[...]`` / ``os.environ.get(...)`` anywhere in the repo
    (tests, scripts, conftest, pyproject markers).

    Not every Cyrenza env var is a Pydantic *config* field — CI + test
    harness knobs like ``CYRENZA_TEST_DB_URL``, ``CYRENZA_TEST_REDIS_URL``,
    ``CYRENZA_BASE_URL``, and ``CYRENZA_ROUTING_CALIBRATED`` are consumed by
    ``os.getenv`` in conftest / integration tests / scripts and are
    documented accurately in the runbooks. Treating them as stale because
    they're absent from ``config.py`` is a false positive.
    """
    global _OS_ENV_KEYS_CACHE
    if _OS_ENV_KEYS_CACHE is not None:
        return _OS_ENV_KEYS_CACHE
    keys: set[str] = set()
    env_ref_re = re.compile(r"[\"'](CYRENZA_[A-Z0-9_]{4,})[\"']")
    scan_dirs = [_REPO_ROOT / "tests", _REPO_ROOT / "scripts"]
    scan_files = [_REPO_ROOT / "pyproject.toml"]
    for base in scan_dirs:
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.suffix not in {".py", ".toml", ".cfg", ".ini", ".sh"}:
                continue
            if "__pycache__" in path.parts:
                continue
            try:
                keys.update(env_ref_re.findall(path.read_text(encoding="utf-8")))
            except (OSError, UnicodeDecodeError):
                continue
    for path in scan_files:
        try:
            keys.update(env_ref_re.findall(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
    _OS_ENV_KEYS_CACHE = keys
    return keys


def _env_var_exists(key: str) -> bool:
    """Resolve a ``CYRENZA_*`` env var reference.

    Two legitimate homes: (1) a Pydantic settings field — Pydantic derives
    the env var from the field name by upper-casing + the ``CYRENZA_``
    ``env_prefix`` (so ``CYRENZA_FOO_BAR`` matches ``foo_bar`` in
    config.py); (2) a direct ``os.getenv``/``os.environ`` read for a CI /
    test-harness / script knob (see :func:`_os_env_keys`). A reference is
    stale only when it appears in neither.
    """
    stripped = key.removeprefix("CYRENZA_").lower()
    if _settings_key_exists(stripped):
        return True
    return key in _os_env_keys()


_MODEL_IDS_CACHE: set[str] | None = None


def _model_id_exists(model_id: str) -> bool:
    """Lookup against the live ``MODELS`` dict + the special constants
    (``BACKGROUND_MODEL``, etc.) in ``llm/registry.py``."""
    global _MODEL_IDS_CACHE
    if _MODEL_IDS_CACHE is None:
        try:
            from cyrenza.llm.registry import (
                BACKGROUND_MODEL,
                LONG_CONTEXT_MODEL,
                MODELS,
                ROUTING_MODEL,
            )
            ids = set(MODELS.keys())
            ids.update({BACKGROUND_MODEL, LONG_CONTEXT_MODEL, ROUTING_MODEL})
            _MODEL_IDS_CACHE = ids
        except Exception:
            _MODEL_IDS_CACHE = set()
    return model_id in _MODEL_IDS_CACHE


# ---------------------------------------------------------------------------
# Scanner
# ---------------------------------------------------------------------------


def _iter_doc_files() -> list[Path]:
    return sorted(_DOCS_ROOT.rglob("*.md"))


def _scan_doc(path: Path) -> list[tuple[int, str, str]]:
    """Return a list of (line_number, category, token) for each bad ref
    in the doc. Lines are 1-based."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []

    bad: list[tuple[int, str, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in _PATH_RE.finditer(line):
            token = match.group(1)
            if token in _REF_ALLOWLIST:
                continue
            if not _path_exists(token):
                bad.append((lineno, "path", token))
        for match in _CLASS_RE.finditer(line):
            token = match.group(1)
            if token in _REF_ALLOWLIST:
                continue
            if not _symbol_exists(token):
                bad.append((lineno, "class", token))
        for match in _SETTINGS_RE.finditer(line):
            token = match.group(1)
            if token in _REF_ALLOWLIST:
                continue
            if not _settings_key_exists(token):
                bad.append((lineno, "setting", token))
        for match in _ENV_RE.finditer(line):
            token = match.group(1)
            if token in _REF_ALLOWLIST:
                continue
            if not _env_var_exists(token):
                bad.append((lineno, "env", token))
        for match in _MODEL_ID_RE.finditer(line):
            token = match.group(1)
            if token in _REF_ALLOWLIST:
                continue
            if not _model_id_exists(token):
                bad.append((lineno, "model", token))
    return bad


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestDocsMatchCode:
    """Every backticked code reference in docs/ must resolve to
    something the codebase actually contains."""

    def test_all_doc_references_resolve(self):
        offenders: dict[Path, list[tuple[int, str, str]]] = {}
        for doc in _iter_doc_files():
            bad = _scan_doc(doc)
            if bad:
                offenders[doc] = bad

        if offenders:
            lines = [
                "Doc files contain references that don't resolve in the codebase.",
                "This is the D6 docs-match-code gate — keep docs honest by "
                "deleting or updating stale references.",
                "",
            ]
            for path, issues in sorted(offenders.items()):
                rel = path.relative_to(_REPO_ROOT)
                for lineno, category, token in issues:
                    lines.append(f"  {rel}:{lineno}  [{category}]  {token!r}")
            lines.append("")
            lines.append(
                "If a reference is intentional (e.g. historical "
                "changelog, tutorial placeholder), add it to "
                "_REF_ALLOWLIST in tests/test_docs_match_code.py with "
                "a one-line justification."
            )
            pytest.fail("\n".join(lines))

    def test_allowlist_has_justifications(self):
        """Every allowlisted token must be referenced only for
        documented reasons — the allowlist shouldn't grow unchecked."""
        assert len(_REF_ALLOWLIST) <= 8, (
            "The D6 reference allowlist has grown beyond the reviewed "
            "ceiling (8 entries). Before adding more, confirm the "
            "entry genuinely needs to stay and has a one-line "
            "justification inline."
        )
