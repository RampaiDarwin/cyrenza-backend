"""Prompt templates for batch document processing phases."""

from __future__ import annotations

import json
from typing import Any

PLANNING_SYSTEM_PROMPT = """\
You are a document processing planner. Given a manifest of documents \
(filenames, types, sizes), classify each document into categories and \
define what fields to extract per category.

Rules:
- Assign each document one of 4 roles:
  * "target" — Documents to extract data FROM (CVs, contracts, claims, \
    reports, applications). These are the work.
  * "reference" — Criteria, standards, or templates to screen AGAINST \
    (job specs, policies, guidelines, rubrics, scorecards). NOT extracted.
  * "context" — Background documents that change how targets should be \
    interpreted (market reports, org charts, regulatory updates, benchmarks). \
    NOT extracted.
  * "linking" — Documents that modify or amend a target (amendments, addenda, \
    side letters, change orders, endorsements). Include "linked_to" with the \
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
You are a precise document data extractor. Extract structured data \
from the document according to the provided schema.

Rules:
- Extract ONLY what is explicitly stated in the document
- Use null for fields not found in the document
- For dates, use ISO 8601 format (YYYY-MM-DD)
- For currency, use numeric values without symbols
- Include a "confidence" object mapping each field to a 0.0-1.0 score
- Include a brief "summary" field (1-2 sentences)
- Include a "risk_flags" list of any concerns or anomalies
- Comply with all organizational policies below (if any)

Respond ONLY with valid JSON.
{policy_section}"""


ANALYSIS_EXTRACTION_PROMPT = """\
Apply your full analytical framework to this {category_name} document.

{reference_section}{context_section}Respond ONLY with valid JSON containing:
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

Extract these specific fields:
{schema}

Document content:
---
{content}
---"""


INSIGHT_SYNTHESIS_PROMPT = """\
You are a cross-document analyst. Analyze the batch processing results \
below and identify patterns, anomalies, and actionable recommendations.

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
) -> str:
    """Build the user prompt for agent-driven analysis extraction."""
    ref_section = ""
    if reference_content:
        ref_section = (
            f"Reference criteria (screen against this):\n"
            f"{reference_content[:20000]}\n\n"
        )

    ctx_section = ""
    if context_content:
        ctx_section = (
            f"Background context (use to inform your analysis):\n"
            f"{context_content[:15000]}\n\n"
        )

    return ANALYSIS_EXTRACTION_PROMPT.format(
        category_name=category_name,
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
