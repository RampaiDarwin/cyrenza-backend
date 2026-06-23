# Cyrenza demo scripts

Three short demo flows to capture as 5-minute video assets for the
founder R&D agenda's investor + design-partner cuts. Each one
demonstrates a distinct value prop landed across Phases A–I.

The recording target is one continuous unedited screen capture per
script. No talking-head, no narration — the work product speaks.

---

## Demo 1 — "Depth" (5 minutes)

**Pitch:** Cyrenza isn't a chatbot. It's an enterprise
intelligence platform with 160 specialists, 8 verticals, every
output cited.

**Target audience:** VC partners, design-partner CTOs.

**Setup:**
- Dev tenant `dev-tenant-001` with the Sea Point CMA fixture already
  loaded (`sea_point_comparable_sales.csv` + `sea_point_6_comps.csv`
  in the vault).
- Two browser tabs:
  - Tab A — Cyrenza chat
  - Tab B — Cyrenza vault, scrolled to the comp CSVs

**Script:**

1. (0:00) Open Tab A. Type the Sea Point CMA brief verbatim:

   > I've just signed a mandate for a 3-bedroom apartment in Sea
   > Point, Cape Town — 95sqm, 2 bathrooms, one parking bay, 8th
   > floor with partial sea view, built 2012, levies R4,200/month.
   > Produce a Comparative Market Analysis with adjusted price
   > recommendation.

2. (0:15) Attach both CSVs via the paperclip.
3. (0:20) Hit send. **Show the streaming response** — text deltas
   appearing in real time, tool-use chips firing
   (`vault_fetch_chunks`, `firm_knowledge_check`,
   `create_artifact`).
4. (1:30) The agent finishes. Scroll through the response. Point at:
   - The narrative analysis (≥2000 chars, not three bullet points).
   - Inline `[PROV:...]` citations on every numeric claim.
   - The R/sqm calculations.
5. (2:00) The artifact appears at the bottom. Click "Download DOCX".
6. (2:15) Open the DOCX in Word. Show:
   - Cover page with brand colour.
   - Real Word footnotes (right-click a citation → "Go to
     footnote").
   - Page numbers in the footer ("Page X of Y").
   - List of Tables at the back.
7. (3:30) Switch to PPTX format. Show the same content as a deck
   with native bullet OOXML + branded slides.
8. (4:30) Last beat — show the Sources slide. Every web citation
   carries a domain badge + trust tier ("primary source").

**Tagline:** *"This is what AI looks like when it's actually for
professionals."*

---

## Demo 2 — "Beautiful artifact" (5 minutes)

**Pitch:** Cyrenza's output rivals Harvey/Hebbia on artifact
quality — every format partner-grade.

**Target audience:** Practice-area leaders evaluating Cyrenza vs
incumbents.

**Setup:**
- Cyrenza Postman / curl, hitting `POST /v1/chat/completions` with
  four canned requests:
  - Memo (DOCX)
  - Comparable-deals model (XLSX)
  - Pitchbook (PPTX)
  - Litigation brief (PDF)
- Side-by-side: Cyrenza output and a Harvey/Hebbia/Legora
  comparison artifact from `eval/competitive_baselines/`.

**Script:**

1. (0:00) Fire all four requests in parallel. Wait ~90 seconds for
   each to complete.
2. (1:30) Open the four artifacts in Word / Excel / PowerPoint /
   Acrobat side-by-side with the comparison set.
3. (2:00) **DOCX**: zoom in on a paragraph that cites both web and
   vault. Hover over the citation → real footnote. Click a heading
   in the TOC → it jumps. Show the section break between cover
   and body.
4. (2:45) **XLSX**: show the Cover sheet with click-through links
   to every other sheet. Click "Assumptions" → multi-sheet
   navigation. Right-click a cell with a citation → "Show
   Comment" → the source token appears. Switch to a different
   locale (DE) → currency renders as `1.234,56 €`.
5. (3:30) **PPTX**: Outline View — every slide title appears (real
   OOXML, not text). Right-click a chart → "Edit Data" → it opens
   Excel because the chart is native, not a screenshot.
6. (4:15) **PDF**: open the bookmark sidebar — every heading
   navigable. Click an external citation → opens the SEC EDGAR
   page. Click a footnote superscript → jumps to the appendix.
7. (4:45) Last beat — close all four windows. Re-stack the same
   four artifacts from Harvey/Hebbia/Legora next to Cyrenza.
   Visual comparison.

**Tagline:** *"Same prompt. Different bar."*

---

## Demo 3 — "Compounding moat" (5 minutes)

**Pitch:** Cyrenza gets smarter the longer you use it. Every
artifact + every connector chunk lands in firm-knowledge with
provenance + classification, and every future answer can cite
it.

**Target audience:** General Counsels, CFOs of Cyrenza pilot firms
who want to see the day-90 vs day-1 difference.

**Setup:**
- Tenant `pilot-acme-001` with 6+ months of artifact history (so
  firm-knowledge has real depth).
- The H.3 historical-seeding endpoint visible in the admin UI.
- The Gmail connector authenticated for `partner@acme.com`.

**Script:**

1. (0:00) Open the admin UI. Show the firm-knowledge dashboard
   → 1,400+ chunks indexed across 12 connectors.
2. (0:30) Switch to the chat. Ask:

   > Has the firm previously concluded on 338(h)(10) elections
   > for cross-border deals?

3. (0:45) The agent calls `firm_knowledge_check` → returns 4
   prior memos. Show the `[FIRM:...]` citations linking back to
   actual artifact_ids.
4. (1:30) Open the seeding endpoint surface. Demonstrate a zip
   upload of 50 legacy memos. Wait for status =
   `awaiting_approval`. Click **Approve** → the chunks become
   discoverable.
5. (2:30) Back to chat. Ask the same question. Now 7 hits — the
   3 new ones from the seeded batch are tagged
   `firm_authored_legacy` (vs the 4 original `firm_generated`).
6. (3:15) Show the unified-corpus search:

   > Find everything we have on Vendor XYZ across all sources.

   Results panel shows badges: `cyrenza_artifact` (2),
   `connector_sync` (5 — Gmail), `vault_user_upload` (1),
   `entity_graph` (3). One ranked list, one query.
7. (4:15) Show the firm-POV synthesis dashboard: "The firm's
   position on X" — auto-distilled from clusters of prior
   artifacts. Approve one POV → next agent turn references it
   automatically.

**Tagline:** *"Day 90 isn't a feature. It's compounding."*

---

## Production notes

- Record in 1080p minimum. Demo 2 wants 4K so the side-by-side
  artifact comparison reads.
- Don't speed up the streaming text deltas in Demo 1; the
  responsive feel IS the demo.
- Use a clean tenant for each — no test artifacts named "asdf"
  or "untitled".
- Capture the cursor; reviewers want to see what got clicked.
- Trim ruthlessly. Each video should land at ≤5:00 — anything
  longer doesn't survive an investor preview.
