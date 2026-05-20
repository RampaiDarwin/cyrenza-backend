# How Cyrenza's Dynamic Agents Work

Cyrenza agents don't just answer when you ask. They keep the engagement live between your touches — reading new vault uploads, watching for deadlines, resolving blockers as upstream work lands, and surfacing only the changes that actually move the matter forward. This guide explains what that means in practice, what triggers a proactive update, what *won't* trigger one, and the controls you have over the channel.

We call this **dynamic agents**. The shorter way to say it: senior practitioners notice things between meetings. Junior tools wait to be asked. Cyrenza is a senior tool.

---

## The unit of work: a matter

Every engagement Cyrenza tracks for you — a litigation file, a deal, a property listing, a client engagement, a project, an underwriting case — is a **matter**. The terminology adapts to your industry (legal calls them *matters*, finance calls them *deals*, real estate calls them *properties* or *listings*, consulting calls them *engagements*) but the object is the same: a persistent context the agents reason against.

A matter has:

* A **summary** — the agent's current read on where things stand
* A **next planned move** — what the agent thinks should happen next
* **Open items** — things in flight (drafting, review, follow-up)
* **Blockers** — things the agent can't move past without input
* **Upcoming deadlines** — anything time-sensitive
* **A history of decisions** — what's been agreed and why

You see this on the matter page and at the top of any chat that's anchored to that matter. The agent reads it before it answers.

---

## What can wake the agent

Five kinds of events can trigger an agent to think about a matter without you starting a conversation:

1. **A vault upload to the matter folder.** New document arrives → agent reads it, decides if it changes anything in the matter state, and updates the workplan. Most uploads result in a *silent update* (the matter summary refreshes; you weren't interrupted).

2. **A connector sync delivering matter-relevant data.** A new bank statement, a new court filing, a new market data point, a CRM update — anything piped in through a Cyrenza connector that mentions the matter.

3. **A watcher firing.** You set up a watcher (e.g. "tell me if rates move 25bp" or "flag any new SEC filing for ACME Corp") — when the watcher fires, the agent evaluates whether the firing is material to one of your active matters.

4. **A deadline approaching.** Anything in the matter's `upcoming_deadlines` list within ~48 hours triggers a re-evaluation. The agent doesn't surface every deadline (you put it there; you know about it) — it surfaces *changes* in deadline-related state.

5. **A delegation completing.** When one specialist agent consults another (litigation consults corporate, credit consults markets), the consultation's completion can update the matter — and that update may be worth surfacing.

---

## What the agent decides to do with what it learns

Every async cycle ends with a single decision, made by the **initiative decider**. There are five outcomes, in order of how much they intrude on your day:

* **Silent update** — the matter state changed; nothing for you to act on. This is the default. Most cycles land here.

* **Queued for daily brief** — useful but not urgent. Goes into your morning summary alongside other matter movements.

* **Surfaced now** — you genuinely need to know now. The decider has a high bar for this: a blocker just resolved with a deadline approaching; new information that materially changes the recommended path; an adverse change in the matter; a decision that needs revisiting based on what just landed.

* **Escalated** — the agent thinks this needs a human or another specialist. Compliance issues, partner-level decisions, beyond-scope questions.

* **Parked** — the decider deferred the call (you're in your configured quiet hours; the daily message cap has been reached; the matter is paused). Nothing's lost — it'll be re-evaluated.

The decider is **biased toward silence by design**. Spam is the failure mode of every proactive system; senior practitioners notice when a tool wakes them unnecessarily, and they thank the tool that doesn't. Most cycles end in silent update, and that's correct.

---

## What you'll actually see

When the agent surfaces something, it shows up in three places — you choose which channels to use per matter:

* **In-app inbox**, if you're a regular Cyrenza user. A small badge; you click in, read what changed, and acknowledge.

* **Email**, with a single-click unsubscribe per matter and a one-click "show me the matter" deep link.

* **Slack**, posted to a channel you've configured. One message per surface, no threading noise.

* **Next-conversation drop-in**, if you start a chat about that matter — the surface appears at the top of the conversation as a context primer rather than as a separate notification.

The same item never goes to multiple channels at once. The decider picks one based on urgency.

The **daily brief** rolls up everything from the past 24 hours that didn't warrant interrupting you — silent updates worth knowing about, deadlines you should be aware of, matter movements. One email at the time you choose.

---

## The controls you have

**Per matter** — open any matter, hit the settings menu:

* **Async work on / off.** Default on. When off, the matter goes static: no async cycles, no proactive surfaces. Your chat with the agent still works; the workplan only updates when you write to it.

* **Proactive surfacing on / off.** When off, async cycles still run (the agent stays current on matter state), but nothing surfaces — every decision lands as silent. Useful when a matter's in a "do not disturb" phase.

* **Daily message cap.** Default 5 surfaces per day per matter. Lower it for noise-sensitive matters; raise it for fast-moving ones. Hitting the cap demotes any further surfaces for the day to the daily brief.

* **Quiet hours.** UTC start / end window during which non-urgent surfaces are deferred. Urgent signals (blocker added, deadline within 48h) override quiet hours.

**Per user** — your account settings:

* **Default channels.** Pick in-app, email, Slack, or any combination.

* **Daily brief time.** When the brief lands.

* **Snooze a surface.** When a surface arrives, you can snooze it — same matter, same change, comes back in N hours.

**Tenant-wide** — admin settings:

* **Async-work budget.** Per-tenant LLM-spend ceiling for async cycles, separate from chat budget. View real spend at the admin dashboard or via `/v1/admin/async-work/cost`.

* **Drift dashboards.** Surface rate, auto-dismiss rate, per-matter surface counts. If a matter is being noisy, you can see it before users start complaining.

---

## What the agent will *not* do

* **It won't draft, file, send, or commit on your behalf without you asking.** Async cycles are for *maintaining state* — closing items that are now done, recording decisions that have been made, surfacing changes — not for taking irreversible action. Drafting and substantive work still happen in chat.

* **It won't surface every change.** The decider's bias is silence. A vault upload that doesn't move the matter forward gets a silent update, not a notification.

* **It won't surface inside your quiet hours unless it's urgent.** Blockers added and deadlines within 48 hours override quiet hours; routine updates don't.

* **It won't burn through the daily cap on low-value updates.** Hitting cap demotes further updates to the daily brief — you keep getting state, you don't get spam.

* **It won't loop on itself.** Each async cycle has hard time and cost ceilings. A matter that triggers itself in a loop hits the daily cap quickly and pauses.

* **It won't talk over chat.** When you're actively chatting with the agent on a matter, the chat path takes precedence. Proactive surfaces queue and show up at the top of your next message thread, not as interruptions mid-conversation.

---

## How to read what just happened

When a surface arrives, the message answers four questions:

1. **What changed?** One line, plain language.
2. **Why does it matter?** What downstream action this affects.
3. **What do you need to do, if anything?** Often nothing.
4. **What's the supporting evidence?** Citation links into the matter's vault and prior artifacts (`[FIRM:...]`, `[PROV:...]`).

You'll see those four pieces in every proactive message. If a surface skips one of them, that's a quality issue — flag it via the dismiss feedback so we can tune the decider.

---

## The model in one sentence

**Matters are persistent state. Triggers are external events that change the state. The decider chooses whether the state-change is worth your attention. Most aren't, and the agent stays quiet — that's the feature, not the bug.**

---

## Common questions

**Q: Will this generate billing surprises?** No. Async-work has a per-tenant budget gate that's separate from chat. You can see real spend at the admin dashboard, and the tenant-level daily-spend ceiling kicks in before runaway loops can damage the bill.

**Q: Can I review what the agent decided and why?** Yes. The audit log endpoint at `/v1/admin/async-work/decisions` shows every decision the decider made, including the reason. Operators can spot patterns before users do.

**Q: Can I roll back a workplan change the agent made?** Workplans are append-with-revision-bump — there's no destructive overwrite. To correct a change, the agent (or you, via chat) writes a corrective update. The history stays intact.

**Q: What if I want the agent quieter on one matter and louder on another?** Configure per matter. Daily caps, quiet hours, and surfacing on/off are all matter-level. The defaults are sensible; the controls are precise.

**Q: How does this interact with ethical walls?** Walls are enforced at retrieval time on every async cycle — the agent reading a matter never sees content from a walled-off entity for that user. The decider, the sub-task runner, and the surface delivery channels all honor the wall set in real time.

**Q: My vault is huge. Is the agent reading the whole thing every cycle?** No. Each cycle reads a bounded context bundle: the matter's current workplan, the trigger payload, a few recent artifacts. Cost stays in the few-cents range per cycle by design.

---

## Want to know more

* **Operator dashboards** — `/v1/admin/async-work/queue`, `/v1/admin/async-work/dlq`, `/v1/admin/async-work/decisions`, `/v1/admin/async-work/drift`, `/v1/admin/async-work/cost`. All admin-only; tenant-scoped.
* **API surface for matters** — `/v1/matters`, `/v1/matters/{id}`, `/v1/matters/{id}/workplan`, `/v1/matters/{id}/conversations`, `/v1/matters/{id}/proactive-messages`. Full read access for admins; per-user access for matters they're authorized on.
* **Architecture deep-dive** — `docs/architecture/phase_h_dynamic_workers.md` (engineering reference).
* **Operations** — runbooks for the four production-incident classes are at `docs/runbooks/`: async-work outage, decider drift, workplan corruption, multi-agent coordination failure.
