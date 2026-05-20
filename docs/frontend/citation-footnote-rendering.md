# Citation Footnotes — FE Rendering Brief

**Priority:** highest open FE item from the 2026-05 audit.

**The problem:** when a Cyrenza agent cites a source, you see this in the rendered chat:

```
... the operative Delaware authority still runs through Complete
Genomics and Ancestry.com [^W1] [^W2], with the law framed as
contextual fiduciary review under Revlon rather than a per se rule.
```

The `[^W1]` / `[^W2]` are appearing as raw text. That makes the agent look like it's emitting bracket gibberish and obscures the most important trust signal in the platform — that every numeric claim, finding, or recommendation traces to a verifiable source.

**What's actually happening:** the backend correctly transforms citation markers (`[WEB:url_hash:domain:date]`, `[PROV:chunk_id:file_id:page]`, etc.) into markdown footnote references (`[^W1]`, `[^1]`, `[^F1]`, `[^Φ1]`, `[^C1]`) at stream time. The aggregated source list is on the wire on `message_delta.citations`. The FE markdown renderer just isn't rendering the footnote-reference syntax as clickable elements.

This brief is the contract for fixing it.

---

## What you need to render

### 1. Inline footnote refs as clickable superscripts

Detect this regex in rendered chat text:

```
\[\^([A-Za-zΦ]{0,8}\d+)\]
```

Match groups produced by the backend today (the marker-id letter prefix tells you what kind of source it is):

| Pattern | Source type | Examples |
|---|---|---|
| `[^N]` (digit only) | Vault chunk | `[^1]`, `[^2]`, `[^17]` |
| `[^WN]` | Web page | `[^W1]`, `[^W12]` |
| `[^FN]` | Structured fact | `[^F1]`, `[^F3]` |
| `[^ΦN]` | Firm prior artifact | `[^Φ1]`, `[^Φ4]` |
| `[^CN]` | Agent consultation | `[^C1]`, `[^C2]` |
| `[^CapIQN]` | Capital IQ data | `[^CapIQ1]` |
| `[^WlwN]` | Westlaw data | `[^Wlw1]` |
| `[^CoStarN]` | CoStar data | `[^CoStar1]` |

Render each as a small clickable superscript — same numbering as inside the brackets. Suggested style: `0.85em`, slightly raised, subtle underline on hover. Cursor `pointer`. Click handler opens the side panel (next section).

**Hover tooltip** — show on a short delay (~400ms): `{source title} — {domain} ({date})`. For vault sources: `{filename} — page {page}`. For consultations: `{from_agent} → {to_agent}`. Keep tooltips short, one line.

### 2. Click → open the source side panel (NOT a bottom-of-message appendix)

When the user clicks a footnote, open a **side panel** that slides in from the right side of the chat surface. The panel shows the cited source with appropriate rendering for its type. Earlier drafts of this doc proposed a footnote appendix at the bottom of each message — **scrap that**. The side panel is the right pattern: stays accessible while the user keeps reading, doesn't fragment the message, works across messages, easier on mobile.

#### Panel behaviour

- **Width:** ~480px on desktop. Full-width drawer on mobile / narrow viewports.
- **Open trigger:** click on any inline footnote ref.
- **Replace, don't stack:** clicking a different footnote replaces the panel content, doesn't open a second panel.
- **Close:** an X in the top-right, click on the chat surface outside the panel, or `Esc`.
- **Persistence:** ephemeral. Closes on navigation. Re-opening requires a click.
- **Multiple panels at once:** no.
- **Anchor highlight:** when the panel is open for a particular ref, give that footnote in the chat a subtle highlight ring so the user remembers which source they're looking at.

#### Panel content per source type

| Source type | Panel renders |
|---|---|
| Web (`[^Wn]`) | Title (large), domain + published date, trust-tier badge (`high` / `medium` / `low` / `unclassified`), snippet (the relevant excerpt), "Open in new tab" button linking to the URL. |
| Vault (`[^n]`) | Filename, page indicator, the cited chunk text rendered with surrounding context, "Open file" button that takes the user to the full vault viewer for that file at the right page. |
| Fact (`[^Fn]`) | The structured fact value, the `kind` label (`knowledge_graph` / `answer_box` / `aggregate`), source attribution, "Open source" button. |
| Firm prior (`[^Φn]`) | Artifact title, matter / topic, generated date, snippet of the relevant text, "Open artifact" button that loads the prior artifact in the artifact viewer (use the existing `/v1/artifacts/{id}/preview` surface). |
| Consultation (`[^Cn]`) | Receiving-agent name + role, the focused sub-question, the receiver's full answer (rendered as markdown), receiver's own citations rendered with their own footnote refs (recursive — the user can click those too), timing + token-usage metadata. |
| Domain-native (`[^CapIQn]` / `[^Wlwn]` / `[^CoStarn]`) | Provider logo, query, returned record summary, "Open in {provider}" deep link. |

The side panel header should always show the source-type label (`Web Source` / `Vault File` / `Fact` / `Firm Prior Work` / `Consultation` / `Capital IQ` / etc.) so the user knows what they're looking at.

---

## What's on the wire

The data is already there — `message_delta.citations` aggregates every marker the agent emitted in the turn:

```json
{
  "delta": {"stop_reason": "end_turn"},
  "usage": {"input_tokens": 1432, "output_tokens": 4587},
  "citations": [
    {
      "marker_id": "[^W1]",
      "source_type": "web",
      "url": "https://www.jonesday.com/.../dont-ask-dont-waive",
      "title": "Don't Ask, Don't Waive Standstill Provisions: A Tool to Maximize Value or Willful Blindness?",
      "domain": "jonesday.com",
      "published_at": "2013-01-08",
      "snippet": "Vice Chancellor Laster concluded that the Ancestry board was not adequately informed of the power of the provisions...",
      "trust_tier": 3,
      "trust_label": "unclassified"
    },
    {
      "marker_id": "[^1]",
      "source_type": "vault",
      "chunk_id": "...",
      "source_file_id": "f-aurora-spa-001",
      "filename": "aurora_spa.pdf",
      "page": 14,
      "snippet": "..."
    },
    {
      "marker_id": "[^Φ1]",
      "source_type": "firm",
      "artifact_id": "art-aurora-saas-acq-memo-2024-03",
      "title": "Aurora SaaS Acquisition Memo",
      "matter_or_topic": "Project Aurora",
      "snippet": "..."
    },
    {
      "marker_id": "[^C1]",
      "source_type": "consultation",
      "consultation_id": "consult-7f3a2c",
      "from_agent": "cy_finance_credit_memo_v3",
      "to_agent": "cy_legal_bankruptcy_counsel_v3",
      "to_agent_name": "Cy Legal Bankruptcy Counsel Agent",
      "sub_question": "Bankruptcy treatment of the convertible note under Section 365",
      "answer": "...",
      "confidence": 0.83,
      "duration_ms": 18432
    }
  ]
}
```

(Field names vary by `source_type`; the full schema lives in `cyrenza/tools/artifact_synthesis/provenance.py::MARKER_REGISTRY`. Look there if a marker type ships with fields you don't see documented here.)

The FE state shape you'll want:

```typescript
interface CitationByMarkerId {
  [markerId: string]: Citation;  // keyed by "[^W1]", "[^1]", etc.
}
```

Build the lookup once when `message_delta` arrives. Footnote click → look up by `marker_id` → render the panel.

---

## What about the in-chat appendix that some platforms add?

Don't add one. Keeps the chat clean, keeps the focus on the prose. The side panel covers the discoverability case — every footnote opens its source one click away. The artifact-side appendices (`## Sources`, `## Web Sources`, `## Key Facts`, `## Firm Prior Work`, `## Consultations`) still render inside generated artifacts (DOCX, PDF, PPTX) via the renderer — that's correct because formal documents have formal source sections. Chat doesn't need to mirror that.

---

## What about clickable text that ISN'T a footnote?

Out of scope. Don't auto-link plain URLs into clickable links beyond the basic markdown auto-link behaviour (e.g., `<https://example.com>` rendered as a link). The agent's claims connect to sources via footnote markers; that's the trust contract. Don't introduce a parallel link layer.

---

## Migration plan

1. **Detect and render footnote refs as superscripts** with hover tooltips. This alone makes the chat readable.
2. **Build the citation lookup** from `message_delta.citations` keyed by `marker_id`.
3. **Build the side-panel component** with one renderer per `source_type` (start with `web` and `vault` — those are the two highest-volume).
4. **Wire click → open** with anchor highlight on the source ref.
5. **Add the remaining renderers** (`fact`, `firm`, `consultation`, domain-native) as those source types appear in user traffic. Most enterprise customers will hit `web` and `vault` first; `firm` and `consultation` light up as they accumulate firm-knowledge corpus and use `delegate_to_agent`.
6. **Mobile drawer** behaviour for narrow viewports.

## Acceptance check

A user prompts the Cy Finance Credit Memo Agent on Aurora Holdings. The agent's response includes inline footnotes like `... revolver pricing[^1]... per the prior facility memo[^Φ2]... Wachtell's recent treatise[^W3]...`. The user clicks `[^Φ2]` — the side panel slides in from the right, header reads "Firm Prior Work," shows the Aurora SaaS Acquisition Memo title, snippet, and an "Open artifact" button. The user clicks the button and the prior artifact loads in the artifact viewer. The user closes the panel; the chat is unchanged.

That's the bar.
