"""Phase H.6 — parse follow-on intents from an assistant response.

Two structured markers the agent can emit at the end of a visible
response:

  * ``[PLAN:multi_stage:N]``    — declare an N-stage delivery plan.
                                  Stages 2..N queue for async delivery
                                  as threaded follow-ons.
  * ``[INCOMPLETE: ... ]``      — the agent recognized mid-response
                                  that it's missing data; commit to
                                  deliver a follow-on once the data
                                  arrives.

Both markers result in zero-or-more :class:`AsyncWorkQueueRow` items
being written by the finalizer. The sub-task runner consumes
``trigger_kind in {"multi_stage_followup", "incomplete_followup",
"re_evaluate"}`` and produces a follow-on assistant ``MessageRow`` in
the same conversation, with ``parent_message_id`` set to the original
response.

The marker text itself is stripped from the visible response before
persistence — the user sees the prose, not the structured directive.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


# The regex anchors so a literal description containing the keyword
# inside fenced code can't false-positive.
_PLAN_BLOCK_RE = re.compile(
    r"\[PLAN:multi_stage:(\d+)\](.*?)\[/PLAN\]",
    re.DOTALL,
)
_INCOMPLETE_BLOCK_RE = re.compile(
    r"\[INCOMPLETE:(.*?)\]",
    re.DOTALL,
)
_PLAN_STAGE_LINE_RE = re.compile(
    r"^\s*Stage\s+(\d+)\s*\(([^)]+)\)\s*:\s*(.*)$",
    re.MULTILINE,
)
# 2026-05-11 — `_AUDIENCE_VARIANT_RE` removed along with the
# audience-variants feature (CLAUDE.md principle #1).


@dataclass
class PlanStage:
    """One stage of a declared multi-stage plan."""

    stage_index: int          # 1-based (matches MessageRow.stage_index)
    eta_label: str            # raw "now" / "~30min" / "~2h" — for FE display
    eta_seconds: int | None   # parsed seconds (None for "now" / unparseable)
    description: str

    def to_payload(self) -> dict[str, Any]:
        return {
            "stage_index": self.stage_index,
            "eta_label": self.eta_label,
            "eta_seconds": self.eta_seconds,
            "stage_description": self.description,
        }


@dataclass
class IncompleteIntent:
    """One declared incomplete-followup commitment."""

    waiting_on: str           # e.g. "connector:clio:court_filings"
    eta_seconds: int | None
    promised_delivery: str

    def to_payload(self) -> dict[str, Any]:
        return {
            "waiting_on": self.waiting_on,
            "eta_seconds": self.eta_seconds,
            "promised_delivery": self.promised_delivery,
        }


@dataclass
class FollowupIntents:
    """Parsed follow-on directives from one assistant response.

    ``cleaned_text`` is the response with the marker blocks stripped.
    Pre-finalization stores ``cleaned_text`` as the visible content;
    the structured ``plan_stages`` + ``incomplete_intents`` get queued
    on the async-work table.

    2026-05-11 — ``audience_variants`` removed along with the
    feature itself (CLAUDE.md principle #1: no dormant plumbing).
    """

    cleaned_text: str
    plan_stages: list[PlanStage] = field(default_factory=list)
    incomplete_intents: list[IncompleteIntent] = field(default_factory=list)

    @property
    def has_followups(self) -> bool:
        return bool(self.plan_stages) or bool(self.incomplete_intents)


def parse_followup_intents(assistant_text: str) -> FollowupIntents:
    """Extract structured follow-up directives from an assistant
    response. Pure function — no I/O. Returns a :class:`FollowupIntents`
    with the cleaned text + parsed entries; on no markers, returns
    ``cleaned_text == assistant_text`` and empty lists."""
    cleaned = assistant_text or ""
    plan_stages: list[PlanStage] = []
    incomplete: list[IncompleteIntent] = []

    # PLAN block — at most one per response. The first match wins; if
    # the agent emits two, the second is treated as malformed and left
    # in the visible text so a reviewer can see it.
    plan_match = _PLAN_BLOCK_RE.search(cleaned)
    if plan_match:
        try:
            declared_n = int(plan_match.group(1))
        except ValueError:
            declared_n = 0
        body = plan_match.group(2) or ""
        for line_match in _PLAN_STAGE_LINE_RE.finditer(body):
            try:
                idx = int(line_match.group(1))
            except ValueError:
                continue
            eta_label = line_match.group(2).strip()
            description = line_match.group(3).strip()
            plan_stages.append(PlanStage(
                stage_index=idx,
                eta_label=eta_label,
                eta_seconds=_parse_eta_to_seconds(eta_label),
                description=description,
            ))
        # Dedup on stage_index; stable order by index.
        seen: set[int] = set()
        deduped: list[PlanStage] = []
        for s in sorted(plan_stages, key=lambda p: p.stage_index):
            if s.stage_index in seen:
                continue
            seen.add(s.stage_index)
            deduped.append(s)
        plan_stages = deduped
        # Drop the marker block from visible text.
        cleaned = (
            cleaned[: plan_match.start()] + cleaned[plan_match.end():]
        )

    # INCOMPLETE blocks — zero or more.
    for inc_match in list(_INCOMPLETE_BLOCK_RE.finditer(cleaned)):
        body = inc_match.group(1) or ""
        # Body shape: `key: value` lines, one per line.
        kv: dict[str, str] = {}
        for line in body.split("\n"):
            if ":" not in line:
                continue
            key, _, value = line.partition(":")
            key = key.strip().lower()
            value = value.strip().strip('"')
            if key:
                kv[key] = value
        waiting_on = kv.get("waiting_on") or kv.get("waiting on") or ""
        if not waiting_on:
            continue
        eta_minutes_raw = (
            kv.get("eta_minutes")
            or kv.get("eta minutes")
            or kv.get("eta")
            or ""
        )
        eta_seconds = _parse_eta_to_seconds(eta_minutes_raw)
        promised = (
            kv.get("promised_delivery")
            or kv.get("promised delivery")
            or kv.get("promise")
            or ""
        )
        incomplete.append(IncompleteIntent(
            waiting_on=waiting_on,
            eta_seconds=eta_seconds,
            promised_delivery=promised,
        ))
    if incomplete:
        cleaned = _INCOMPLETE_BLOCK_RE.sub("", cleaned)

    cleaned = cleaned.strip()
    return FollowupIntents(
        cleaned_text=cleaned,
        plan_stages=plan_stages,
        incomplete_intents=incomplete,
    )


# =============================================================================
# Helpers
# =============================================================================


_TIME_UNIT_TO_SECONDS = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
    "d": 86400, "day": 86400, "days": 86400,
}


def _parse_eta_to_seconds(raw: str) -> int | None:
    """Parse an ETA label into seconds. Accepts: ``"now"`` (None — no
    delay), ``"30"`` (assumed minutes for back-compat with the
    INCOMPLETE marker's ``eta_minutes`` key), ``"~30min"``, ``"2h"``,
    ``"~2 hours"``, ``"45 minutes"``. Returns None on unparseable
    inputs."""
    text = (raw or "").strip().lower().lstrip("~").strip()
    if not text or text == "now":
        return 0  # Stage 1 / immediate; no async delay needed.
    # Pure integer = minutes (back-compat with eta_minutes shape).
    if text.isdigit():
        return int(text) * 60
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([a-z]+)$", text)
    if not m:
        return None
    try:
        value = float(m.group(1))
    except ValueError:
        return None
    unit = m.group(2)
    factor = _TIME_UNIT_TO_SECONDS.get(unit)
    if factor is None:
        return None
    return int(value * factor)


__all__ = [
    "FollowupIntents",
    "IncompleteIntent",
    "PlanStage",
    "parse_followup_intents",
]
