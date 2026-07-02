# Briefs — Event-Triggered Cadence (Option A)

**Status:** backend shipped 2026-05-10. FE work expected ~2 hours.
**Audience:** FE team owning `apps/workspace/src/components/workspace/Briefs.tsx`.
**TL;DR:** the daily 06:00 UTC cron is gone. Briefs now fire on
specific events. The endpoints, store, and persistence shape are
unchanged. Four small UX changes are required so the surface reads
correctly under the new cadence.

---

## Why this changed

The daily cadence assumed a digest was the right shape regardless of
whether anything material happened that day. Open-rate data was
absent and the surface was bolting on engagement KPIs against an
unmeasured baseline. Briefs now fire **only** when something earns
the user's attention. Lower volume, higher signal, opens correlate
with actual need.

The decision was: keep the surface, kill the cadence, expand from
there only with data.

---

## What did NOT change

- Sidebar nav entry (Bell icon, unread badge) — keep it.
- Briefs page route + list/detail layout — keep it.
- Preferences panel — keep all four controls (enable, channels,
  materiality slider, unsubscribe).
- All five endpoints — unchanged signatures, unchanged response shapes:
  - `GET /v1/users/me/briefs?limit=14`
  - `POST /v1/users/me/briefs/{id}/opened?via=inapp`
  - `GET /v1/users/me/brief-preferences`
  - `PATCH /v1/users/me/brief-preferences`
  - `POST /v1/users/me/brief-unsubscribe`
- `DailyBriefRow` JSON shape — unchanged. **Read-on:** the
  `items[i].extra` object now carries two new keys (`trigger_kind`,
  `severity`) which the FE can use to render a per-event icon. Both
  fields are optional; absent on legacy daily-batch rows.

---

## What you need to change (4 things)

### 1. Replace day-group headers with relative timestamps

**File:** `apps/workspace/src/components/workspace/Briefs.tsx` —
`groupByDay()` function (around lines 93–118).

The existing UI buckets briefs under "Today" / "Yesterday" / "May
10". Under event-triggered emission, the day boundary loses meaning
— a user can have 2 events at 11pm and another at 1am the next day,
which the calendar splits into two days but reads as the same
session of work to the user.

**Change:** drop the day-grouping. Render each brief with a relative
timestamp ("2h ago", "yesterday at 3pm", "3 days ago"). One flat
list, newest first. Keep the existing frontend list-row React
component (BriefRow in apps/workspace) unchanged; only the wrapper changes.

### 2. Cap the unread badge at "9+"

**File:** `apps/workspace/src/components/workspace/WorkspaceSidebar.tsx`
— badge computation around lines 191–193 / 532–537.

Today: numeric count of unopened briefs in the last 14.

Under events, a user who steps away for a quiet weekend may return
to a 5–8 backlog without anything being wrong. To keep the badge
glanceable, **show "9+" once the count exceeds 9** instead of a
literal "12" or "15". The underlying count stays accurate; only the
display caps.

```tsx
const display = unreadCount > 9 ? '9+' : String(unreadCount);
```

No semantic change to the count itself.

### 3. Rename the unsubscribe button to "Pause briefs"

**File:** `apps/workspace/src/components/workspace/Briefs.tsx` —
PreferencesPanel (around lines 693–697).

Today: a destructive-styled "Unsubscribe" button that calls
`POST /v1/users/me/brief-unsubscribe`. Daily-mode framing.

Under event-triggered, the button reads better as a pause control —
the user is saying "I don't want even high-signal events right now,"
not "this is spam." Wire stays the same; copy + visual weight change:

- Label: "Pause briefs"
- Style: secondary button (not destructive)
- Helper text below: "You can re-enable any time from this panel.
  Cyrenza will resume sending briefs only when something material
  happens (deadline, watcher fire, blocked matter resolved,
  reviewer-flagged issue)."

The endpoint remains `POST /v1/users/me/brief-unsubscribe`. No
backend change.

### 4. Update the materiality slider helper text

**File:** `apps/workspace/src/components/workspace/Briefs.tsx` —
PreferencesPanel materiality section (around lines 667–689).

Today: a 1–10 slider labelled as a "materiality floor" with no
explanation of what scale means.

Under event-triggered, the slider is the **per-event severity
threshold** — 1 means "tell me everything," 10 means "only the
loudest." Backend defaults severities per trigger:

| Trigger kind | Default severity |
| --- | --- |
| `deadline_imminent` (deadline within 48h) | 8 |
| `watcher_fired` (high-confidence watcher) | 7 |
| `reviewer_blocking` (artifact reviewer flagged blocking) | 7 |
| `matter_unblocked` (blocker on a matter resolved) | 4 |

Recommended slider helper text:

> Set how loud something must be before Cyrenza pushes a brief.
> **5** is the default — you'll see deadlines, high-confidence watcher
> firings, and reviewer-flagged issues, but not routine matter
> updates. **8+** keeps you to deadlines and reviewer-blocking only.
> **2** sends you nearly everything material.

No backend change needed; the slider already PATCHes `materiality_floor`
and emit_brief_event reads it on every event.

---

## What the new SSE / persistence shape looks like

Each brief now carries `trigger_kind` and `severity` on its first
item's `extra` object:

```json
{
  "id": "b-abc-123",
  "tenant_id": "...",
  "user_id": "...",
  "headline": "Deadline approaching — Q4 Audit Plan",
  "items": [
    {
      "kind": "watcher_firing",
      "title": "Q4 Audit Plan",
      "summary": "Deadline in 1 day: Q4 Audit Plan submission",
      "source_id": "firing-uuid",
      "delta": "new",
      "extra": {
        "trigger_kind": "deadline_imminent",
        "severity": 8,
        "watcher_id": "...",
        "firing_severity": "high"
      }
    }
  ],
  "delivery_status": {"inapp": {"status": "sent", "detail": {}}},
  "generated_at": "2026-05-10T14:32:00Z",
  "opened_at": null,
  "opened_via": null
}
```

**Optional FE polish:** render a per-`trigger_kind` icon on the
brief row:

| `trigger_kind` | suggested icon |
| --- | --- |
| `deadline_imminent` | `Calendar` (red) |
| `watcher_fired` | `Bell` (amber) |
| `matter_unblocked` | `CheckCircle` (green) |
| `reviewer_blocking` | `AlertOctagon` (red) |

If the field is absent (legacy daily rows), fall back to the
generic Bell icon you use today.

---

## Backwards compatibility

- **No migration.** Existing `DailyBriefRow` rows still load and
  render. They just don't have `trigger_kind` / `severity` on
  `extra`.
- **No endpoint break.** Every endpoint signature is preserved.
- **No new FE state.** The store doesn't need new fields; the
  existing `Brief` type already accepts arbitrary `extra` on items.
- **Auto-snooze still applies.** Five consecutive unopened briefs
  still snoozes the user for seven days. Under daily this fired
  after a week of unread briefs; under events it fires after five
  ignored alerts. We expect this to read as appropriate friction
  — if a user ignores five high-signal pushes, they don't want them.

## Rollback

If event-mode produces unintended behaviour (e.g. backlog grows too
fast), the rollback is a one-line scheduler patch in
`cyrenza/scheduler/runner.py` — re-enable the disabled daily-cron
block. Both code paths remain in the tree for one release cycle.

## Questions / requests

If the FE wants to test rendering before backend events fire,
admins can manually trigger one via `run_for_user` in the existing
`scheduler/daily_brief.py` (still callable). Can wire that into an
admin endpoint if it would help — let me know.
