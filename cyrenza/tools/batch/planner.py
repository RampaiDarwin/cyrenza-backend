"""Phase 1: Document classification and extraction schema planning."""

from __future__ import annotations

import json
import re
from collections import Counter
from statistics import median
from typing import Any

import structlog

from cyrenza.tools.batch.models import DocumentCategory, DocumentRole, ExtractionPlan
from cyrenza.tools.batch.prompts import PLANNING_SYSTEM_PROMPT, build_planning_user_prompt

logger = structlog.get_logger(__name__)

# Filename patterns for each non-target role
_REFERENCE_PATTERNS = re.compile(
    r"(?:^|[_\-\s.])("
    r"spec(?:ification)?|template|criteria|guideline|policy|reference|"
    r"handbook|standard|requirement|rubric|scorecard|"
    r"job[_\s\-]?desc(?:ription)?|jd|brief|scope|"
    r"checklist|framework|mandate|regulation"
    r")(?:[_\-\s.]|$)",
    re.IGNORECASE,
)

_CONTEXT_PATTERNS = re.compile(
    r"(?:^|[_\-\s.])("
    r"market[_\s]?report|org[_\s]?chart|background|briefing|context|"
    r"overview|industry[_\s]?report|benchmark|baseline|"
    r"macro|economic[_\s]?data|demographic"
    r")(?:[_\-\s.]|$)",
    re.IGNORECASE,
)

_LINKING_PATTERNS = re.compile(
    r"(?:^|[_\-\s.])("
    r"amendment|addendum|side[_\s]?letter|variation|modification|"
    r"supplement|change[_\s]?order|endorsement|rider|"
    r"corrigendum|errata|annex"
    r")(?:[_\-\s.]|$)",
    re.IGNORECASE,
)


def detect_document_roles(
    manifest: list[dict[str, Any]],
) -> dict[str, list[str]]:
    """Classify files into roles using metadata heuristics."""
    if not manifest:
        return {"target": [], "reference": [], "context": [], "linking": []}

    all_ids = [m["file_id"] for m in manifest]

    # Signal 1: Filename patterns for each role
    reference_matches: set[str] = set()
    context_matches: set[str] = set()
    linking_matches: set[str] = set()

    for m in manifest:
        fname = m.get("filename", "")
        if _LINKING_PATTERNS.search(fname):
            linking_matches.add(m["file_id"])
        elif _CONTEXT_PATTERNS.search(fname):
            context_matches.add(m["file_id"])
        elif _REFERENCE_PATTERNS.search(fname):
            reference_matches.add(m["file_id"])

    # Signal 2 & 3: Size/type minority → reference (batches >= 10 only)
    size_minority: set[str] = set()
    type_minority: set[str] = set()

    if len(manifest) >= 10:
        sizes = [m.get("size_bytes", 0) for m in manifest if m.get("size_bytes", 0) > 0]
        if sizes:
            med = median(sizes)
            if med > 0:
                outliers = [
                    m["file_id"]
                    for m in manifest
                    if m.get("size_bytes", 0) > 0
                    and (m["size_bytes"] > med * 5 or m["size_bytes"] < med / 5)
                ]
                if 1 <= len(outliers) <= 5:
                    size_minority.update(outliers)

        types = [m.get("document_type", "") for m in manifest if m.get("document_type")]
        if types:
            counts = Counter(types)
            dominant_type, dominant_count = counts.most_common(1)[0]
            if dominant_count / len(types) >= 0.8:
                minority = [
                    m["file_id"]
                    for m in manifest
                    if m.get("document_type") and m["document_type"] != dominant_type
                ]
                if 1 <= len(minority) <= 5:
                    type_minority.update(minority)

    # Merge size/type minority into reference (exclude already-classified)
    already_classified = context_matches | linking_matches | reference_matches
    for fid in size_minority | type_minority:
        if fid not in already_classified:
            reference_matches.add(fid)

    # Cap reference at 5
    if len(reference_matches) > 5:
        reference_matches = set(list(reference_matches)[:5])

    # Everything else is target
    non_target = reference_matches | context_matches | linking_matches
    target_ids = [fid for fid in all_ids if fid not in non_target]

    roles = {
        "target": target_ids,
        "reference": [fid for fid in all_ids if fid in reference_matches],
        "context": [fid for fid in all_ids if fid in context_matches],
        "linking": [fid for fid in all_ids if fid in linking_matches],
    }

    for role, ids in roles.items():
        if ids and role != "target":
            names = [m.get("filename", fid) for m in manifest for fid in ids if m["file_id"] == fid]
            logger.info("role_detected", role=role, count=len(ids), filenames=names)
    return roles


def _is_homogeneous(manifest: list[dict[str, Any]], threshold: float = 0.8) -> bool:
    """True if >threshold% of files share the same document_type."""
    if len(manifest) < 5:
        return False
    types = [m.get("document_type", "") for m in manifest if m.get("document_type")]
    if not types:
        return False
    most_common = Counter(types).most_common(1)[0]
    return most_common[1] / len(types) >= threshold


async def create_extraction_plan(
    file_rows: list[Any],
    user_instruction: str,
    agent_prompt: str = "",
) -> ExtractionPlan:
    """Classify documents and create extraction schemas."""
    manifest = [
        {
            "file_id": row.id,
            "filename": row.filename,
            "document_type": row.document_type or "",
            "size_bytes": row.size_bytes or 0,
        }
        for row in file_rows
    ]
    file_ids = [m["file_id"] for m in manifest]

    roles = detect_document_roles(manifest)

    # Fast-path: homogeneous target batch + agent prompt
    target_manifest = [m for m in manifest if m["file_id"] in set(roles["target"])]
    if agent_prompt and target_manifest and _is_homogeneous(target_manifest):
        logger.info("fast_path_planning", targets=len(roles["target"]),
                     refs=len(roles["reference"]), ctx=len(roles["context"]),
                     linking=len(roles["linking"]))
        categories: list[DocumentCategory] = []
        _supporting_roles = [
            ("reference", DocumentRole.REFERENCE, "Reference Documents",
             "Criteria, specs, or templates to screen against"),
            ("context", DocumentRole.CONTEXT, "Context Documents",
             "Background documents informing interpretation"),
            ("linking", DocumentRole.LINKING, "Linking Documents",
             "Amendments or addenda modifying target documents"),
        ]
        for key, role_enum, display, desc in _supporting_roles:
            if roles[key]:
                categories.append(DocumentCategory(
                    category_id=key, display_name=display, description=desc,
                    file_ids=roles[key], extraction_schema={}, role=role_enum))
        categories.append(DocumentCategory(
            category_id="target_documents", display_name="Target Documents",
            description="Documents to extract and analyze", file_ids=roles["target"],
            extraction_schema={"title": "string", "date": "date", "summary": "string",
                               "key_findings": "list", "risk_flags": "list"},
            role=DocumentRole.TARGET))

        non_target = sum(len(roles[k]) for k in ("reference", "context", "linking"))
        summary = f"{len(roles['target'])} target documents"
        if non_target:
            summary += f", {non_target} supporting documents"
        return ExtractionPlan(categories=categories, total_documents=len(file_ids),
                              summary=summary)

    # Full-path: LLM planning for mixed/complex batches
    document_samples: list[dict[str, str]] = []
    from cyrenza.vault.reader import read_file_content
    for row in file_rows[:5]:
        try:
            content = await read_file_content(
                storage_path=row.storage_path, document_type=row.document_type,
            )
            if content:
                document_samples.append({
                    "file_id": row.id, "filename": row.filename, "sample": content[:2000],
                })
        except Exception:
            pass

    from cyrenza.llm.registry import resolve_model
    from cyrenza.llm.providers import get_provider, BlockDelta

    model = resolve_model("basic")
    provider = get_provider(model.provider)

    _system = PLANNING_SYSTEM_PROMPT
    if agent_prompt:
        _system = f"{agent_prompt}\n\n--- BATCH PLANNING TASK ---\n{PLANNING_SYSTEM_PROMPT}"

    # Build role hints from heuristic detection
    role_hints: dict[str, list[str]] = {
        r: ids for r, ids in roles.items() if ids and r != "target"
    }

    response_text = ""
    async for event in provider.stream(
        model=model,
        system_prompt=_system,
        messages=[{
            "role": "user",
            "content": build_planning_user_prompt(
                manifest, user_instruction,
                document_samples=document_samples or None,
                role_hints=role_hints or None,
            ),
        }],
        tools=None,
        temperature=0.1,
        max_tokens=4096,
    ):
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            response_text += event.text

    # Parse plan JSON
    try:
        plan_data = json.loads(response_text)
    except json.JSONDecodeError:
        logger.error("planning_invalid_json", response_len=len(response_text))
        return ExtractionPlan(
            categories=[DocumentCategory(
                category_id="documents", display_name="Documents",
                description="All uploaded documents", file_ids=file_ids,
                extraction_schema={"title": "string", "date": "date",
                                   "summary": "string", "key_findings": "list"},
            )],
            total_documents=len(file_ids),
            summary=f"{len(file_ids)} documents to process",
        )

    _role_map = {r.value: r for r in DocumentRole}
    categories = [
        DocumentCategory(
            category_id=cat.get("category_id", f"cat_{i}"),
            display_name=cat.get("display_name", "Unknown"),
            description=cat.get("description", ""),
            file_ids=cat.get("file_ids", []),
            extraction_schema=cat.get("extraction_schema", {"summary": "string"}),
            role=_role_map.get(cat.get("role", "target"), DocumentRole.TARGET),
            linked_to=cat.get("linked_to", []),
        )
        for i, cat in enumerate(plan_data.get("categories", []))
    ]

    # Ensure all file_ids are accounted for
    planned_ids = set()
    for cat in categories:
        planned_ids.update(cat.file_ids)
    uncategorized = [fid for fid in file_ids if fid not in planned_ids]

    if uncategorized:
        categories.append(DocumentCategory(
            category_id="uncategorized", display_name="Other Documents",
            description="Documents that didn't fit a specific category",
            file_ids=uncategorized,
            extraction_schema={"title": "string", "date": "date", "summary": "string"},
        ))

    return ExtractionPlan(
        categories=categories,
        total_documents=len(file_ids),
        summary=plan_data.get("summary", f"{len(file_ids)} documents in {len(categories)} categories"),
        uncategorized_file_ids=uncategorized,
    )
