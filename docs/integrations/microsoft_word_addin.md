# Microsoft Word Add-in — Integration Guide

**Phase 8 Extension Wave 11.** Closes the contract-review-anchor wedge
identified in the competitor research: Spellbook + Robin AI +
Harvey-for-Word + Legora all win the contract-review motion because
the lawyer never leaves Word. Cyrenza's Office.js add-in puts the
same capability on top of the multi-jurisdictional agent + reviewer
architecture (Waves 6 / 7 / 10).

---

## Architecture overview

```
   Word desktop / Word Online (per the Office add-in model)
      │
      ├── Office.js task pane (separate cyrenza-word-addin/ repo)
      │     │
      │     │  Reads document via Word.run() context.document.body
      │     │  Authenticates with Cyrenza JWT (first-run sign-in)
      │     │  POST https://api.cyrenza.com/v1/word-addin/review
      │     │
      │     ▼
   Cyrenza backend  (this repo — cyrenza/routers/word_addin.py)
      │     │
      │     │  1. Validate agent + tenant + jurisdiction
      │     │  2. Build prompt that asks the agent for a STRUCTURED
      │     │     EDIT LIST (not free-form prose)
      │     │  3. LLM call (single-shot, no tools, no streaming)
      │     │  4. Parse + validate the JSON edit list
      │     │  5. Return EditSuggestion[]
      │     │
      │     ▼
      │  Office.js task pane
      │     │
      │     │  For each EditSuggestion:
      │     │    Word.run(async (context) => {
      │     │      const range = context.document.body.search(
      │     │        edit.location.before_text,
      │     │        { matchCase: false, matchWholeWord: false }
      │     │      );
      │     │      // Use context_before/after to disambiguate when
      │     │      // multiple matches exist
      │     │      range.insertText(edit.location.after_text, "Replace");
      │     │      const comment = range.insertComment(edit.rationale);
      │     │      comment.contentControls?.add("...");
      │     │    });
      │     │
      │     │  Side panel renders the edit list with:
      │     │    - severity icon (blocking / major / minor)
      │     │    - category tag
      │     │    - rationale (also surfaced as Word.Comment)
      │     │    - citation_markers expandable drawer
      │     │    - "Apply / Reject" buttons per edit
      │
      │  Lawyer reviews each tracked change in Word's native review
      │  pane, accepts / rejects as they normally would. Cyrenza
      │  never leaves the side panel.
```

## Endpoint reference

### POST `/v1/word-addin/review`

Authenticated route. Request body:

```jsonc
{
  // Required — extracted via Word.run() context.document.body.text
  "document_text": "MASTER SERVICES AGREEMENT\n\n...",

  // Required — Cyrenza agent_id. Common choices:
  //  contract-review                — generic commercial contract review
  //  legal-employment-law           — employment-specific
  //  legal-real-estate-counsel      — leases / real-estate contracts
  //  legal-securities-counsel       — capital markets docs
  //  legal-ma-due-diligence         — M&A SPA / Disclosure Letter
  // The agent's JURISDICTION ROUTING preamble selects the right
  // per-jurisdiction PRINCIPLES section based on the tenant's
  // preferred_jurisdictions setting.
  "agent_id": "contract-review",

  // Optional — firm-specific playbook (not yet wired)
  "playbook_id": null,

  // Optional — matter context (drives firm-knowledge recall +
  // self-contradiction check)
  "matter_id": "PROJECT_HELIX_2026",

  // Optional — surfaced in the side panel header
  "document_title": "Project Helix MSA v3.docx"
}
```

Response body:

```jsonc
{
  "edits": [
    {
      "id": "edit-001",
      "location": {
        "type": "text_match",
        "before_text": "This Agreement may not be assigned without prior written consent",
        "after_text": "This Agreement may be assigned with consent not to be unreasonably withheld",
        "context_before": "Section 14.3 (Assignment).",
        "context_after": ". Any purported assignment in violation",
        "section_anchor": "Section 14.3 (Assignment)"
      },
      "rationale": "UK market practice is consent-not-to-be-unreasonably-withheld per Linden Gardens Trust v Lenesta Sludge.",
      "severity": "major",
      "category": "clause_substitution",
      "citation_markers": []
    }
  ],
  "review_status": "completed",
  "agent_id_used": "contract-review",
  "model_used": "claude-opus-4-6",
  "tenant_jurisdiction": "UK",
  "notes": []
}
```

**Severity conventions:**
- `blocking` — ship-stopper. Office.js side panel surfaces in red. Examples: applying Delaware case law to an English-law contract; missing City Code Rule 9 mandatory offer trigger; cap-table math that doesn't tie.
- `major` — standard market-position pushback. Side panel surfaces in orange. Default severity.
- `minor` — stylistic / typo. Side panel surfaces in grey. Lawyer typically batch-applies these.

**Category conventions** drive the Word.Comment tagging so the lawyer can filter:
- `clause_substitution` — replace existing clause with better text
- `clause_addition` — add a clause that's missing
- `clause_deletion` — remove a redundant clause
- `missing_provision` — note a provision should be added (no auto-replace)
- `drafting_clarification` — fix ambiguous drafting
- `compliance_flag` — regulatory / statutory compliance issue
- `negotiation_position` — market-position pushback

---

## Office.js add-in (separate repo: `cyrenza-word-addin/`)

This backend ships independently. The Office.js client lives in
`cyrenza-word-addin/` (separate repo) for two reasons:

1. **Different language stack** — TypeScript + Office.js + a build
   pipeline (webpack / vite); doesn't fit the Python backend repo.
2. **Microsoft partner approval flow** — the add-in's manifest is
   submitted to the Microsoft 365 Add-in Store; that lifecycle is
   separate from backend deployment.

### Add-in manifest skeleton (XML — Office add-in format)

```xml
<?xml version="1.0" encoding="UTF-8"?>
<OfficeApp xmlns="http://schemas.microsoft.com/office/appforoffice/1.1"
           xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
           xmlns:bt="http://schemas.microsoft.com/office/officeappbasictypes/1.0"
           xmlns:ov="http://schemas.microsoft.com/office/taskpaneappversionoverrides"
           xsi:type="TaskPaneApp">
  <Id>YOUR-GUID-HERE</Id>
  <Version>1.0.0.0</Version>
  <ProviderName>Cyrenza</ProviderName>
  <DefaultLocale>en-US</DefaultLocale>
  <DisplayName DefaultValue="Cyrenza Contract Review" />
  <Description DefaultValue="AI contract review with multi-jurisdictional support (US + UK + EU)" />
  <IconUrl DefaultValue="https://api.cyrenza.com/static/cyrenza-icon-32.png" />
  <HighResolutionIconUrl DefaultValue="https://api.cyrenza.com/static/cyrenza-icon-80.png" />
  <SupportUrl DefaultValue="https://cyrenza.ai/support" />
  <Hosts>
    <Host Name="Document" />
  </Hosts>
  <Requirements>
    <Sets DefaultMinVersion="1.3">
      <Set Name="WordApi" MinVersion="1.3" />
    </Sets>
  </Requirements>
  <DefaultSettings>
    <SourceLocation DefaultValue="https://word-addin.cyrenza.ai/taskpane.html" />
  </DefaultSettings>
  <Permissions>ReadWriteDocument</Permissions>
  <!-- ... ribbon definition ... -->
</OfficeApp>
```

### Office.js client minimum-viable code path

```typescript
// task pane onclick handler
async function reviewDocument() {
  // 1. Extract document text via Word's API
  const documentText = await Word.run(async (context) => {
    const body = context.document.body;
    body.load("text");
    await context.sync();
    return body.text;
  });

  // 2. Call Cyrenza backend
  const resp = await fetch(
    "https://api.cyrenza.com/v1/word-addin/review",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${cyrenzaJwt}`,
      },
      body: JSON.stringify({
        document_text: documentText,
        agent_id: selectedAgentId,  // user picks from dropdown
        document_title: Office.context.document.url,
      }),
    },
  );
  const { edits, tenant_jurisdiction } = await resp.json();

  // 3. Render side panel + apply each edit as a tracked change
  for (const edit of edits) {
    await Word.run(async (context) => {
      const search = context.document.body.search(
        edit.location.before_text,
        { matchCase: false, matchWholeWord: false },
      );
      search.load("items");
      await context.sync();

      if (search.items.length === 0) {
        // Couldn't find — surface in side panel as "manual placement needed"
        return;
      }

      // Disambiguate via context_before / context_after when multiple
      // matches found
      const range = pickBestMatch(search.items, edit.location);

      // Insert as tracked change (under user's name, per Spellbook /
      // Robin pattern)
      range.insertText(edit.location.after_text, "Replace");

      // Insert Word.Comment with rationale + Cyrenza badge
      const comment = range.insertComment(
        `[Cyrenza ${edit.severity.toUpperCase()}] ${edit.rationale}`,
      );

      await context.sync();
    });
  }
}
```

### Side panel UX requirements

- Per-edit row showing: severity icon + section_anchor + rationale
  preview + Apply / Reject buttons
- Filter by severity + category
- "Apply All Selected" bulk action
- Citation-markers expandable drawer (shows the source chunks that
  grounded the edit)
- Tenant-jurisdiction badge in header (so lawyer confirms the right
  rule set was applied — UK / US / etc.)

---

## Microsoft partner application — operations playbook

### Step 1: Microsoft Partner Network registration (Week 1, founder)
- Apply at https://partner.microsoft.com/dashboard/account/v3/enrollment/welcome
- Cost: $0 (Cloud Solution Provider tier free)
- Typical approval: 5-10 business days
- Outputs: Microsoft Partner ID + access to Partner Center

### Step 2: Microsoft 365 publisher account (Week 1, founder)
- Enrol publisher at https://partner.microsoft.com/dashboard/marketplace-offers
- Verify business (D-U-N-S number / EIN / VAT registration)
- Typical approval: 7-14 business days
- Outputs: Publisher account allowing add-in submission

### Step 3: Develop add-in (Weeks 2-7, engineering)
- Repo: `cyrenza-word-addin/` (TypeScript + Office.js + webpack)
- Local dev: `npm run dev-server` + sideload manifest into Word
- Reference: https://learn.microsoft.com/en-us/office/dev/add-ins/quickstarts/word-quickstart
- Validate manifest: `npx office-addin-manifest validate manifest.xml`

### Step 4: Office add-in store submission (Week 8)
- Upload manifest + screenshots + privacy policy + terms of use
- Validation script: https://docs.microsoft.com/en-us/office/dev/store/validation-policies
- Microsoft validation review: 7-14 business days typical
- Outputs: Add-in published to https://appsource.microsoft.com

### Step 5: Customer enablement (per anchor — Week 9+)
- Customer's IT admin enables the add-in via Microsoft 365 admin centre
- For enterprise tenants: deploy via Centralized Deployment
  (https://docs.microsoft.com/en-us/microsoft-365/admin/manage/manage-deployment-of-add-ins)
- For sole practitioners: install from AppSource directly

### Total timeline
- Microsoft paperwork: ~4-6 weeks parallel with engineering
- Engineering: ~6-8 weeks for production-quality add-in
- AppSource validation: 1-2 weeks
- Total wall-clock: ~10-14 weeks from kickoff to first customer

---

## Why this architecture works for Cyrenza specifically

The Office add-in market is dominated by competitors who offer ONE
agent at ONE jurisdiction (usually US contract review). Cyrenza's
add-in inherits the platform's full multi-jurisdictional + multi-
agent architecture for free:

1. **Same agent_id surface** — the lawyer picks `contract-review`
   for general commercial review, `legal-employment-law` for an
   employment contract, `legal-securities-counsel` for an offering
   document. Each agent applies its own rule set.

2. **Jurisdiction-aware routing** — set `tenant.preferred_jurisdictions
   = ["UK"]` once at workspace level; every contract reviewed via the
   add-in applies English-law rules without per-call configuration.

3. **Reviewer-grade output quality** — the agent's edit suggestions
   pass through the same vocabulary discipline + framework rigor
   that the platform's quality gate enforces. No add-in-specific
   "lite" version of the agents.

4. **Citation grounding** — every edit can carry citation markers
   (Wave 6 four-marker registry) that the side panel surfaces in
   an expandable evidence drawer. Lawyer sees the source chunks
   that grounded each suggestion, not just "AI says".

5. **Audit trail** — every Word-addin review is recorded as an
   `ActivityLogRow` with `action='word_addin_review'`. Compliance
   officer can audit which contracts were AI-reviewed, by which
   agent, against which jurisdiction.

This is the architectural moat made manifest at the contract-review
surface where Spellbook / Robin / Harvey-for-Word currently dominate.

---

## Test status (this commit)

| Test category | Tests | Status |
|---|---|---|
| Pydantic schemas (EditLocation, EditSuggestion, request/response) | 14 | ✅ |
| Edit-list parser (fenced JSON, bare JSON, defensive defaults, error paths, truncation) | 9 | ✅ |
| Tenant jurisdiction resolution | 3 | ✅ |
| **Total** | **26/26** | ✅ |

Live LLM exercise of the endpoint is covered by the integration
smoke `test_word_addin_real_llm.py` (skipped in default suite,
runs against a real Anthropic / OpenAI key in CI).
