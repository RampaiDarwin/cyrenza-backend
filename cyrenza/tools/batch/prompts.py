"""Prompt templates for batch document processing phases."""

from __future__ import annotations

import json
from typing import Any


def strip_json_fences(text: str) -> str:
    """Strip markdown ```json ... ``` fences from LLM output."""
    raw = text.strip()
    if raw.startswith("```"):
        lines = raw.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines)
    return raw

PLANNING_SYSTEM_PROMPT = """\
You are a document processing planner. Given a manifest of documents \
(filenames, types, sizes), classify each document into categories and \
define what fields to extract per category.

Rules:
- Assign each document one of 4 roles:
  * "target" — CRE documents to extract data FROM (rent rolls, leases, \
    operating statements, appraisals, offering memoranda). These are the work.
  * "reference" — Criteria, standards, or templates to screen AGAINST \
    (investment criteria, credit policy, underwriting guidance, approval \
    templates). NOT extracted.
  * "context" — Background documents that change how targets should be \
    interpreted (market reports, property histories, zoning materials, \
    benchmarks). \
    NOT extracted.
  * "linking" — Documents that modify or amend a target (amendments, addenda, \
    side letters, change orders, estoppels). Include "linked_to" with the \
    file_ids they modify. NOT extracted standalone.
- Group similar target documents together
- Define extraction fields specific to each target category
- Field types: string, number, date, currency, boolean, list
- Keep schemas focused: 5-15 fields per category
- Non-target categories should have empty extraction_schema

Respond ONLY with valid JSON matching this structure:
{
  "categories": [
    {
      "category_id": "short_snake_case_id",
      "display_name": "Human Readable Name",
      "description": "What these documents are",
      "role": "target|reference|context|linking",
      "file_ids": ["file-1", "file-2"],
      "linked_to": [],
      "extraction_schema": {
        "field_name": "string|number|date|currency|boolean|list"
      }
    }
  ],
  "uncategorized_file_ids": [],
  "total_documents": 0,
  "summary": "Brief summary of the document set"
}"""


EXTRACTION_SYSTEM_PROMPT = """\
You are a precise commercial-real-estate document data extractor. Extract \
structured data from the document according to the provided schema.

Rules:
- Extract ONLY what is explicitly stated in the document
- Use null for fields not found in the document
- For dates, use ISO 8601 format (YYYY-MM-DD)
- For currency, use numeric values without symbols
- Include a "confidence" object mapping each field to a 0.0-1.0 score
- Include a brief "summary" field (1-2 sentences)
- Include a "risk_flags" list of any concerns or anomalies

Respond ONLY with valid JSON."""


# Prompt order: task, schema, required JSON shape, prior patterns,
# reference, context, content. Prior patterns sit between shape and
# reference because they're retrospective context (what the firm has
# seen before) that should tune interpretation but not override the
# hard reference criteria.
ANALYSIS_EXTRACTION_PROMPT = """\
Apply your full analytical framework to this {category_name} document.

Extract these specific fields:
{schema}

Respond ONLY with valid JSON containing:
{{
  "extracted_fields": {{ ... }},
  "analysis": "Your complete domain analysis per your professional framework",
  "risk_assessment": {{
    "severity": "critical|high|medium|low",
    "flags": ["specific concern 1", "specific concern 2"]
  }},
  "confidence": {{ "field_name": 0.0-1.0 }},
  "summary": "2-3 sentence executive summary"
}}

{prior_patterns_section}{reference_section}{context_section}Document content:
---
{content}
---"""


INSIGHT_SYNTHESIS_PROMPT = """\
You are a commercial-real-estate cross-document analyst. Analyze the batch \
processing results below and identify patterns, anomalies, and actionable \
recommendations.

Respond ONLY with valid JSON:
{{
  "patterns": ["pattern 1", "pattern 2"],
  "anomalies": ["anomaly 1", "anomaly 2"],
  "recommendations": ["recommendation 1", "recommendation 2"]
}}

Keep each item to 1-2 sentences. Focus on what is actionable.
{agent_context}"""


def build_planning_user_prompt(
    manifest: list[dict[str, Any]],
    user_instruction: str,
    document_samples: list[dict[str, str]] | None = None,
    role_hints: dict[str, list[str]] | None = None,
) -> str:
    """Build the user prompt for the planning phase."""
    manifest_text = "\n".join(
        f"- {m['filename']} ({m.get('document_type', 'unknown')}, "
        f"{m.get('size_bytes', 0):,} bytes) [id: {m['file_id']}]"
        for m in manifest
    )
    prompt = (
        f"User's request: {user_instruction}\n\n"
        f"Document manifest ({len(manifest)} files):\n{manifest_text}"
    )

    if role_hints:
        hints = []
        for role, fids in role_hints.items():
            if fids:
                names = [
                    m["filename"] for m in manifest if m["file_id"] in set(fids)
                ]
                hints.append(f"  {role}: {', '.join(names)}")
        if hints:
            prompt += (
                "\n\nPre-detected document roles (confirm or adjust):\n"
                + "\n".join(hints)
            )

    if document_samples:
        samples_text = "\n\nSample document content (for classification):\n"
        for i, sample in enumerate(document_samples, 1):
            samples_text += (
                f"\n[Sample {i}: {sample['filename']}]\n{sample['sample'][:1500]}\n"
            )
        prompt += samples_text

    return prompt


def build_analysis_extraction_prompt(
    content: str,
    schema: dict[str, str],
    category_name: str,
    reference_content: str = "",
    context_content: str = "",
    prior_patterns: str = "",
) -> str:
    """Build the user prompt for agent-driven analysis extraction.

    Reference / context content caps are enforced by the caller (extractor.py
    load limits) — this function trusts whatever is handed in so there is
    one documented budget per role, not two layered caps.

    ``prior_patterns`` (Tier D1 #14) is a newline-joined block of prior-
    batch summaries retrieved from firm-knowledge RAG. Prepended with a
    cue so the model treats them as retrospective context, not new
    evidence.
    """
    prior_section = ""
    if prior_patterns:
        prior_section = (
            "Prior firm patterns (retrieved from past batches, "
            "advisory only — do not cite as evidence):\n"
            f"{prior_patterns}\n\n"
        )

    ref_section = ""
    if reference_content:
        ref_section = (
            f"Reference criteria (screen against this):\n"
            f"{reference_content}\n\n"
        )

    ctx_section = ""
    if context_content:
        ctx_section = (
            f"Background context (use to inform your analysis):\n"
            f"{context_content}\n\n"
        )

    return ANALYSIS_EXTRACTION_PROMPT.format(
        category_name=category_name,
        prior_patterns_section=prior_section,
        reference_section=ref_section,
        context_section=ctx_section,
        schema=json.dumps(schema, indent=2),
        content=content[:40000],
    )


def build_extraction_user_prompt(
    document_content: str,
    schema: dict[str, str],
    category_name: str,
) -> str:
    """Build the user prompt for field-only extraction (no agent context)."""
    schema_text = json.dumps(schema, indent=2)
    content = document_content[:40000]
    return (
        f"Document category: {category_name}\n\n"
        f"Extract these fields:\n{schema_text}\n\n"
        f"Document content:\n---\n{content}\n---"
    )


def build_insight_prompt(
    statistical_highlights: str,
    comparison_highlights: str,
    sample_data: str,
    agent_prompt: str = "",
) -> tuple[str, str]:
    """Build the user prompt for cross-document insight synthesis."""
    agent_context = ""
    if agent_prompt:
        agent_context = (
            f"\nApply the following domain expertise in your analysis:\n"
            f"{agent_prompt[:3000]}"
        )

    system = INSIGHT_SYNTHESIS_PROMPT.format(agent_context=agent_context)
    user = (
        f"Batch analysis results:\n\n"
        f"Statistical summary:\n{statistical_highlights[:4000]}\n\n"
        f"Comparison highlights:\n{comparison_highlights[:3000]}\n\n"
        f"Sample extracted data:\n{sample_data[:5000]}"
    )
    return system, user
