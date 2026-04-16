"""Artifact synthesis engine — the dedicated LLM pass that turns an agent's
structured findings into a deep, board-ready deliverable.

Public surface:
    synthesize_artifact(spec, ctx) → SynthesisResult

The synthesizer sits between the agent's chat response and the document
renderer. It never copy-pastes the agent's analysis; it re-generates the
document from the findings with a long-form professional prompt.
"""

from cyrenza.tools.artifact_synthesis.engine import synthesize_artifact
from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    ArtifactType,
    Audience,
    Domain,
    Findings,
    SynthesisResult,
    SynthesizedSection,
)

__all__ = [
    "synthesize_artifact",
    "ArtifactSpec",
    "ArtifactType",
    "Audience",
    "Domain",
    "Findings",
    "SynthesisResult",
    "SynthesizedSection",
]
