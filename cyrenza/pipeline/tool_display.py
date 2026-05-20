"""User-facing display labels for tool events.

Pre-2026-05 the FE had to read ``tool_name + input_args`` and render
its own per-tool prose. That meant every tool addition required FE
work, and the strings drifted between "Searching vault for ..." and
"vault_search: query=..." styles. This module centralises the
mapping so the SSE wire carries a ready-to-render string and the FE
just paints it as a bullet.

The contract is intentionally tight:

* ``make_tool_display_label(tool_name, args) -> str``
* Returns a short, present-tense sentence ("Searching ...", "Reading ...")
* Truncates long inputs at ~80 chars
* Falls back to a humanised tool name for unknown tools
* Never raises — bad input shapes degrade to the fallback label

The label is emitted on:

* ``tool_executing_event.display_label`` — drives the "running" bullet
* ``tool_result_event.display_label`` — drives the collapsed-result bullet

Tool-specific richness (e.g. resolving ``file_id`` to a filename) is
deliberately NOT done here. This module only sees the raw input
args. The FE can post-process when it has the lookup context.
"""
from __future__ import annotations

from typing import Any


_MAX_SUBJECT_LEN = 80


def _trim(text: Any, limit: int = _MAX_SUBJECT_LEN) -> str:
    """Coerce to string, strip, and ellipsise above the limit."""
    if text is None:
        return ""
    s = str(text).strip()
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip() + "…"


def _humanise_tool_name(tool_name: str) -> str:
    """Fallback when we have no per-tool template."""
    return tool_name.replace("_", " ").strip().capitalize() or "Tool"


def _label_web_search(args: dict[str, Any]) -> str:
    query = _trim(args.get("query") or args.get("q") or "")
    if not query:
        return "Searching the web"
    if args.get("regulatory_only"):
        return f"Searching regulatory sources for “{query}”"
    return f"Searching the web for “{query}”"


def _label_web_fetch(args: dict[str, Any]) -> str:
    url = _trim(args.get("url") or "", limit=120)
    return f"Fetching {url}" if url else "Fetching a web page"


def _label_vault_search(args: dict[str, Any]) -> str:
    query = _trim(args.get("query") or "")
    return f"Searching vault for “{query}”" if query else "Searching the vault"


def _label_vault_fetch_file(args: dict[str, Any]) -> str:
    file_id = _trim(args.get("file_id") or args.get("id") or "")
    return f"Reading file {file_id}" if file_id else "Reading a vault file"


def _label_vault_fetch_chunks(args: dict[str, Any]) -> str:
    file_id = _trim(args.get("file_id") or "")
    query = _trim(args.get("query") or "")
    if file_id and query:
        return f"Reading {file_id} for “{query}”"
    if file_id:
        return f"Reading chunks of {file_id}"
    return "Reading vault chunks"


def _label_vault_fetch_folder(args: dict[str, Any]) -> str:
    folder = _trim(args.get("folder_id") or args.get("folder") or "")
    return f"Reading folder {folder}" if folder else "Reading a vault folder"


def _label_vault_analyze_folder(args: dict[str, Any]) -> str:
    folder = _trim(args.get("folder_id") or args.get("folder") or "")
    instruction = _trim(args.get("instruction") or args.get("query") or "", limit=60)
    if folder and instruction:
        return f"Analysing folder {folder} — {instruction}"
    if folder:
        return f"Analysing folder {folder}"
    return "Analysing a vault folder"


def _label_vault_analyze_corpus(args: dict[str, Any]) -> str:
    query = _trim(args.get("query") or args.get("instruction") or "")
    folder_ids = args.get("folder_ids") or args.get("folders") or []
    n = len(folder_ids) if isinstance(folder_ids, list) else 0
    if query and n:
        return f"Analysing {n} folder{'s' if n != 1 else ''} for “{query}”"
    if query:
        return f"Analysing the corpus for “{query}”"
    if n:
        return f"Analysing {n} folder{'s' if n != 1 else ''}"
    return "Analysing the corpus"


def _label_vault_corpus_cluster_details(args: dict[str, Any]) -> str:
    cluster = _trim(args.get("cluster_id") or "")
    return f"Drilling into cluster {cluster}" if cluster else "Drilling into a corpus cluster"


def _label_vault_entity_search(args: dict[str, Any]) -> str:
    entity_type = _trim(args.get("entity_type") or "")
    entity_id = _trim(args.get("entity_id") or "")
    if entity_type and entity_id:
        return f"Searching {entity_type} {entity_id}"
    if entity_type:
        return f"Searching {entity_type}s"
    return "Searching by entity"


def _label_firm_knowledge_check(args: dict[str, Any]) -> str:
    topic = _trim(args.get("topic") or args.get("query") or "")
    return f"Checking firm history for “{topic}”" if topic else "Checking firm history"


def _label_document_extract(args: dict[str, Any]) -> str:
    file_id = _trim(args.get("file_id") or "")
    return f"Extracting content from {file_id}" if file_id else "Extracting document content"


def _label_create_artifact(args: dict[str, Any]) -> str:
    title = _trim(args.get("title") or "")
    fmt = _trim(args.get("format") or args.get("artifact_format") or "")
    if title and fmt:
        return f"Drafting {fmt}: {title}"
    if title:
        return f"Drafting {title}"
    if fmt:
        return f"Drafting {fmt} artifact"
    return "Drafting artifact"


def _label_delegate_agent(args: dict[str, Any]) -> str:
    target = _trim(args.get("to_agent_id") or args.get("agent_id") or "")
    return f"Consulting {target}" if target else "Consulting another agent"


def _label_capiq_query(args: dict[str, Any]) -> str:
    query = _trim(args.get("query") or args.get("entity") or "")
    return f"Querying Capital IQ for “{query}”" if query else "Querying Capital IQ"


def _label_westlaw_query(args: dict[str, Any]) -> str:
    query = _trim(args.get("query") or "")
    return f"Searching Westlaw for “{query}”" if query else "Searching Westlaw"


def _label_costar_query(args: dict[str, Any]) -> str:
    query = _trim(args.get("query") or "")
    return f"Searching CoStar for “{query}”" if query else "Searching CoStar"


def _label_batch_process(args: dict[str, Any]) -> str:
    file_ids = args.get("file_ids") or []
    n = len(file_ids) if isinstance(file_ids, list) else 0
    instruction = _trim(args.get("instruction") or "", limit=60)
    if n and instruction:
        return f"Processing {n} document{'s' if n != 1 else ''} — {instruction}"
    if n:
        return f"Processing {n} document{'s' if n != 1 else ''}"
    return "Processing documents"


def _label_calculator(args: dict[str, Any]) -> str:
    expression = _trim(args.get("expression") or "", limit=60)
    return f"Computing {expression}" if expression else "Computing"


def _label_remember(args: dict[str, Any]) -> str:
    kind = _trim(args.get("kind") or "")
    return f"Saving {kind} to memory" if kind else "Saving to memory"


def _label_create_watcher(args: dict[str, Any]) -> str:
    name = _trim(args.get("name") or args.get("watcher_type") or "")
    return f"Setting up watcher {name}" if name else "Setting up a watcher"


# Registry — tool_name → label fn. New tools register here.
_LABEL_REGISTRY: dict[str, Any] = {
    "web_search": _label_web_search,
    "web_fetch_url": _label_web_fetch,
    "vault_search": _label_vault_search,
    "vault_fetch_file": _label_vault_fetch_file,
    "vault_fetch_chunks": _label_vault_fetch_chunks,
    "vault_fetch_folder": _label_vault_fetch_folder,
    "vault_analyze_folder": _label_vault_analyze_folder,
    "vault_analyze_corpus": _label_vault_analyze_corpus,
    "vault_corpus_cluster_details": _label_vault_corpus_cluster_details,
    "vault_entity_search": _label_vault_entity_search,
    "firm_knowledge_check": _label_firm_knowledge_check,
    "document_extract": _label_document_extract,
    "create_artifact": _label_create_artifact,
    "delegate_to_agent": _label_delegate_agent,
    "delegate_agent": _label_delegate_agent,  # alias
    "capiq_query": _label_capiq_query,
    "westlaw_query": _label_westlaw_query,
    "costar_query": _label_costar_query,
    "batch_process": _label_batch_process,
    "calculator": _label_calculator,
    "remember": _label_remember,
    "create_watcher": _label_create_watcher,
}


def make_tool_display_label(
    tool_name: str,
    args: dict[str, Any] | None,
    narration_templates: dict[str, str] | None = None,
) -> str:
    """Return a short user-facing label for a tool call.

    Phase H.8 — when ``narration_templates`` is provided (the agent's
    YAML ``narration_templates`` dict), the agent's custom template
    for this tool wins over the generic per-tool default. The template
    is rendered with the tool's args so per-call substitutions work
    (``{folder}`` / ``{topic}`` / ``{filename}`` / etc.). Templates
    that reference args the call doesn't have fall through to the
    generic label — never crashes the stream.

    Examples:

      ``make_tool_display_label("web_search", {"query": "..."})``
        → ``"Searching the web for "..." "``

      With agent-specific narration:
      ``make_tool_display_label(
          "vault_fetch_folder",
          {"folder_id": "f-123"},
          narration_templates={
              "vault_fetch_folder": "Fanning out across {folder} — portfolio artifacts.",
          },
      )``
        → ``"Fanning out across f-123 — portfolio artifacts."``

    Falls back to a humanised tool name when the shape is unexpected
    or the tool is unknown. Never raises.
    """
    if not isinstance(args, dict):
        args = {}

    # 1. Agent-specific narration template (Phase H.8 — server-rendered
    # so the FE shows the agent's voice on the progress chip without
    # the model having to narrate in prose).
    if narration_templates and isinstance(narration_templates, dict):
        template = narration_templates.get(tool_name)
        if template and isinstance(template, str):
            try:
                rendered = _render_narration_template(template, args)
                if rendered:
                    return rendered
            # rationale: narration template render is best-effort —
            # any KeyError or formatting issue falls through to the
            # generic label
            except Exception:
                pass

    # 2. Generic per-tool registry default.
    fn = _LABEL_REGISTRY.get(tool_name)
    if fn is None:
        return _humanise_tool_name(tool_name)
    try:
        label = fn(args)
        return label or _humanise_tool_name(tool_name)
    # rationale: display labels are advisory; bad input must never crash the stream
    except Exception:
        return _humanise_tool_name(tool_name)


def _render_narration_template(template: str, args: dict[str, Any]) -> str:
    """Render an agent's narration template with available args.

    Templates use ``{key}`` placeholders. Common keys (all aliased so
    the YAML author doesn't have to know each tool's internal arg
    names):
      ``{query}``, ``{topic}``, ``{file}`` / ``{filename}``,
      ``{folder}`` / ``{folder_path}``, ``{calculation}``,
      ``{artifact_type}``, ``{specialist}``,
      ``{sub_question_excerpt}``, ``{analysis}``.

    2026-05-11 — bug fix. Previously the alias map only covered
    ``folder`` and the fallback for any unrecognised placeholder
    replaced it with ``"…"`` AND left the literal ``…`` that most
    agent templates end with — producing chip text like
    ``"Reviewing the entire investigation file across ……"`` for any
    template that used ``{folder_path}``. Fixes:

      1. Add ``folder_path`` to the alias map (so the fraud-insights /
         legal / consulting templates that use it resolve cleanly).
      2. The missing-key fallback now substitutes an EMPTY string, not
         ``"…"``, and trims trailing whitespace + dangling
         prepositions like " across " / " on " / " for ". The chip
         reads cleanly when an arg is genuinely absent rather than
         showing a double-ellipsis.
    """
    aliases = {
        "folder": args.get("folder_id") or args.get("folder")
            or args.get("folder_path") or "",
        "folder_path": args.get("folder_path") or args.get("folder")
            or args.get("folder_id") or "",
        "file": args.get("filename") or args.get("file_id")
            or args.get("file") or "",
        "filename": args.get("filename") or args.get("file_id")
            or args.get("file") or "",
        "query": args.get("query") or args.get("topic") or "",
        "topic": args.get("topic") or args.get("query") or "",
        "calculation": args.get("calculation") or args.get("expression") or "",
        "artifact_type": args.get("artifact_type")
            or args.get("type") or "artifact",
        "specialist": args.get("to_agent") or args.get("specialist") or "",
        "sub_question_excerpt": (
            (args.get("sub_question") or "")[:80]
            or (args.get("question") or "")[:80]
            or ""
        ),
        "analysis": args.get("analysis") or args.get("target_artifact_type")
            or "analysis",
    }
    # Also expose every raw arg key directly so {custom_field} works.
    merged: dict[str, Any] = {**aliases, **{
        k: v for k, v in args.items() if isinstance(k, str)
    }}
    try:
        rendered = template.format(**merged)
    except (KeyError, IndexError):
        # Missing key — strip unknown placeholders without leaving a
        # double-ellipsis artefact. Empty substitution, then collapse
        # any " across …" / " on …" / " for …" dangling preposition
        # that the empty value left behind.
        import re as _re
        rendered = _re.sub(r"\{[^{}]+\}", "", template)

    # Post-process: when a placeholder substituted to empty string,
    # the template's surrounding text can be left with a dangling
    # preposition at the END only ("…across {folder}…" with empty
    # folder → "…across …"). Strip the trailing preposition + its
    # leading whitespace, anchored at end-of-string with a word
    # boundary so we never touch prepositions that genuinely live
    # mid-sentence (the "in" inside "investigation" being the
    # bug-of-the-bug-fix that caught us once already).
    import re as _re2
    rendered = _re2.sub(r"\s+…\s*$", "", rendered)  # trailing " …" only
    rendered = _re2.sub(
        r"\s+(across|on|for|of|in|about|with|through|via|into|onto)\b\s*$",
        "",
        rendered,
        flags=_re2.IGNORECASE,
    )
    rendered = _re2.sub(r"\s{2,}", " ", rendered).strip()
    # Restore the trailing ellipsis ONLY when the original template
    # ended with one. Templates that end with "." or "!" keep their
    # own terminator — we do not impose `…` where the author chose a
    # full stop.
    template_ends_with_ellipsis = template.rstrip().endswith("…")
    if template_ends_with_ellipsis and not rendered.endswith("…"):
        rendered = rendered + "…"
    return rendered


__all__ = ["make_tool_display_label"]
