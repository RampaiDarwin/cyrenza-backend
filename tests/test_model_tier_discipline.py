"""
Phase D4 — model-tier discipline lint rule.

Model-ID strings (``claude-opus-4-6``, ``gpt-5.4``, etc.) may only
appear in the canonical registry + the env-default layer + the
provider-dispatch file. Everywhere else must refer to models by
capability tier (``"expert"``, ``"advanced"``, etc.) or via named
constants from :mod:`cyrenza.llm.registry`
(``BACKGROUND_MODEL``, ``ROUTING_MODEL``, ``LONG_CONTEXT_MODEL``).

The scan is AST-based so it only sees string literals, not comments
or docstrings. If a legitimate violation appears, extend
:data:`_ALLOWLIST` with the path and justification.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_CYRENZA_ROOT = _REPO_ROOT / "cyrenza"


_ALLOWLIST: set[Path] = {
    # Canonical source of truth for model metadata.
    _CYRENZA_ROOT / "llm" / "registry.py",
    # Pydantic settings defaults — env-overridable via .env.
    _CYRENZA_ROOT / "config.py",
    # Provider dispatch needs to branch on model families
    # (e.g. ``model.model_id.startswith(("o3", "o4"))``).
    _CYRENZA_ROOT / "llm" / "providers.py",
}


_MODEL_ID_PATTERN = re.compile(
    r"\b("
    r"claude-(?:opus|sonnet|haiku)-[0-9][A-Za-z0-9._-]*"
    r"|gpt-(?:5[.\-][0-9]+[A-Za-z0-9._-]*|4\.1[A-Za-z0-9._-]*|4o[A-Za-z0-9._-]*)"
    r"|gemini-[23]\.[0-9]+[A-Za-z0-9._-]*"
    r"|\bo3\b|\bo4-mini\b"
    r")"
)


def _iter_python_files() -> list[Path]:
    return [
        p for p in _CYRENZA_ROOT.rglob("*.py")
        if "__pycache__" not in p.parts
    ]


def _collect_docstring_nodes(tree: ast.AST) -> set[int]:
    docstring_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(
            node,
            (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
        ):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(
                body[0].value, ast.Constant,
            ) and isinstance(body[0].value.value, str):
                docstring_ids.add(id(body[0].value))
    return docstring_ids


def _scan_file_for_model_ids(path: Path) -> list[tuple[int, str]]:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return []

    docstring_ids = _collect_docstring_nodes(tree)
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in docstring_ids:
            continue
        if _MODEL_ID_PATTERN.search(node.value):
            hits.append((getattr(node, "lineno", 0), node.value.strip()[:120]))
    return hits


class TestModelTierDiscipline:

    def test_model_ids_stay_in_registry(self):
        offenders: dict[Path, list[tuple[int, str]]] = {}
        for path in _iter_python_files():
            if path in _ALLOWLIST:
                continue
            hits = _scan_file_for_model_ids(path)
            if hits:
                offenders[path] = hits

        if offenders:
            lines = [
                "Model-ID string literals found outside llm/registry.py.",
                "Use resolve_model('expert') or a named registry constant.",
                "",
            ]
            for path, hits in sorted(offenders.items()):
                rel = path.relative_to(_REPO_ROOT)
                for lineno, literal in hits:
                    lines.append(f"  {rel}:{lineno}  \"{literal}\"")
            lines.append("")
            lines.append(
                "If a new escape hatch is truly needed, add the file "
                "to _ALLOWLIST in tests/test_model_tier_discipline.py."
            )
            pytest.fail("\n".join(lines))

    def test_registry_is_the_source_of_truth(self):
        from cyrenza.llm.registry import (
            BACKGROUND_MODEL,
            LONG_CONTEXT_MODEL,
            MODELS,
            ROUTING_MODEL,
            TIER_DEFAULTS,
        )
        assert len(MODELS) >= 10
        assert set(TIER_DEFAULTS.keys()) >= {
            "basic", "standard", "advanced", "expert", "frontier",
        }
        for const, name in [
            (BACKGROUND_MODEL, "BACKGROUND_MODEL"),
            (ROUTING_MODEL, "ROUTING_MODEL"),
            (LONG_CONTEXT_MODEL, "LONG_CONTEXT_MODEL"),
        ]:
            assert const in MODELS, f"{name} = {const!r} not in MODELS"

    def test_allowlist_is_minimal(self):
        assert len(_ALLOWLIST) <= 4, (
            "The model-tier-discipline allowlist has grown beyond the "
            "reviewed ceiling (4 entries)."
        )
        for path in _ALLOWLIST:
            assert path.exists(), f"Allowlisted path does not exist: {path}"
