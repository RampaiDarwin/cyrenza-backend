"""Surgery on the agent's visible response — live + post-stream.

We tell the model not to do certain things (Phase H.8: don't narrate
tool calls in prose; don't echo tool input as JSON code blocks; don't
write duplicate `Flags:` lines; don't open with stock continuity
phrases; don't narrate tool failures as chat prose). The Anthropic-tier
models mostly listen. The GPT-5.4 fallback path mostly does not.
Even Opus slips occasionally on the Flags-rewrite pattern.

Two surfaces:

* **Live-stream guard** — :class:`LiveTextGuard`. Runs at the per-chunk
  SSE-emit site in ``stream.py``. Buffers text from the first
  ``Flags:`` line onward server-side; at block close, dedupes against
  the FIRST occurrence and emits the cleaned tail. The FE never sees
  the duplicate hit the wire.

* **Post-stream surgery** — :func:`apply_visible_surgery`. The
  safety net for everything the live guard didn't catch — runs on
  ``accumulated_text`` before persistence, fixes inline-JSON fences,
  tool-narration preambles, residual Flags duplicates, continuity
  openers, and tool-failure narration prose.

Both layers keep the FIRST ``Flags:`` line (not the last). Live-stream
already showed the first; persist must match what the FE saw, or
conversation-reload would render a different message than the user
just watched stream.

Surgeries in :func:`apply_visible_surgery`, applied in order:

  1. **Inline-JSON tool-args strip** — fenced code blocks containing
     ``"file_id"`` / ``"folder_id"`` / ``"max_rows"`` / ``"top_k"``
     / ``"min_score"`` keys are the model echoing its own tool args
     back into prose. Strip the entire fence.

  2. **Tool-narration preamble strip** — short paragraphs that read
     "Reviewing the folder…", "Retrieving the file…", "Let me check
     the firm…" etc. These duplicate the chip. Strip the line.

  3. **Tool-failure narration strip** — lines that read "The DOCX
     failed because…", "The artifact tool rejected it…", "The
     export call was made without…" — narrating a tool failure
     to the user as chat prose. Tool failures belong on the chip
     channel; chat shouldn't recap them.

  4. **Duplicate Flags collapse** — when two or more "Flags:" lines
     appear in the same response, keep ONLY THE FIRST (matches the
     live-stream guard; the rewrite of the same flags in a different
     format is dropped).

  5. **Continuity preamble strip** — opens like "Picking up from
     where we left off,", "Continuing from last time,", "As we
     discussed earlier," at the very start of the response.

Every surgery is reported on a returned :class:`SurgeryReport` so
the caller can log a structured violation event (used to track which
model + agent combos are failing discipline).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# =============================================================================
# Pattern compilation
# =============================================================================

# Fenced code blocks (```...``` or ```lang...```) containing any of the
# tool-arg keys we never want surfaced to the user. Matches the entire
# fence + content + closing fence. Multi-line.
_INLINE_TOOL_ARGS_FENCE_RE = re.compile(
    r"```(?:json|JSON|jsonc)?\s*\n?"
    r"[^`]*?"
    r"\"(?:file_id|folder_id|max_rows|top_k|min_score|workspace_id|"
    r"tenant_id|conversation_id|stream_id|agent_id|message_id|"
    r"chunk_id|document_id)\"\s*:"
    r"[^`]*?"
    r"```",
    re.DOTALL,
)

# Tool-narration preambles. Each pattern matches a SHORT paragraph
# (max ~250 chars) starting at a paragraph boundary that reads as
# the agent describing what it's about to do.
_NARRATION_VERB = (
    r"(?:"
    r"search(?:ing)?|"
    r"check(?:ing)?|"
    r"look(?:ing)?(?:\s+at|\s+up|\s+into|\s+through)?|"
    r"review(?:ing)?|"
    r"retriev(?:e|ing)|"
    r"pull(?:ing)?|"
    r"fetch(?:ing)?|"
    r"read(?:ing)?|"
    r"locat(?:e|ing)|"
    r"inventory(?:ing)?|"
    r"invent(?:o|or)y(?:ing)?|"
    r"query(?:ing)?|"
    r"run(?:ning)?|"
    r"consult(?:ing)?|"
    r"verif(?:y|ying)|"
    r"analy[sz](?:e|ing)|"
    r"extract(?:ing)?"
    r")"
)
_NARRATION_SUBJECT = (
    # Optional "the/a/this" + up to a few adjectives + one of the
    # narration subject nouns. Allows phrasings like "the entire
    # investigation file" or "the claim file 02_5_Year_..." while
    # still requiring a known noun anchor (we don't want to strip
    # arbitrary lines that happen to start with a verb).
    r"(?:the|a|this|that|our)?\s*"
    r"(?:[a-z][a-z'\-]{0,15}\s+){0,3}?"
    r"(?:vault|folder|files?|claim\s+files?|filing|firm|firm's|firm['']s|"
    r"deal(?:\s+file)?|property|library|diligence|"
    r"prior\s+work|history|knowledge\s+base|corpus|specialist|"
    r"consultation|documents?|materials|comps?|comparables?|"
    r"transcripts?|policies|policy|memo|memos|chunks?|notes?)"
)
_NARRATION_LINE_RE = re.compile(
    r"^[\s>]*(?:Let me\s+|I[' ]?ll\s+|I[' ]?m going to\s+|I[' ]?m about to\s+|"
    r"Going to\s+|We[' ]?ll\s+|We will\s+|Let[' ]s\s+)?"
    rf"{_NARRATION_VERB}\s+{_NARRATION_SUBJECT}[^\n]{{0,300}}[…\.\s]*$",
    re.IGNORECASE | re.MULTILINE,
)

# 2026-05-11 — tool-status announcement pattern.
# Catches lines that announce in-progress tool work where the
# original ``_NARRATION_LINE_RE`` misses because the SUBJECT doesn't
# match the fixed noun list (e.g. "Locating capital structure + cash
# flow + indenture + creditor materials…" — the `+` separators break
# the subject's word-traversal regex).
#
# The signal here is much simpler: line starts with a tool-action
# verb (Locating, Searching, Pulling, Fetching, …) AND ends with an
# ellipsis (… or ...). That combination is unambiguously tool-status
# narration — there is no legitimate model response that begins with
# "Locating … " trailing into ellipsis. Tool-use status belongs in
# the tool_use SSE event (rendered as a tool card), never as prose.
#
# Verb list mirrors `_NARRATION_VERB` minus the verbs that often
# appear at the start of legitimate sentences ("Reviewing the
# document, I noted…" — past-participle / gerund as a clause opener).
# Conservative: only strips when both the verb AND the ellipsis are
# present.
_TOOL_STATUS_NARRATION_RE = re.compile(
    r"^[\s>]*"
    r"(?:Locating|Searching(?:\s+for)?|Pulling|Fetching|Querying|"
    r"Retrieving|Loading|Looking\s+(?:at|up|into|through|for)|"
    r"Checking(?:\s+for)?|Scanning|Inspecting|Gathering|Collecting|"
    r"Identifying|Mapping(?:\s+out)?|Inventorying|Inventoring|"
    r"Compiling|Surveying)"
    r"\s+[^\n]{0,500}"
    r"(?:…|\.{3})\s*$",
    re.IGNORECASE | re.MULTILINE,
)

# Lightweight prefix check — does this look like the START of a
# tool-status announcement? Used by :class:`LiveTextGuard` to decide
# whether to engage line-buffering for the first chunk(s) of a
# response. Cheaper than running the full ``_TOOL_STATUS_NARRATION_RE``
# on every char; the full regex still runs once the line completes.
_TOOL_STATUS_PREFIX_RE = re.compile(
    r"^[\s>]*"
    r"(?:Locating|Searching|Pulling|Fetching|Querying|Retrieving|"
    r"Loading|Looking|Checking|Scanning|Inspecting|Gathering|"
    r"Collecting|Identifying|Mapping|Inventorying|Inventoring|"
    r"Compiling|Surveying)",
    re.IGNORECASE,
)

# Initial letters of every tool-status verb. Used by
# :class:`LiveTextGuard` as a constant-time check on the FIRST
# non-whitespace char of an incoming chunk — anything outside this
# set cannot be a tool-status announcement and skips the line
# filter entirely. Derived from the verb list in
# :data:`_TOOL_STATUS_NARRATION_RE`.
_TOOL_STATUS_VERB_INITIALS = frozenset("LSPFQRCIMG")

# Continuity preambles at the very start of the response.
_CONTINUITY_OPENER_RE = re.compile(
    r"\A\s*(?:"
    r"Picking up\b[^.\n]{0,200}[.!]\s*|"
    r"Continuing\s+from\b[^.\n]{0,200}[.!]\s*|"
    r"As\s+(?:we|I)\s+(?:discussed|noted|mentioned)\s+(?:earlier|previously|last\s+time)\b[^.\n]{0,200}[.!]\s*|"
    r"Where\s+we\s+left\s+(?:off|this)\b[^.\n]{0,200}[.!]\s*"
    r")",
    re.IGNORECASE,
)

# Flags line — used to dedupe duplicates. Matches anywhere in the
# text; we collect all matches and decide what to do.
_FLAGS_LINE_RE = re.compile(
    r"^[\s>]*Flags\s*:[^\n]*$",
    re.IGNORECASE | re.MULTILINE,
)

# Flags-line marker for streaming detection. Matches "\nFlags:" or a
# Flags-at-start-of-text. Used by :class:`LiveTextGuard` to find the
# first "Flags:" line as text streams in.
_FLAGS_AT_LINE_START_RE = re.compile(
    r"(?:^|\n)[\s>]*Flags\s*:",
    re.IGNORECASE,
)

# Partial-tail Flags pattern. Matches when the END of a streaming
# buffer LOOKS LIKE the start of a future ``Flags:`` line — e.g.
# the chunk ended at ``"\n\nFla"`` and the next chunk will deliver
# ``"gs: ..."``. The guard holds these tails server-side until the
# next chunk arrives so the full Flags-line match can be detected.
# Without this, a Flags-pattern split across token boundaries would
# slip past the live guard and only get caught by the (too-late)
# post-stream surgery.
_FLAGS_PARTIAL_TAIL_RE = re.compile(
    r"(?:^|\n)[\s>]*F(?:l(?:a(?:g(?:s\s*:?)?)?)?)?$",
    re.IGNORECASE,
)

# Tool-failure prose narration. Lines that read as the agent
# explaining a tool failure or payload error in chat — these belong
# on the chip channel, not in the visible response. Patterns target
# the specific failure-narration verb + object structures that show
# up in production (e.g. "The DOCX failed because…", "The artifact
# tool rejected it as empty…", "The export call was made without…").
_TOOL_FAILURE_NARRATION_RE = re.compile(
    r"^[\s>]*"
    r"(?:"
    # "The {artifact_type|DOCX|PDF|export|artifact|tool} failed because…"
    r"The\s+(?:DOCX|PDF|XLSX|PPTX|artifact|export|tool|generation|"
    r"call|attempt|previous|prior)\s+"
    r"(?:failed|rejected|errored|crashed|returned\s+an?\s+error|"
    r"was\s+rejected|did\s+not|wasn['']?t|was\s+not)"
    r"|"
    # "The {tool} rejected it as…"
    r"The\s+(?:artifact\s+)?(?:tool|engine|synthesi[sz]er|renderer)\s+"
    r"rejected\s+(?:it|that|this)\s+as"
    r"|"
    # "I attempted the {generation|export|render|tool}…, but…"
    r"I\s+attempted\s+the\s+(?:generation|export|render(?:ing)?|"
    r"tool\s+call|artifact)(?:\s+step)?(?:\s*,)?\s+but"
    r"|"
    # "the {tool} call was made without…"
    r"(?:The\s+)?(?:export\s+call|tool\s+call|production\s+call|"
    r"artifact\s+(?:call|request|payload))\s+"
    r"(?:was\s+made\s+without|did\s+not\s+include|lacked|"
    r"failed\s+to\s+pass)"
    r"|"
    # "the most likely reason {is|was} {that|because}…"
    r"(?:The\s+)?most\s+likely\s+reason\s+(?:is|was)\s+"
    r"(?:that|because)"
    r"|"
    # "I am ready to do that, but I need to…" — permission-seeking
    # preamble when the agent should just retry the tool
    r"I\s+(?:am|['']?m)\s+ready\s+to\s+(?:do\s+that|retry|regenerate|"
    r"proceed)[,;]?\s+but\s+I\s+need\s+to"
    r")"
    r"[^\n]{0,400}$",
    re.IGNORECASE | re.MULTILINE,
)


# =============================================================================
# Report shape
# =============================================================================


@dataclass
class SurgeryReport:
    """Returned by :func:`apply_visible_surgery`. The caller logs
    a single structured event per turn covering all surgeries.
    """

    inline_args_fences_stripped: int = 0
    narration_lines_stripped: int = 0
    continuity_opener_stripped: bool = False
    duplicate_flags_collapsed: int = 0
    tool_failure_narration_stripped: int = 0
    matched_narration_excerpts: list[str] = field(default_factory=list)
    matched_tool_failure_excerpts: list[str] = field(default_factory=list)

    @property
    def any_surgery_applied(self) -> bool:
        return (
            self.inline_args_fences_stripped > 0
            or self.narration_lines_stripped > 0
            or self.continuity_opener_stripped
            or self.duplicate_flags_collapsed > 0
            or self.tool_failure_narration_stripped > 0
        )


# =============================================================================
# Main entry
# =============================================================================


def apply_visible_surgery(text: str) -> tuple[str, SurgeryReport]:
    """Clean known violation patterns from the assistant's visible
    response. Idempotent on already-clean text.

    Returns ``(cleaned_text, report)``. The caller is responsible for
    logging the report when ``any_surgery_applied`` is True.
    """
    report = SurgeryReport()
    if not text:
        return text, report

    cleaned = text

    # 1. Strip inline tool-arg JSON fences.
    def _strip_args_fence(m: re.Match[str]) -> str:
        report.inline_args_fences_stripped += 1
        return ""

    cleaned = _INLINE_TOOL_ARGS_FENCE_RE.sub(_strip_args_fence, cleaned)

    # 2. Strip tool-narration preamble lines. Apply per-line so we
    # don't accidentally remove a useful sentence that happens to
    # start with a narration verb mid-paragraph.
    new_lines: list[str] = []
    for line in cleaned.split("\n"):
        stripped_line = line.strip()
        if _NARRATION_LINE_RE.match(stripped_line):
            report.narration_lines_stripped += 1
            report.matched_narration_excerpts.append(stripped_line[:120])
            continue
        # 2026-05-11 — tool-status announcement (verb + ellipsis).
        # Catches the "Locating X + Y + Z…" pattern the strict
        # NARRATION_LINE_RE misses on free-form list subjects.
        if _TOOL_STATUS_NARRATION_RE.match(stripped_line):
            report.narration_lines_stripped += 1
            report.matched_narration_excerpts.append(stripped_line[:120])
            continue
        if _TOOL_FAILURE_NARRATION_RE.match(stripped_line):
            report.tool_failure_narration_stripped += 1
            report.matched_tool_failure_excerpts.append(stripped_line[:160])
            continue
        new_lines.append(line)
    cleaned = "\n".join(new_lines)

    # 3. Strip continuity opener (anchored at start of text only).
    m = _CONTINUITY_OPENER_RE.match(cleaned)
    if m:
        report.continuity_opener_stripped = True
        cleaned = cleaned[m.end():]

    # 4. Dedupe Flags lines — keep ONLY THE FIRST occurrence.
    # The live-stream guard (:class:`LiveTextGuard`) already enforces
    # first-wins on the SSE wire; surgery here keeps the persisted
    # text identical to what the FE rendered live, so conversation
    # reload doesn't show a different message than the user just
    # watched stream.
    flag_matches = list(_FLAGS_LINE_RE.finditer(cleaned))
    if len(flag_matches) > 1:
        report.duplicate_flags_collapsed = len(flag_matches) - 1
        keep_match = flag_matches[0]
        out_parts: list[str] = []
        cursor = 0
        for fm in flag_matches:
            if fm is keep_match:
                continue
            out_parts.append(cleaned[cursor:fm.start()])
            cursor = fm.end()
            # Also gobble the trailing newline if present.
            if cursor < len(cleaned) and cleaned[cursor] == "\n":
                cursor += 1
        out_parts.append(cleaned[cursor:])
        cleaned = "".join(out_parts)

    # 5. Collapse multi-blank-line artefacts that surgery may leave.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()

    return cleaned, report


# =============================================================================
# Live-stream guard
# =============================================================================


class LiveTextGuard:
    """Per-text-block streaming guard. Buffers text from the first
    ``Flags:`` line onward so the post-stream surgery can dedupe the
    section before any duplicate hits the SSE wire.

    2026-05-11 — cross-block awareness via ``already_emitted_flags``.
    The previous per-block-isolated implementation let two text
    blocks in the same turn (e.g. around a tool call or thinking
    block) each emit one ``Flags:`` line — the dedup ran inside each
    block, found one match in each, and shipped both. The fix: when
    the agentic loop constructs a guard for a SUBSEQUENT text block
    in the same turn, it passes ``already_emitted_flags=True``; that
    instance strips any ``Flags:`` line entirely (not "keep first,
    drop rest" — drop all, the first was emitted in a prior block).

    Usage in the stream loop::

        guard = LiveTextGuard()
        # on each text_delta chunk:
        emit = guard.feed(chunk)
        if emit:
            yield content_block_delta(..., text=emit).to_sse()
        # on content_block_stop:
        tail = guard.flush()
        if tail:
            yield content_block_delta(..., text=tail).to_sse()

    The guard tracks ONE state across the text block lifetime:

      * Pre-Flags phase — chunks pass through unchanged.
      * Post-Flags phase — chunks are buffered server-side. The first
        ``Flags:`` line and everything after it stays on the server
        until :meth:`flush` runs at end-of-block.

    At :meth:`flush`, the buffered tail is deduped (keep first
    ``Flags:`` line; drop subsequent ``Flags:`` lines and any content
    between them) and the cleaned tail is returned for the caller to
    emit as one final text_delta.

    Why buffer rather than reactively redact? SSE has no "delete
    previously emitted bytes" op; once the FE sees the duplicate it
    has to live with it (until conversation reload). Buffering before
    the wire is the only way to ensure live + reload match.

    Cost: typically the first ``Flags:`` line appears near the end of
    a response, so the buffered tail is small and the user only sees
    a brief pause before the final lines render. Worst case (model
    writes ``Flags:`` early and then keeps going) the tail can be
    larger; the guard still emits it in one shot at block close.
    """

    def __init__(self, *, already_emitted_flags: bool = False) -> None:
        # Trailing portion of the most-recent chunk that hasn't been
        # emitted yet because it LOOKS like the start of a future
        # ``Flags:`` pattern. Cleared on each successful feed call.
        self._pending_suffix = ""
        # Buffer of all text from the first ``Flags:`` line onward.
        # Released as a single text_delta on :meth:`flush`.
        self._post_flags_buffer = ""
        self._buffered = False
        self._suppressed_chars = 0
        # 2026-05-11 — cross-block flag dedup. When True, an earlier
        # text block in this turn already emitted a Flags line; any
        # Flags line in THIS block is a duplicate and gets dropped
        # entirely (not "keep first" — there is no first to keep,
        # the first lives in the prior block's emission).
        self._already_emitted_flags = already_emitted_flags
        # Set True by :meth:`flush` when this guard actually emitted
        # a Flags line (so the caller knows to construct the NEXT
        # block's guard with ``already_emitted_flags=True``).
        self.emitted_flags_this_block = False
        # 2026-05-11 — per-line buffer for tool-status narration.
        # Tool-status lines ("Locating X + Y + Z…") are unambiguously
        # tool-use announcements that belong in the tool_use SSE
        # event, not in visible text. To keep them off the wire we
        # buffer ANY content that hasn't yet hit a newline; on each
        # newline we check the completed line, drop it if it matches,
        # else emit. Escape hatch: if 400 chars accumulate without a
        # newline (long single-line response), we give up and emit
        # what's buffered to avoid an indefinite stall.
        self._line_buffer = ""
        # Set True once any line in this block has been emitted that
        # was NOT a tool-status line. After that we stop line-
        # buffering entirely — tool-status lines only appear at the
        # very start of a response, not embedded mid-paragraph, so
        # once real content begins streaming we can pass through.
        self._real_content_emitted = False

    def feed(self, chunk: str) -> str:
        """Filter `chunk` for SSE emission. Returns the portion that
        should be yielded NOW; the rest is held server-side (either
        in the pending-suffix lookahead or the post-Flags buffer).

        Once the guard enters buffered mode (first ``Flags:`` line
        detected), subsequent chunks are fully buffered — they are
        not yielded until :meth:`flush` runs at end-of-block.
        """
        if not chunk:
            return ""
        if self._buffered:
            self._post_flags_buffer += chunk
            self._suppressed_chars += len(chunk)
            return ""

        # Stitch the previously held-back tail with the new chunk.
        # This catches ``Flags:`` patterns split across token-emission
        # boundaries — e.g. chunk N ends at ``"\n\nFla"`` and chunk
        # N+1 starts with ``"gs: …"``. Without the stitching the
        # regex would never see a complete ``Flags:`` token until it
        # was already on the SSE wire in chunk N.
        combined = self._pending_suffix + chunk
        self._pending_suffix = ""

        # 1) Complete-pattern search. If we find a real ``Flags:``
        #    line-start anywhere in the combined buffer, we emit
        #    everything up to that point and buffer the rest.
        m = _FLAGS_AT_LINE_START_RE.search(combined)
        if m is not None:
            to_emit = combined[:m.start()]
            to_buffer = combined[m.start():]
            self._post_flags_buffer = to_buffer
            self._buffered = True
            self._suppressed_chars = len(to_buffer)
            return to_emit

        # 2) Partial-pattern check. If the END of the combined buffer
        #    looks like the prefix of a future ``Flags:`` line
        #    (e.g. ``"\n\nFla"`` or ``"\n  F"``), hold that portion
        #    back as the pending suffix and emit the rest.
        partial = _FLAGS_PARTIAL_TAIL_RE.search(combined)
        if partial is not None:
            emit_until = partial.start()
            to_emit = combined[:emit_until]
            self._pending_suffix = combined[emit_until:]
            return to_emit

        # 3) No Flags-related content. If we've already emitted real
        #    content this block, pass through. Otherwise we may need
        #    to engage the per-line tool-status filter.
        if self._real_content_emitted:
            return combined
        # The start of this block is a tool-status candidate only if
        # the FIRST WORD's leading letter is in the set of tool-
        # status verb initials (L / S / P / F / Q / R / C / I / M /
        # G). Anything else is real content and emits immediately.
        # For the candidate case we route through the line-buffer
        # filter, which holds chars until the verb resolves (newline
        # or whitespace) and either drops or emits.
        accumulated = self._line_buffer + combined
        stripped = accumulated.lstrip()
        if not stripped:
            # All whitespace so far — buffer and wait.
            self._line_buffer = accumulated
            return ""
        first_char = stripped[0].upper()
        if first_char not in _TOOL_STATUS_VERB_INITIALS:
            # First word can't be a tool-status verb — pass through
            # and stop filtering for the rest of this block.
            self._real_content_emitted = True
            self._line_buffer = ""
            return accumulated
        # First letter MIGHT be a tool-status verb. Route through the
        # per-line filter to wait for the line to complete.
        self._line_buffer = ""
        return self._filter_tool_status_lines(accumulated)

    # Maximum chars we'll hold in the per-line buffer waiting for a
    # newline before giving up and emitting. Long single-line
    # responses shouldn't stall; tool-status lines are always short.
    _LINE_BUFFER_MAX = 400

    def _filter_tool_status_lines(self, combined: str) -> str:
        """Per-line filter applied to the first lines of a response.

        Buffers chars until a newline arrives, then checks the
        completed line against ``_TOOL_STATUS_NARRATION_RE``. Matching
        lines are dropped (counted as suppressed); non-matching lines
        are emitted. Once any non-tool-status line emits, we set the
        ``_real_content_emitted`` flag and subsequent chunks pass
        through unfiltered (tool-status lines only appear at the
        start of responses).
        """
        out_parts: list[str] = []
        for idx, ch in enumerate(combined):
            self._line_buffer += ch
            if ch in " \t" and not _TOOL_STATUS_PREFIX_RE.match(self._line_buffer.strip()):
                # The first word has resolved and cannot start a tool-status
                # line. Release ordinary Assistant prose immediately, even if
                # the model keeps the same text block open for a long task.
                held = self._line_buffer
                self._line_buffer = ""
                self._real_content_emitted = True
                return "".join(out_parts) + held + combined[idx + 1:]
            if ch == "\n":
                line = self._line_buffer.rstrip("\n")
                self._line_buffer = ""
                if _TOOL_STATUS_NARRATION_RE.match(line.strip()):
                    self._suppressed_chars += len(line) + 1  # +newline
                    continue
                # Real content — emit and stop filtering for this block.
                out_parts.append(line + "\n")
                if line.strip():
                    self._real_content_emitted = True
                    # Anything left in combined after this char goes
                    # out unfiltered. Slice it from the original.
                    if idx + 1 < len(combined):
                        out_parts.append(combined[idx + 1:])
                    return "".join(out_parts)
        # No newline arrived yet. Hold the buffer unless we've hit the
        # escape-hatch ceiling, at which point we emit + give up.
        if len(self._line_buffer) >= self._LINE_BUFFER_MAX:
            held = self._line_buffer
            self._line_buffer = ""
            self._real_content_emitted = True
            return "".join(out_parts) + held
        return "".join(out_parts)

    def flush(self) -> tuple[str, int]:
        """Called at end-of-text-block. Returns ``(cleaned_tail,
        suppressed_chars)``. The caller emits ``cleaned_tail`` as one
        final text_delta if it's non-empty.

        ``suppressed_chars`` is the byte count buffered server-side
        before dedup. ``(len(cleaned_tail) < suppressed_chars)`` means
        the guard prevented duplicate content from reaching the wire.

        Also flushes any held pending-suffix lookahead — at end-of-
        block we know no more chunks are coming, so the pending-suffix
        is safe to emit. It gets prepended to the deduped tail.
        """
        # Release any held lookahead first — it was provisional, and
        # at block-end there's no risk of it forming a future Flags
        # pattern.
        tail = self._pending_suffix
        self._pending_suffix = ""

        # 2026-05-11 — release any per-line buffer. If the buffer is
        # a tool-status line (matched the regex but no newline yet),
        # drop it. Otherwise emit. At block-end the line is complete
        # regardless of whether a newline arrived.
        if self._line_buffer:
            line = self._line_buffer.strip()
            if line and _TOOL_STATUS_NARRATION_RE.match(line):
                self._suppressed_chars += len(self._line_buffer)
            else:
                tail = tail + self._line_buffer
            self._line_buffer = ""

        if self._buffered and self._post_flags_buffer:
            if self._already_emitted_flags:
                # A prior text block in this turn already shipped a
                # Flags line. Any Flags-line content in THIS block's
                # buffer is a duplicate — strip everything from the
                # first Flags match onward, keep only what came
                # before it.
                cleaned = _strip_all_flags(self._post_flags_buffer)
            else:
                cleaned = _dedupe_flags_keep_first(self._post_flags_buffer)
                # Mark that this block did emit one Flags line so the
                # caller can flag the next block's guard.
                if _FLAGS_AT_LINE_START_RE.search(cleaned):
                    self.emitted_flags_this_block = True
            tail = tail + cleaned

        suppressed = self._suppressed_chars

        # Reset so the same guard instance can be reused across blocks.
        self._post_flags_buffer = ""
        self._buffered = False
        self._suppressed_chars = 0

        return tail, suppressed


def _dedupe_flags_keep_first(text: str) -> str:
    """Dedupe duplicate ``Flags:`` lines in ``text``, keeping the
    first. Used by :class:`LiveTextGuard.flush` so the live-stream
    behavior matches the post-stream surgery.
    """
    matches = list(_FLAGS_AT_LINE_START_RE.finditer(text))
    if len(matches) <= 1:
        return text
    # Keep everything up to the SECOND match's start (which leaves the
    # first Flags-line + any content between intact), then drop the
    # rest. Tidy up the trailing whitespace + ensure single newline.
    second_start = matches[1].start()
    kept = text[:second_start].rstrip()
    return kept + "\n" if kept else ""


def _strip_all_flags(text: str) -> str:
    """Strip every ``Flags:`` line and everything after the first one
    in ``text``. Used by :class:`LiveTextGuard.flush` when a prior
    text block in this turn already emitted a Flags line — at that
    point any Flags content in the current block is duplicate-by-
    construction.
    """
    matches = list(_FLAGS_AT_LINE_START_RE.finditer(text))
    if not matches:
        return text
    first_start = matches[0].start()
    kept = text[:first_start].rstrip()
    return kept + "\n" if kept else ""


__all__ = [
    "SurgeryReport",
    "apply_visible_surgery",
    "LiveTextGuard",
]
