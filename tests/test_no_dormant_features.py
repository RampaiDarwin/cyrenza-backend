"""Principle #1 gate — "If it doesn't run, it doesn't exist."

This file is the structural enforcement of CLAUDE.md's first principle.
Failure modes it catches at PR-review time, not at audit time:

  1. A router module under ``cyrenza/routers/`` defines endpoints
     (``@router.get/post/...``) but is never mounted via
     ``app.include_router(...)`` in ``app.py``. The 2026-05-11 audit
     found ``word_addin.py`` in this state — 547 LOC of an HTTP
     surface no one could call.

  2. A tool class subclasses ``BaseTool`` and is registered in
     ``cyrenza/tools/registry.py`` but no agent YAML declares it
     in its ``tools:`` list. Registered-but-undeclared = dead.

  3. A ``ChatRequest`` schema field is defined on the Pydantic model
     but never read in any production code path. Write-only fields
     are the audience-variants failure mode that motivated this
     gate.

The gate is intentionally narrow — it covers the three patterns we
have evidence of, not every possible kind of stub. Adding a new
pattern is a single new test function in this file.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CYRENZA = REPO_ROOT / "cyrenza"


# =============================================================================
# Helper: load source files once
# =============================================================================


def _app_py_source() -> str:
    return (CYRENZA / "app.py").read_text()


def _all_router_modules() -> list[Path]:
    """All Python files under cyrenza/routers/ except __init__ + the
    admin/ subpackage's helpers (which are mounted via the admin
    aggregator, not directly)."""
    out: list[Path] = []
    for p in (CYRENZA / "routers").rglob("*.py"):
        if p.name in {"__init__.py", "_common.py"}:
            continue
        out.append(p)
    return out


def _defines_endpoints(source: str) -> bool:
    """Heuristic: the file contains at least one FastAPI decorator
    like ``@router.get`` / ``@router.post`` / etc."""
    return bool(re.search(
        r"@\s*(?:router|admin_router|authenticated_router|public_router)"
        r"\.(?:get|post|put|patch|delete|head|options)\s*\(",
        source,
    ))


def _mount_string_for_router(router_filename: str) -> str:
    """The substring app.py is expected to contain when this router
    is mounted. We look for the module name appearing alongside an
    ``include_router`` call OR a direct ``router=...`` import name."""
    return router_filename.removesuffix(".py")


# =============================================================================
# Pattern 1 — router defines endpoints but is unmounted
# =============================================================================


def test_every_endpoint_router_is_mounted() -> None:
    """Every file in ``cyrenza/routers/`` that defines endpoints must
    be referenced by ``app.py`` (typically via
    ``app.include_router(...)`` or as part of the admin aggregator).
    """
    app_src = _app_py_source()
    admin_init = (CYRENZA / "routers" / "admin" / "__init__.py").read_text()
    # The platform/ package mounts its sub-routers exactly like admin/:
    # each ``cyrenza/routers/platform/<name>.py`` exposes a ``router``
    # that ``platform/__init__.py`` aggregates via ``include_router``,
    # and app.py mounts that single aggregated ``platform.router``. The
    # aggregator is the authoritative mount evidence for these modules
    # (the substring-in-app.py heuristic passes some of them only by
    # coincidence — e.g. "billing"/"agents" appear in app.py for
    # unrelated reasons — and misses the rest). Consult it explicitly.
    platform_init = (CYRENZA / "routers" / "platform" / "__init__.py").read_text()

    failures: list[str] = []
    for router_path in _all_router_modules():
        source = router_path.read_text()
        if not _defines_endpoints(source):
            continue
        rel = router_path.relative_to(REPO_ROOT)
        module_name = router_path.stem
        # Admin + platform sub-routers are mounted via their package
        # __init__.py aggregators, not directly in app.py — check all
        # three files.
        if (
            module_name in app_src
            or module_name in admin_init
            or module_name in platform_init
        ):
            continue
        failures.append(
            f"{rel} defines endpoints but is not referenced in app.py or admin/__init__.py. "
            f"Either mount it (``app.include_router(...)``) or delete it."
        )

    if failures:
        joined = "\n  - ".join(failures)
        pytest.fail(
            "Principle #1 violation — dormant router(s) detected:\n  - "
            + joined
        )


# =============================================================================
# Pattern 2 — tool registered but no agent declares it
# =============================================================================


def _registered_tool_names() -> set[str]:
    """Read tools/registry.py and extract the list of tool class names
    registered via ``_registry.register(tool_cls())``."""
    registry_src = (CYRENZA / "tools" / "registry.py").read_text()
    # The for-loop iterates a list of class names. Catch every Name
    # token inside the ``for tool_cls in [...]`` body.
    m = re.search(r"for\s+tool_cls\s+in\s+\[([^\]]+)\]", registry_src, re.DOTALL)
    if not m:
        return set()
    block = m.group(1)
    class_names = re.findall(r"\b([A-Z][a-zA-Z0-9]+Tool)\b", block)
    return set(class_names)


def _tool_class_to_name() -> dict[str, str]:
    """Map ``ToolClassName`` → its ``name`` string by finding the
    ``return "..."`` inside the ``def name`` property of each tool
    class. Cheap regex parse — good enough for this gate.
    """
    out: dict[str, str] = {}
    for p in (CYRENZA / "tools").rglob("*.py"):
        src = p.read_text()
        # Match: class FooTool ... def name ... return "foo"
        for m in re.finditer(
            r"class\s+(\w+Tool)\b[^{]*?@property\s*\n\s*def\s+name\s*\([^)]*\)\s*->\s*str:\s*\n\s*return\s+[\"']([^\"']+)[\"']",
            src,
            re.DOTALL,
        ):
            out[m.group(1)] = m.group(2)
    return out


def _agent_yaml_tool_declarations() -> set[str]:
    """Union of every tool name declared by any agent YAML's
    ``tools:`` block. We accept both bare strings (``- vault_search``)
    and dict refs (``- tool_id: vault_search``).
    """
    declared: set[str] = set()
    agents_dir = CYRENZA / "agents" / "definitions"
    for p in agents_dir.rglob("*.yaml"):
        # Skip archetype references, defaults, archived — these are
        # not loaded as real agents.
        rel = str(p.relative_to(agents_dir))
        if (
            rel.startswith("_archive_history")
            or rel.startswith("_archived")
            or rel.startswith("_archetype")
            or rel.startswith("_defaults")
        ):
            continue
        src = p.read_text()
        # Match either ``- foo_tool`` or ``- tool_id: foo_tool``
        for tool_name in re.findall(r"^\s*-\s+([a-z_][a-z0-9_]*)\s*$", src, re.MULTILINE):
            declared.add(tool_name)
        for tool_name in re.findall(r"tool_id:\s+([a-z_][a-z0-9_]*)", src):
            declared.add(tool_name)
    return declared


def test_every_registered_tool_is_declared_by_some_agent() -> None:
    """Every Tool class registered in ``tools/registry.py`` must be
    declared by at least one agent YAML's ``tools:`` block. A tool
    registered but never declared is dead code — the agent loop will
    never invoke it.

    Tools that are universal (used by ALL agents implicitly, e.g. via
    runtime registration) are exempted via the ``_UNIVERSAL_TOOLS``
    allow-list below.
    """
    # Tools registered universally / via runtime injection rather
    # than agent YAML declaration. Each entry needs justification.
    #
    # 2026-05-11 — first run of this gate surfaced seven registered-
    # but-undeclared tools. They fall into three categories:
    #
    #   A) Name mismatch — tool's ``name`` property doesn't match what
    #      agents actually declare. Bug; fix at the source.
    #
    #   B) Genuinely dormant — the tool was built but never wired into
    #      any agent. Principle #1 violation; should be deleted unless
    #      a near-term agent will declare it.
    #
    #   C) Half-shipped feature — tool was built as part of a phase
    #      that was supposed to wire it into specific agents, but the
    #      agent-side declaration was forgotten. Fix by adding to the
    #      relevant agent YAMLs.
    #
    # Each allowlist entry below has a tracked TODO. The allowlist is
    # the official debt registry — every entry must have a follow-up.
    _UNIVERSAL_TOOLS: set[str] = {
        # CATEGORY A — name mismatch.
        # TODO(2026-05): ``WebFetchTool.name`` returns "web_fetch_url"
        # but agents declare "web_fetch". Pick one. Until then,
        # neither side fires. (Suspicion: the tool was renamed
        # at one point; rename never propagated.)
        "web_fetch_url",
        # CATEGORY C — half-shipped Phase H features.
        # TODO(2026-05): ``update_matter_workplan`` was built as the
        # agent-facing write-tool for matter workplans (CLAUDE.md
        # "Matters" section), but no matter-anchored agent declares
        # it. Either declare it on relevant agents (legal, finance,
        # CRE matter-archetype agents) or remove until the matter-
        # tooling wave ships.
        "update_matter_workplan",
        # Phase D (2026-05-15) RESOLVED — ``declare_multi_stage_plan``
        # and ``declare_incomplete`` were demoted from the registered
        # tool list. They remain as importable classes in
        # ``cyrenza.tools.dynamic_response`` for the legacy
        # [PLAN:...]/[INCOMPLETE:...] marker handler path but are no
        # longer dispatched as tools to the LLM.
        # CATEGORY B — genuinely dormant.
        # TODO(2026-05): ``vault_analyze_corpus`` + its drill-down
        # ``vault_corpus_cluster_details`` + ``vault_entity_search``
        # are all referenced throughout the pipeline (tool_routing
        # ceiling, plan_mode whitelist, config knobs) but no agent
        # YAML declares them. They CANNOT fire today. Decision
        # needed: declare on the relevant analyst archetypes or
        # delete the tool classes + their pipeline plumbing.
        "vault_analyze_corpus",
        "vault_corpus_cluster_details",
        "vault_entity_search",
        # Phase D (2026-05-15) — dialogue-control tools, universally
        # available to every agent so the model can call them for
        # clarification / options / checkpoint / next-step / upload
        # without each YAML having to declare them. They emit
        # structured ``choice`` SSE events via the dialogue-bridge
        # hook in ``_tool_execution``; the affordance the FE renders
        # IS the surface.
        "ask_user",
        "present_options",
        "pause_at_checkpoint",
        "propose_next_step",
        "request_vault_upload",
    }
    registered = _registered_tool_names()
    class_to_name = _tool_class_to_name()
    declared = _agent_yaml_tool_declarations()

    failures: list[str] = []
    for cls_name in registered:
        tool_name = class_to_name.get(cls_name)
        if tool_name is None:
            # Couldn't parse the tool's name string; skip — separate
            # quality issue, not the gate's concern.
            continue
        if tool_name in _UNIVERSAL_TOOLS:
            continue
        if tool_name not in declared:
            failures.append(
                f"{cls_name} (name='{tool_name}') is registered in "
                f"tools/registry.py but no agent YAML declares it in "
                f"its ``tools:`` block. Either declare it on an "
                f"agent, add it to _UNIVERSAL_TOOLS with justification, "
                f"or delete the class + registration."
            )

    if failures:
        joined = "\n  - ".join(failures)
        pytest.fail(
            "Principle #1 violation — registered-but-undeclared tool(s):\n  - "
            + joined
        )


# =============================================================================
# Pattern 3 — ChatRequest fields written but never read
# =============================================================================


def _chat_request_fields() -> set[str]:
    """Parse cyrenza/models.py for the field names on the
    ``class ChatRequest`` definition. Best-effort regex — catches
    standard Pydantic field forms (``name: type = ...``).
    """
    src = (CYRENZA / "models.py").read_text()
    m = re.search(
        r"class\s+ChatRequest\s*\(BaseModel\)\s*:(.*?)(?=^class\s+\w)",
        src,
        re.DOTALL | re.MULTILINE,
    )
    if not m:
        return set()
    body = m.group(1)
    # Field shape: leading 4 spaces + name + : + type ...
    fields: set[str] = set()
    for line in body.splitlines():
        fm = re.match(r"^    ([a-z_][a-z0-9_]*)\s*:", line)
        if fm:
            fields.add(fm.group(1))
    return fields


def test_every_chat_request_field_is_read_somewhere() -> None:
    """Each Pydantic field on ``ChatRequest`` must be read in at
    least one production path (excluding the model file itself and
    test files). Write-only fields are exactly the audience-variants
    failure mode that motivated this gate.
    """
    # Boilerplate fields that Pydantic / FastAPI uses internally —
    # not user-visible and don't need a downstream reader.
    _PYDANTIC_BOILERPLATE: set[str] = {"model_config"}

    fields = _chat_request_fields() - _PYDANTIC_BOILERPLATE
    if not fields:
        pytest.skip(
            "Couldn't parse ChatRequest fields — regex didn't match. "
            "If the class shape changed, update _chat_request_fields()."
        )

    # Grep all .py under cyrenza/ EXCEPT models.py for any read of
    # ``request.X`` / ``self.X`` / ``getattr(request, "X", ...)``.
    failures: list[str] = []
    for field in sorted(fields):
        found = False
        for p in CYRENZA.rglob("*.py"):
            if p.name == "models.py":
                continue
            src = p.read_text()
            patterns = [
                rf"\brequest\.{field}\b",
                rf"\bgetattr\s*\(\s*request\s*,\s*[\"']{field}[\"']",
                rf"\bbody\.{field}\b",
                # Some callers destructure or alias the request.
                rf"\b{field}\s*=\s*request\.\w+",
                rf"\bself\.{field}\b",
            ]
            for pat in patterns:
                if re.search(pat, src):
                    found = True
                    break
            if found:
                break
        if not found:
            failures.append(
                f"ChatRequest.{field} is defined but never read in any "
                f"non-models.py production file. Either wire it through "
                f"to a real consumer or delete the field."
            )

    if failures:
        joined = "\n  - ".join(failures)
        pytest.fail(
            "Principle #1 violation — write-only ChatRequest field(s):\n  - "
            + joined
        )
