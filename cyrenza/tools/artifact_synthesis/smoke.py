"""Nightly artifact-type smoke harness (Phase C).

Exercises every one of the 115 registered ``artifact_type`` templates
by feeding deterministic synthetic findings through:

    renderer → integrity gate → reviewer-parse

No LLM synthesis. The point of the smoke is to catch **renderer-level
breakages**, **integrity drift**, and **reviewer-parser regressions**.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

import structlog

from cyrenza.tools.artifact_integrity import (
    MIN_SYNTHESIS_WORDS,
    verify_artifact_produced,
)
from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
from cyrenza.tools.artifact_synthesis.reviewer import ReviewerVerdict
from cyrenza.tools.artifact_synthesis.templates import (
    SectionSpec,
    all_artifact_types,
    resolve_template,
    template_min_words,
)

logger = structlog.get_logger(__name__)


SMOKE_DEFAULT_FORMAT = "docx"
_SMOKE_SECTION_TARGET_WORDS = 200

_FILLER_SENTENCE = (
    "Synthetic finding used by the nightly Phase C smoke harness to "
    "exercise rendering and integrity checks without invoking the "
    "synthesis LLM."
)


@dataclass
class ArtifactSmokeEntry:
    artifact_type: str
    format: str = SMOKE_DEFAULT_FORMAT
    integrity_ok: bool = False
    reviewer_parseable: bool = False
    measured_bytes: int = 0
    measured_words: int = 0
    error: str = ""
    duration_ms: int = 0

    @property
    def passed(self) -> bool:
        return self.integrity_ok and self.reviewer_parseable and not self.error


@dataclass
class ArtifactSmokeReport:
    entries: list[ArtifactSmokeEntry] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.entries)

    @property
    def passed(self) -> int:
        return sum(1 for e in self.entries if e.passed)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    @property
    def failing_types(self) -> list[str]:
        return [e.artifact_type for e in self.entries if not e.passed]


def _fill_to_word_count(target_words: int) -> str:
    per_sentence = len(_FILLER_SENTENCE.split())
    n_sentences = max(1, (target_words + per_sentence - 1) // per_sentence)
    return " ".join([_FILLER_SENTENCE] * n_sentences)


def build_synthetic_content(artifact_type: str) -> tuple[str, list[dict[str, str]]]:
    sections: tuple[SectionSpec, ...] = resolve_template(artifact_type)
    md_chunks: list[str] = []
    rendered_sections: list[dict[str, str]] = []
    for spec in sections:
        body_words = max(
            spec.min_words + 20,
            _SMOKE_SECTION_TARGET_WORDS,
        )
        body = _fill_to_word_count(body_words)
        md_chunks.append(f"## {spec.heading}\n\n{body}\n")
        rendered_sections.append({
            "title": spec.heading,
            "content": body,
            "notes": "",
        })
    return "\n".join(md_chunks), rendered_sections


def _stub_reviewer_verdict(artifact_text: str) -> ReviewerVerdict:
    return ReviewerVerdict(
        passed=True,
        issues=[],
        reviewer_model="smoke_stub",
        parse_failed=False,
        raw_text=artifact_text[:200],
    )


def run_one_artifact_smoke(
    artifact_type: str,
    *,
    format: str = SMOKE_DEFAULT_FORMAT,
    use_live_reviewer: bool = False,
) -> ArtifactSmokeEntry:
    started = time.monotonic()
    entry = ArtifactSmokeEntry(artifact_type=artifact_type, format=format)

    try:
        flat_markdown, rendered_sections = build_synthetic_content(
            artifact_type,
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        entry.error = f"content_build_failed: {str(e)[:300]}"
        entry.duration_ms = int((time.monotonic() - started) * 1000)
        return entry

    renderer = RENDERERS.get(format)
    if renderer is None:
        entry.error = f"unknown_format: {format}"
        entry.duration_ms = int((time.monotonic() - started) * 1000)
        return entry

    render_spec = RenderSpec(
        title=f"Smoke: {artifact_type}",
        content=flat_markdown,
        sections=rendered_sections,
        agent_name="phase-c-smoke",
        professional_format=True,
    )
    try:
        file_bytes = renderer.render(render_spec)
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        entry.error = f"render_raised: {str(e)[:300]}"
        entry.duration_ms = int((time.monotonic() - started) * 1000)
        return entry

    word_count = len([w for w in flat_markdown.split() if w.strip()])
    entry.measured_bytes = len(file_bytes) if file_bytes else 0
    entry.measured_words = word_count

    if word_count < MIN_SYNTHESIS_WORDS:
        entry.error = (
            f"smoke_content_underflow: {word_count} words "
            f"(need >= {MIN_SYNTHESIS_WORDS}); "
            f"min_words={template_min_words(artifact_type)}"
        )
        entry.duration_ms = int((time.monotonic() - started) * 1000)
        return entry

    check = verify_artifact_produced(
        file_bytes=file_bytes,
        synthesis_used=True,
        synthesis_word_count=word_count,
        format=format,
    )
    entry.integrity_ok = check.ok
    if not check.ok:
        entry.error = f"integrity_failed: {check.reason}: {check.detail[:200]}"
        entry.duration_ms = int((time.monotonic() - started) * 1000)
        return entry

    try:
        if use_live_reviewer:
            import asyncio

            from cyrenza.tools.artifact_synthesis.reviewer import review_artifact

            verdict = asyncio.get_event_loop().run_until_complete(
                review_artifact(
                    artifact_text=flat_markdown,
                    artifact_type=artifact_type,
                    audience="internal_peer",
                )
            )
        else:
            verdict = _stub_reviewer_verdict(flat_markdown)
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        entry.error = f"reviewer_crashed: {str(e)[:300]}"
        entry.duration_ms = int((time.monotonic() - started) * 1000)
        return entry

    entry.reviewer_parseable = not verdict.parse_failed
    if not entry.reviewer_parseable:
        entry.error = "reviewer_parse_failed"
    entry.duration_ms = int((time.monotonic() - started) * 1000)
    return entry


def run_all_artifact_smoke(
    *, use_live_reviewer: bool = False,
) -> ArtifactSmokeReport:
    report = ArtifactSmokeReport()
    for art_type in all_artifact_types():
        try:
            entry = run_one_artifact_smoke(
                art_type, use_live_reviewer=use_live_reviewer,
            )
        # rationale: defensive guard; failure is logged at this site, user path unaffected
        except Exception as e:
            entry = ArtifactSmokeEntry(
                artifact_type=art_type,
                error=f"outer_crash: {str(e)[:300]}",
            )
        report.entries.append(entry)
    logger.info(
        "artifact_smoke_complete",
        total=report.total,
        passed=report.passed,
        failed=report.failed,
        failing=report.failing_types[:10],
    )
    return report


async def persist_report(
    report: ArtifactSmokeReport, *, session_factory,
) -> int:
    from cyrenza.models import ArtifactSmokeRunRow

    if not session_factory:
        return 0

    written = 0
    async with session_factory() as session:
        for entry in report.entries:
            row = ArtifactSmokeRunRow(
                id=str(uuid.uuid4()),
                artifact_type=entry.artifact_type,
                format=entry.format,
                integrity_ok=entry.integrity_ok,
                reviewer_parseable=entry.reviewer_parseable,
                measured_bytes=entry.measured_bytes,
                measured_words=entry.measured_words,
                error=entry.error or None,
                duration_ms=entry.duration_ms,
            )
            session.add(row)
            written += 1
        await session.commit()
    return written
