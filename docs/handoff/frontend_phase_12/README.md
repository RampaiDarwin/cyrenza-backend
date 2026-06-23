# Frontend Phase 12 Handoff — cyrenza.com Site Update

**Owner (recipient):** Cyrenza Frontend / Next.js team
**Owner (sender):** Cyrenza backend
**Date issued:** 2026-05-06
**Source-of-truth audit:** `docs/audit/site_copy_audit.md` (in backend repo)
**Phase context:** Phase 12 — Anchor-customer demo readiness

---

## What this is

A self-contained handoff package for updating cyrenza.com to match the platform's actual state (post Phase 11 + Phase 12 prep Waves 1-4). Read this README first; everything else in this folder is reference / actionable copy / structured data.

**You don't need access to the backend repo to execute this work.** Everything you need is in this folder.

---

## Why this exists

A 30-page audit of cyrenza.com surfaced a single dominant finding: **the site is materially understating the platform.**

- The site advertises **80 AI Knowledge Workers / 10 per vertical**.
- The platform actually ships **160 customer-facing agents**: Legal 28, Finance 30, Insurance 26, Commercial Real Estate 17, Residential Real Estate 14, Consulting 17, Marketing 14, Business Operations 14.

Anchor customers comparing Cyrenza to Harvey (which advertises 60+ legal agents) currently land on `/solutions/legal`, see "10 Knowledge Workers", and conclude Cyrenza is 6x weaker than reality.

This is a strategic positioning problem, not a content polish issue. It's the highest-ROI work in the Phase 12 prep cycle.

Six other strategic gaps were identified — see Tier 1 + Tier 2 docs. Twelve smaller polish items in Tier 3. One eval-backed work-stream in Tier 4.

---

## Folder layout

```
frontend_phase_12/
├── README.md                          (this file)
├── 01_tier1_quick_wins.md             5 items, ~5 days work — must ship before Phase 12 anchor pitches
├── 02_tier2_platform_pages.md         4 items, ~5 days work — must ship before broad GTM ramp
├── 03_tier2_legal_updates.md          2 items, ~2 days + outside counsel review — material liability + AI Act fixes
├── 04_tier3_polish.md                 9 items, ~3 days work — useful before Q1 2027 ramp
├── 05_tier4_eval_backed.md            1 item — verify or soften specific numeric accuracy claims
└── data/
    ├── agents_full_inventory.json     The canonical 160-agent dataset (display name + description + artifact_type per agent)
    ├── connectors_inventory.md        The 6 real connectors with descriptions
    ├── models_tier_table.md           5 LLM tiers with named models + use cases
    └── certifications_timeline.md     SOC 2 + ISO 27001 + HIPAA timing claims
```

---

## Sequencing — what ships when

**Week 1 (Tier 1 — quick wins, no copywriting required):**

| Item | Owner | Days | Deliverable |
|---|---|---:|---|
| T1.1 — "80" → "160" + per-vertical counts everywhere | FE | 0.5 | Find/replace + footer/nav update |
| T1.2 — Add 80 missing specialist agents to /knowledge-workers + 8 solution pages | FE + content | 2-3 | Render from `agents_full_inventory.json` |
| T1.3 — Replace Slack/M365 with real connector list on /platform/integrations | FE + content | 0.5 | Use `connectors_inventory.md` |
| T1.4 — Name the actual models on /platform/models | FE + content | 0.5 | Use `models_tier_table.md` |
| T1.5 — Add SOC 2 / ISO 27001 timeline to /security | FE + content | 0.5 | Use `certifications_timeline.md` |

**Week 2-3 (Tier 2 — platform-page rewrites + legal updates):**

| Item | Owner | Days | Deliverable |
|---|---|---:|---|
| T2.1 — Rewrite /platform/records/artifacts | FE + content | 1 | Ready-to-paste copy in 02 doc |
| T2.2 — Rewrite /platform/records/sources (4-marker provenance showcase) | FE + content | 1 | Ready-to-paste copy in 02 doc |
| T2.3 — Rewrite /platform/records/encyclopedia (firm-knowledge moat) | FE + content | 1 | Ready-to-paste copy in 02 doc |
| T2.4 — Rewrite /platform/records/vault (RAG + RLS + encryption) | FE + content | 0.5 | Ready-to-paste copy in 02 doc |
| T2.5 — AI Policy: add EU AI Act Art 50 + Colorado AI Act + NYC LL144 | Legal counsel + FE | 1 | Draft in 03 doc, needs counsel review |
| T2.6 — Bump Enterprise liability cap $250K → $1M+, breach cap $500K → $5M+ | Legal counsel + FE | 1 | Draft in 03 doc, needs counsel review |

**Week 4+ (Tier 3 polish + Tier 4 eval-backed):**

See `04_tier3_polish.md` and `05_tier4_eval_backed.md`. Tier 4 is gated on the eval team publishing a public scoreboard — until that exists, soften the page copy per Tier 4.

---

## Definition of Done — overall

Each tier item is "Done" when:

1. The page renders on cyrenza.com production
2. The new copy is verified against the source-of-truth in this folder
3. No 404s, no broken links from nav / footer
4. Mobile responsive
5. Accessibility — WCAG 2.1 AA at minimum (cyrenza.com legal copy commits to this in `/security`)
6. Correctly styled per existing design system

For Tier 1 items specifically: **the agent counts visible to a prospect must add up to 160.** That is the definition of done for the whole Tier.

---

## Source-of-truth references

If you ever need to verify a claim in this folder against the platform itself, the backend repo contains:

| Topic | File path (in backend repo) |
|---|---|
| 160-agent definitions | `cyrenza/agents/definitions/{vertical}/*.yaml` |
| 295 artifact templates | `cyrenza/tools/artifact_synthesis/template_specs/*.yaml` |
| Per-vertical document catalog | `cyrenza/tools/artifact_synthesis/catalog/{vertical}.yaml` |
| Model tier registry | `cyrenza/llm/registry.py` |
| Connector list | `cyrenza/connectors/{quickbooks,clio,google_analytics,hubspot,bamboohr,mcp_bridge}.py` |
| RLS policies | `cyrenza/security/rls.py` (`_TENANT_SCOPED_TABLES` constant) |
| Provenance markers | `cyrenza/tools/artifact_synthesis/provenance.py` (`MARKER_REGISTRY`) |
| Original audit findings | `docs/audit/site_copy_audit.md` |
| Wave 1-4 implementation summary | `docs/audit/artifacts_x_agents_wave_summary.md` |

---

## Open questions for the user (Darwin) — answer before Tier 2 ships

1. **Anchor verticals for Phase 12** — confirm which 2 of the 8 verticals are the priority (Legal + Finance recommended). This determines which solution-page rewrites get the deepest treatment.
2. **Pricing page** — site nav links to "Pricing" but no pricing page exists in the URL list. Build it, or remove the link?
3. **Real Estate URL** — `/solutions/real-estate` is residential content. Rename to `/solutions/residential-real-estate` for clarity, or leave as-is for SEO equity? Recommend rename with 301 redirect.
4. **SOC 2 timeline** — homepage says "in progress." Public page should say "achieving by [date]" or stay "in progress"? Pin a target.
5. **Eval scoreboard** — Tier 4 page-claim numbers (0.9 faithfulness, 99.9% precision, etc.) need either a public eval link or softened copy. Which path?
6. **Numeric agent count** — site says "80." Should it now say "160" everywhere (Tier 1.1), or "165+" to allow for ongoing additions? Recommend "160" pinned to current Phase 11 state, with a "and growing" subhead.

---

## Contact

Questions on copy, structure, or platform claims — reach out to the backend team via the user (Darwin). All technical claims in this handoff trace back to specific code paths in the backend repo (above table) — if anything looks off, ask before shipping.
