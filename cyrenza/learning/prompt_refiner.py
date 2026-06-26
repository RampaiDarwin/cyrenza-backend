"""PR8 — extracted prompt-refiner module.

CLAUDE.md described ``learning/prompt_refiner.py`` as the
"cluster → prompt-override candidate" component, but the audit found
the logic was inlined in ``learning/refinement.py``. PR8 splits the
two so refinement.py orchestrates the loop and prompt_refiner.py
owns the per-cluster work — easier to test in isolation, easier to
swap the LLM call when the model tier changes.

Public surface:

* :data:`REFINER_SYSTEM_PROMPT`  — the Haiku system prompt.
* :func:`llm_refine_cluster`     — single non-streaming Haiku call;
  returns the directive text or the sentinel ``"NO OVERRIDE"``.
* :func:`cluster_to_candidate`   — given a parent cluster + a
  similarity-bound sub-cluster, returns a :class:`RefinementCandidate`
  or None when the cluster doesn't support a confident directive.

Stable wire shape: ``RefinementCandidate`` lives in refinement.py
(it is the persistence shape) — prompt_refiner imports it.
"""

from __future__ import annotations

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


REFINER_SYSTEM_PROMPT = (
    "You turn a sample of user-edited professional outputs into ONE concise "
    "directive that, when added to an agent's system prompt, would make "
    "future outputs match the edit pattern.\n\n"
    "Rules:\n"
    "- ONE sentence, imperative mood. Max 40 words.\n"
    "- No references to this prompt, the user's name, or past conversations.\n"
    "- No URLs, no base64, no code blocks.\n"
    "- If the pattern is ambiguous or trivial, reply exactly: NO OVERRIDE.\n\n"
    "Return the directive text directly — no markdown, no preamble."
)


async def llm_refine_cluster(samples: list[str], *, edit_type: str) -> str:
    """Single non-streaming Haiku call. Returns raw directive text or
    the string ``"NO OVERRIDE"`` when the samples don't support a
    confident directive.

    Best-effort: provider failure returns ``"NO OVERRIDE"`` so the
    cluster is skipped quietly rather than halting the tenant sweep.
    """
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import (
        BACKGROUND_MODEL,
        get_model,
        live_equivalent_model,
    )

    # Redirect the billing-dead model id to the live equivalent so a direct
    # provider.stream() call never hits a dead provider (the all-Bedrock
    # config maps the OpenAI BACKGROUND_MODEL to Claude on Bedrock).
    # stream_with_fallback does this for the main loop.
    model = live_equivalent_model(get_model(BACKGROUND_MODEL))
    provider = get_provider(model.provider)
    user = (
        f"Edit type: {edit_type}. Samples of the edited outputs "
        f"(user-produced text that replaced the agent's draft):\n\n"
        + "\n\n---\n\n".join(s[:1500] for s in samples[:5])
    )
    parts: list[str] = []
    try:
        async for event in provider.stream(
            model=model, system_prompt=REFINER_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user}],
            tools=None, temperature=0.1, max_tokens=200,
        ):
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                parts.append(event.text)
    # rationale: refinement pipeline best-effort; per-tenant failure must not halt the sweep
    except Exception as e:
        logger.warning("refiner_llm_failed", error=str(e)[:200])
        return "NO OVERRIDE"
    return "".join(parts).strip() or "NO OVERRIDE"


async def cluster_to_candidate(
    *,
    cluster,
    sub_indexes: list[int],
    tenant_id: str,
    db: AsyncSession,
):
    """Convert one similarity-bound sub-cluster into a
    :class:`RefinementCandidate` (or None when the cluster doesn't
    yield a confident, validation-passing directive).

    Pure orchestration over four existing helpers:
      1. :func:`llm_refine_cluster` for the directive text.
      2. :func:`cyrenza.learning.refinement.confidence_from_count` for
         the confidence score.
      3. :func:`cyrenza.learning.validators.validate_override_candidate`
         for the schema/quality gate.
      4. :func:`cyrenza.learning.refinement._load_workflow_agent_pattern`
         to resolve the agent_id_pattern this candidate binds to.
    """
    from cyrenza.learning.refinement import (
        RefinementCandidate,
        _cluster_hash,
        _load_workflow_agent_pattern,
        confidence_from_count,
    )
    from cyrenza.learning.validators import validate_override_candidate

    if len(sub_indexes) < 2:
        return None
    sub_samples = [cluster.sample_edited_messages[i] for i in sub_indexes]
    override_text = await llm_refine_cluster(
        sub_samples, edit_type=cluster.edit_type,
    )
    if override_text == "NO OVERRIDE":
        return None
    pattern = (
        f"edit_type={cluster.edit_type} supporting={len(sub_indexes)} "
        f"(workflow {cluster.workflow_id})"
    )
    confidence = confidence_from_count(len(sub_indexes))
    verdict = validate_override_candidate(
        pattern=pattern,
        override_text=override_text,
        confidence=confidence,
    )
    if not verdict.ok:
        logger.info(
            "refinement_candidate_rejected",
            tenant_id=tenant_id, reason=verdict.reason,
        )
        return None
    agent_pattern = await _load_workflow_agent_pattern(
        tenant_id, cluster.workflow_id, db,
    )
    cluster_hash = _cluster_hash(
        cluster.workflow_id, cluster.edit_type, sub_indexes,
    )
    return RefinementCandidate(
        cluster_id=cluster_hash,
        tenant_id=tenant_id,
        workflow_id=cluster.workflow_id,
        agent_id_pattern=agent_pattern,
        pattern=pattern,
        override_text=override_text,
        confidence=confidence,
        supporting_edit_count=len(sub_indexes),
    )


__all__ = [
    "REFINER_SYSTEM_PROMPT",
    "cluster_to_candidate",
    "llm_refine_cluster",
]
