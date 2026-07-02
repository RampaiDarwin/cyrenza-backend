# Phase H — Dynamic Workers

**Status:** plan / not implemented.
**Estimated scope:** 8–10 weeks of focused engineering. Dependent on the May 2026 voice + working-log work having shipped, which it has.
**Owns:** the shift from "LLM-with-tools that responds to prompts" to "professional worker that holds an ongoing engagement."
**One-line:** make Cyrenza agents act like associates with a workplan, not chatbots with a context window.

---

## 0. Why this exists

Cyrenza agents today are structurally **request/response systems**. The user sends a prompt, the agent runs a single SSE turn, the agent goes back to sleep. Across sessions, memory recall reconstitutes context, but the agent itself has no ongoing engagement, no workplan, no clock, no initiative, no cross-conversation matter view, and no async work between turns.

A real associate at Cravath working on Aurora's Cabrera reserve question over a week:

* Negotiates scope before working ("SAO-grade or management view?")
* Sequences the work across days ("file review today, counsel call tomorrow, draft Wednesday")
* Goes away and comes back when blockers resolve ("counsel sent the budget at 6pm — here's the bridge")
* Initiates without being prompted ("Cabrera deposition got moved — changes the runway")
* Escalates when stuck ("looping in tax")
* Maintains a workplan they revisit
* Reads the deadline ("closing is Friday, this is urgent")
* Knows when to stop ("parking until counsel responds")

We do none of these things today. Phase H closes that gap. The unit of dynamic work becomes the **matter**, not the conversation.

This is the difference that separates "sophisticated LLM" from "professional worker," and it's the architectural shift that keeps Cyrenza ahead of Harvey/Hebbia/Legora as they all converge on similar voice + tool-use baselines.

---

## 1. Mental model

**Today:** Conversation is the unit of work. Agent state is recalled from memory. Tools execute in-turn. Async work doesn't exist. The agent is a function: `(prompt, context) -> response`.

**Phase H:** Matter is the unit of work. Each matter has a *workplan* (open items, blockers, decisions, deadlines, assigned agent). Conversations are touchpoints with the matter. The agent maintains the workplan across turns and does work *between* user prompts when triggers warrant it. The agent is a worker: persistent goals, async execution, initiative.

**Three primitives, in order of dependency:**

1. **`Matter`** — first-class entity that spans conversations. *("Project Triton — Polaris acquisition")*
2. **`MatterWorkplan`** — the agent's view of the matter at any moment. Open items, blockers, decisions, deadlines, last touch, next planned move.
3. **Async work loop** — supervised background tasks fired by triggers (vault upload, connector sync, watcher firing, deadline proximity), driven by initiative-decision logic that decides whether to act, escalate, or park.

The rest of the architecture (cross-conversation matter view, multi-agent coordination, proactive surfacing) hangs off these three.

---

## 2. Goals + non-goals

### Goals

* Agents maintain coherent state across 5+ turns on the same matter without the user re-explaining context
* Agents proactively surface matter updates when material things change (deadline approach, new file, blocker resolved) — without spamming
* Agents do useful work between user-facing turns (e.g., extract overnight, ingest connector data, refresh comp set)
* Cross-conversation matter view: any agent picking up a matter sees its full state, not just the current thread
* Multi-agent coordination: when one agent delegates to another, the work is tracked, scheduled, and rolls up to the parent matter
* Customer-side controls: tenants and individual users can pause / disable async work per matter, set quiet hours, set initiative thresholds

### Non-goals

* **Not autonomy.** Agents don't take production actions (sign contracts, send emails to opposing counsel, transfer money) without explicit user approval. Initiative is about *informing* and *preparing*, not *acting*.
* **Not multi-day reasoning chains.** The agent doesn't think for 8 hours straight. Async work is composed of short, bounded, tool-using sub-tasks.
* **Not a workflow engine replacement.** The existing workflows system (saved procedures users invoke) stays. Phase H is about ongoing matter engagement, which is a different abstraction.
* **Not removing the conversation layer.** Conversations remain the primary surface. Phase H sits underneath conversations as state that they read from + write to.

---

## 3. Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                         Conversations (existing)                 │
│   user prompts → agent SSE turn → tool calls → response          │
└───────────────┬──────────────────────────┬───────────────────────┘
                │                          │
                ▼                          ▼
       ┌──────────────────┐       ┌────────────────────────┐
       │ MatterWorkplan   │◄──────┤ Initiative Decider     │
       │ (state per       │       │ (LLM-driven; decides   │
       │  matter)         │       │  whether to act,       │
       │                  │       │  escalate, park,       │
       │  open_items[]    │       │  or message user)      │
       │  blockers[]      │       └────────────┬───────────┘
       │  decisions[]     │                    │
       │  deadlines[]     │                    │
       │  next_move       │                    ▼
       └────────┬─────────┘       ┌────────────────────────┐
                │                 │  Async Work Loop       │
                │                 │  (supervised tasks     │
                │                 │   fired by triggers)   │
                │                 └────────────┬───────────┘
                │                              │
                ▼                              ▼
┌──────────────────────────────────────────────────────────────────┐
│                         Trigger Sources                          │
│   • Vault upload to matter folder                                │
│   • Connector sync delivers new data                             │
│   • Watcher fires for this matter                                │
│   • Deadline within proximity threshold                          │
│   • Cross-agent delegation completes                             │
│   • Time-based (daily check-in on stale matters)                 │
│   • Cross-conversation event (user touches related conversation) │
└──────────────────────────────────────────────────────────────────┘

           Communication channels (when agent decides to surface):
           • In-app notification → Daily Brief inbox
           • Drop-in to next conversation as "while you were away..."
           • Email / Slack via existing delivery infra
           • Standalone "Agent update" message in matter's primary thread
```

**Read order during a user turn:** the agent loads `MatterWorkplan` first (single query keyed on entity_id), then conversation history, then tools. The workplan is part of the system prompt context — the agent reads "here's where we are on this matter" before answering.

**Write order:** at end of turn, the agent updates the workplan (open items, decisions made this turn, blockers resolved/added, next move). Update is atomic per matter.

**Async work order:** trigger fires → claim work via Redis → load workplan → run a bounded sub-task (≤ 60s tool budget, ≤ 1 LLM call beyond initiative decider) → update workplan → optionally surface to user via initiative decider.

---

## 4. Schema

Five new tables. All RLS-enforced by `tenant_id`. Migrations in dependency order.

### 4.1 `matter` — first-class matter entity

The unit of dynamic work. Today, `entity_type` + `entity_id` columns on memory / vault / artifact rows reference matters by string. Phase H promotes that to a real entity.

```python
class MatterRow(Base):
    __tablename__ = "matters"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    workspace_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)

    # Entity identity — preserves the existing entity_type / entity_id contract
    # used across memory, vault, walls, etc.
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
        # 'matter' | 'deal' | 'property' | 'engagement' | 'client' | 'project'
    entity_id: Mapped[str] = mapped_column(String(120), nullable=False)
        # firm-supplied stable id, e.g., 'project-triton', 'aurora-2024-cabrera'
    name: Mapped[str] = mapped_column(String(200), nullable=False)
        # human-readable, e.g., 'Project Triton — Polaris acquisition'

    # Assignment + lifecycle
    assigned_agent_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
        # primary worker; null = unassigned (matter exists but no agent owns it)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default='active')
        # 'active' | 'paused' | 'closed' | 'archived'
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default='normal')
        # 'low' | 'normal' | 'high' | 'urgent'
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Async-work controls (per-matter customer-side knobs)
    async_work_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    proactive_surfacing_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    quiet_hours_start_utc: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0-23
    quiet_hours_end_utc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_proactive_messages_per_day: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    # Touchpoints
    last_user_touch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_agent_touch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_proactive_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at, updated_at: standard
    __table_args__ = (
        UniqueConstraint('tenant_id', 'entity_type', 'entity_id', name='uq_matter_entity'),
        Index('ix_matter_tenant_status', 'tenant_id', 'status'),
        Index('ix_matter_assigned_agent', 'tenant_id', 'assigned_agent_id', 'status'),
    )
```

### 4.2 `matter_workplan` — the agent's view of the matter

One row per matter. The agent reads this at the start of every turn and writes back at the end. State is "soft" — the agent re-validates as it works.

```python
class MatterWorkplanRow(Base):
    __tablename__ = "matter_workplans"

    matter_id: Mapped[str] = mapped_column(String(36), ForeignKey("matters.id"), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)

    # The agent's narrative state — short prose, not a structured tree.
    # Re-generated each turn the agent touches the matter; not appended to.
    summary: Mapped[str] = mapped_column(Text, nullable=False, default='')
        # 1-paragraph "where this matter stands right now"

    next_planned_move: Mapped[str] = mapped_column(Text, nullable=False, default='')
        # 1-2 sentences on what the agent plans to do next when work resumes

    open_items: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
        # list of {item_id, description, status, blocker_id, deadline, owner, priority}
        # status: 'open' | 'blocked' | 'in_progress' | 'done' | 'parked'

    blockers: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
        # list of {blocker_id, description, since, expected_resolution, source}
        # source: 'awaiting_user' | 'awaiting_external' | 'awaiting_delegation' | 'awaiting_data'

    decisions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
        # list of {decision_id, decision, rationale, made_at, made_by}
        # capped at 50; older decisions roll into `summary` and drop out

    upcoming_deadlines: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
        # list of {deadline_id, what, when_utc, source}

    artifacts_produced: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
        # list of {artifact_id, title, format, produced_at}; capped at 20 most recent

    delegated_work: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
        # list of {delegation_id, to_agent_id, sub_question, status, started_at}
        # bridges into multi-agent coordination

    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
        # incremented on every write — used for optimistic locking

    created_at, updated_at: standard

    __table_args__ = (
        Index('ix_workplan_tenant', 'tenant_id'),
    )
```

**Optimistic locking:** every write reads `revision`, computes the new state, writes back with `WHERE revision = old_revision`. If a concurrent turn beat us, retry the read-merge-write cycle once with a Haiku-tier merge call ("here's the prior state, here's my proposed update, here's the concurrent update that beat me — produce the merged state"). If retry also conflicts, log and ship the user turn anyway with the older state.

### 4.3 `agent_initiative_decision` — log of the agent's "reach out / don't" choices

Every async work cycle logs whether the agent decided to surface to the user. Audit trail for tuning the initiative model and customer-facing transparency.

```python
class AgentInitiativeDecisionRow(Base):
    __tablename__ = "agent_initiative_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    matter_id: Mapped[str] = mapped_column(String(36), ForeignKey("matters.id"), nullable=False, index=True)

    trigger_kind: Mapped[str] = mapped_column(String(40), nullable=False)
        # 'vault_upload' | 'connector_sync' | 'watcher_firing' | 'deadline_proximity'
        # | 'delegation_complete' | 'time_based' | 'cross_conversation'
    trigger_payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    work_done_summary: Mapped[str] = mapped_column(Text, nullable=False, default='')
        # what the agent did during the async cycle — for audit

    decision: Mapped[str] = mapped_column(String(20), nullable=False)
        # 'surfaced_now' | 'queued_for_brief' | 'silent_update' | 'escalated' | 'parked'
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False, default='')

    surfaced_via: Mapped[str | None] = mapped_column(String(20), nullable=True)
        # 'in_app' | 'email' | 'slack' | 'next_conversation' | null

    created_at: standard
    __table_args__ = (
        Index('ix_initiative_matter_created', 'matter_id', 'created_at'),
    )
```

### 4.4 `async_work_queue` — durable work queue for matters

Phase H's work queue. Triggers enqueue items; workers claim them via Redis, persist progress here.

```python
class AsyncWorkQueueRow(Base):
    __tablename__ = "async_work_queue"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    matter_id: Mapped[str] = mapped_column(String(36), ForeignKey("matters.id"), nullable=False, index=True)
    agent_id: Mapped[str] = mapped_column(String(64), nullable=False)

    trigger_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    trigger_payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default='queued')
        # 'queued' | 'claimed' | 'in_progress' | 'done' | 'failed' | 'parked'
    claimed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
        # worker pod / process id
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    initiative_decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
        # FK to agent_initiative_decisions when the cycle completes

    created_at, updated_at: standard
    __table_args__ = (
        Index('ix_queue_status_created', 'status', 'created_at'),
        Index('ix_queue_matter', 'matter_id', 'status'),
    )
```

### 4.5 `matter_conversation_link` — cross-conversation matter view

Many-to-many: matters touched by conversations. Lets us answer "what conversations touched Project Triton?" and "what matter is this conversation about?" without parsing message text.

```python
class MatterConversationLinkRow(Base):
    __tablename__ = "matter_conversation_links"

    matter_id: Mapped[str] = mapped_column(String(36), ForeignKey("matters.id"), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("conversations.id"), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)

    first_touched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_touched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    touch_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __table_args__ = (
        Index('ix_link_matter_last', 'matter_id', 'last_touched_at'),
        Index('ix_link_conversation', 'conversation_id'),
    )
```

### 4.6 RLS

All five tables get RLS policies on `tenant_id`. Migrations in CI's `@pytest.mark.real_db` suite assert policy presence.

---

## 5. The async work loop

`cyrenza/workers/matter_async_loop.py` (new module).

### 5.1 Trigger sources + how they enqueue

| Trigger | Source | Enqueue path |
|---|---|---|
| Vault upload to matter folder | `routers/vault.py` upload handler | After file persists, look up matter by folder ownership; enqueue `vault_upload` work |
| Connector sync delivers new data | `connectors/sync_engine.py` post-sync hook | After sync, enqueue `connector_sync` per matter touched |
| Watcher fires for matter | `watchers/engine.py` firing path | Existing watcher firing path adds enqueue step |
| Deadline within proximity | `scheduler/runner.py` time-based scan | Daily scan: for every matter with `upcoming_deadlines.when_utc < now+48h`, enqueue `deadline_proximity` |
| Cross-agent delegation completes | `tools/delegate_agent.py` post-call | After consultation result lands, enqueue `delegation_complete` on the parent matter |
| Time-based stale-matter check | `scheduler/runner.py` daily | For every active matter with `last_agent_touch_at < now - 7d`, enqueue `time_based` (daily-brief candidate) |
| Cross-conversation event | `pipeline/stream.py` post-turn | Whenever a turn touches a matter, optionally fire a "related conversation just touched this matter" trigger on related matters |

Enqueue is fire-and-forget via `task_manager.spawn` — the trigger handler doesn't block on the work executing.

### 5.2 Worker — claim + execute

```python
async def matter_async_worker_tick():
    """Runs every 60 seconds. Claims up to N items, executes each."""
    items = claim_work(max_items=settings.matter_async_concurrency)  # default 8
    for item in items:
        spawn(name=f"matter_async:{item.id}", coro=execute_work_item(item))


async def execute_work_item(item: AsyncWorkQueueRow):
    matter = await load_matter(item.matter_id)
    if not matter.async_work_enabled or matter.status != 'active':
        mark_parked(item, reason="matter_disabled_or_inactive")
        return

    # Check tenant-level async-work budget — same gate as preflight on chat
    if not await async_budget_check(tenant_id=matter.tenant_id):
        mark_parked(item, reason="async_budget_exhausted")
        return

    workplan = await load_workplan(matter.id)

    # Run the bounded sub-task. Tool budget capped at 60s; max 1 LLM call
    # beyond the initiative decider; max 5 tool calls.
    result = await run_async_subtask(
        matter=matter,
        workplan=workplan,
        trigger=item.trigger_kind,
        trigger_payload=item.trigger_payload,
    )
    # result includes: workplan_updates, new_artifacts, new_decisions,
    #                  proposed_user_message (or None)

    # Apply workplan updates atomically (optimistic locking)
    await update_workplan(matter.id, result.workplan_updates)

    # Hand to initiative decider
    decision = await decide_initiative(
        matter=matter, workplan=workplan, result=result,
    )
    await record_initiative_decision(item, decision)

    if decision.action == 'surfaced_now':
        await deliver_proactive_message(
            matter=matter,
            channel=decision.channel,
            message=result.proposed_user_message,
        )
    elif decision.action == 'queued_for_brief':
        await enqueue_for_daily_brief(matter, result.proposed_user_message)
    # silent_update / escalated / parked: nothing to surface

    mark_done(item, initiative_decision_id=decision.id)
```

### 5.3 Bounds on async work

* **≤ 60s wall-clock per work item** (enforced by `asyncio.wait_for`)
* **≤ 5 tool calls per work item**
* **≤ 1 LLM call per work item** beyond the initiative-decider call
* **Per-tenant async-work budget** separate from chat budget — defaults to `min(chat_daily_cap × 0.10, $50/day)`. Tenant admins can raise.
* **Per-matter rate limit** — at most 1 async cycle per matter per 5 minutes (debounce)

### 5.4 Cancellation + cleanup

* Workplan locks released on completion / failure / pod restart (Redis claim TTL = 90s)
* Failed items retry with exponential backoff: 1m, 5m, 30m
* Items beyond `max_attempts` move to a DLQ (`async_work_queue` with `status='failed'`) — admin endpoint surfaces these

---

## 6. The initiative decider

Single LLM call that decides what to do at the end of every async work cycle. The most important new component in Phase H.

### 6.1 Inputs

* The matter's `MatterWorkplan` (before this cycle)
* Trigger kind + payload
* Sub-task result (what was done, what changed)
* Recent `agent_initiative_decision` rows for this matter (last 10)
* Per-matter / per-user controls (quiet hours, max-per-day, surfacing-enabled flag)
* Current time vs quiet hours window

### 6.2 Outputs

```python
@dataclass
class InitiativeDecision:
    action: Literal['surfaced_now', 'queued_for_brief', 'silent_update',
                    'escalated', 'parked']
    reason: str  # one-sentence rationale
    channel: Literal['in_app', 'email', 'slack', 'next_conversation'] | None
    message: str | None  # the user-facing message if surfaced
    confidence: float  # 0-1, for tuning the model later
```

### 6.3 Decision criteria (in the LLM's prompt)

The decider's system prompt specifies:

* **Surface now (high bar)** — the user genuinely needs to know now. Examples:
  - A blocker the agent flagged earlier just resolved AND there's a downstream action the user must take
  - A deadline within 48h has new information that changes the path
  - A material adverse change in the matter (new key party, regulatory event, document discovered)
  - The user's prior decision needs revisiting based on new information
* **Queue for daily brief** — useful but not urgent. The user should know but doesn't need to interrupt their day. Examples:
  - Completed work that's available when needed (e.g., refreshed comp set is ready)
  - Routine update with no required user action
  - Matter status change that's informational
* **Silent update** — workplan changed but nothing for the user. Examples:
  - Vault upload that didn't change the substantive picture
  - Connector sync with no new material data
  - Routine deadline reminder where the agent has already drafted the response
* **Escalated** — the agent needs human (or another agent) attention. Examples:
  - Compliance issue surfaced
  - Beyond the agent's licensed scope
  - Blocker requires partner-level decision
* **Parked** — re-evaluate later. Examples:
  - Quiet hours active and not urgent
  - Daily message cap hit
  - Matter paused

### 6.4 Why an LLM, not rules

A rules engine ("if vault upload + matter active + not quiet hours → surface") will spam users. The decider needs to weigh whether the change is *material*, whether the user actually wants to know now vs later, and whether the timing is right. That's judgment, and it's what LLMs are good at when the call is bounded.

Tier: standard (Haiku-class). Cost target: ~$0.005 per call. With ≤ 5 async cycles per matter per day on a busy matter, this is ~$0.03/matter/day. At 1000 active matters per tenant, ~$30/day per tenant — within the async-work budget envelope.

---

## 7. Cross-conversation matter view

A small query layer that gives any agent working on a matter the full state across every conversation that touched it.

### 7.1 New helper

A proposed `matter_view` helper under `cyrenza/memory/` (not yet created):

```python
async def load_matter_view(
    matter_id: str, *, tenant_id: str, db: AsyncSession,
    max_conversations: int = 5,
    max_artifacts: int = 10,
    max_memories: int = 20,
) -> MatterView:
    """Return a compact view of everything we know about this matter:
    - workplan (current state)
    - recent conversations that touched it (with last-message snippets)
    - artifacts produced for it (with citations)
    - top memories scoped to this entity
    - delegated work in flight
    """
```

Returns a structured object the system prompt assembler reads. Renders a short `## MATTER STATE` block in the prompt the agent reads as it loads.

### 7.2 What the agent sees

When a user prompts an agent on Project Triton, the agent's system prompt now includes (when matter scope detected):

```
## MATTER STATE — Project Triton (Polaris acquisition)

Status: active. Workplan revision 47. Last user touch 2026-05-08.

Open items (4):
  - Reserve memo for Cabrera: blocked on outside-counsel defense budget (since 5d)
  - Working capital methodology reconciliation: in_progress
  - Northgate haircut treatment: in_progress (assigned to credit risk specialist)
  - Triangulated valuation: blocked on management forward forecast

Recent decisions (3):
  - 2026-05-07: held indemnity cap at 1× purchase price (rationale: matches firm
    pattern across 4 prior SaaS deals)
  - 2026-05-06: workforce review — exempt classification likely defensible
  - 2026-05-05: opted to retain $25K SIR on auto liability rather than first-dollar

Upcoming deadlines (2):
  - SPA signing: 2026-05-22 (12 days)
  - Cabrera mediation: 2026-06-15 (36 days)

Recent artifacts (5): [list with [FIRM:...] markers for the agent to cite]

Delegated work in flight: [Cy Restructuring Counsel — bankruptcy treatment of
the convertible note, started 2026-05-09]
```

This is the difference between an agent that has memory recall and an agent that has *worked on the matter*.

---

## 8. Multi-agent coordination

Phase H's delegate-and-track model.

### 8.1 Today

`delegate_to_agent` is in-turn. Calling agent fires the tool, receiving agent runs a mini-loop, returns answer, calling agent incorporates it. The whole thing happens in one user-facing turn. There's no concept of "I delegated this; come back to me when it's done."

### 8.2 Phase H

Delegations become first-class workplan items:

* Calling agent enqueues delegation as a `delegated_work` entry on the matter's workplan
* Receiving agent runs async (potentially across multiple work items)
* Receiving agent's output rolls back into the parent workplan
* Initiative decider on the parent matter decides whether to surface "the restructuring specialist got back to us — here's the answer" to the user

### 8.3 Concretely

```python
# In delegate_to_agent.py, when called from an in-turn user-facing context:
# (existing behaviour preserved — synchronous mini-loop)

# In delegate_to_agent.py, when called from an async work cycle:
# Enqueue the receiving agent as a separate async work item;
# parent work item completes; receiving agent processes; on completion,
# fires `delegation_complete` trigger which re-enqueues the parent matter
# for an integration cycle.
```

This makes "loop in tax" actually behave like "loop in tax" instead of "ask tax synchronously in 90 seconds."

---

## 9. Customer-facing surfaces

### 9.1 In-app

* **Matter dashboard** (new): per-matter view showing workplan, open items, blockers, deadlines, recent activity. The user sees what their agent is working on.
* **Notification panel** (existing, extend): proactive surfaces land here as items the user can act on or dismiss.
* **In-conversation drop-in** (new): when a user opens a conversation tied to a matter that had async work since their last visit, render an inline "Update from your agent: …" block at the top of the new turn.

### 9.2 Daily Brief integration

`scheduler/brief_composer.py` extends to read from `agent_initiative_decision` rows where `decision='queued_for_brief'`. The brief assembles "non-urgent matter updates" alongside the existing watcher firings.

### 9.3 Admin controls

* **Per-tenant async-work budget** in the admin quotas surface
* **Per-matter pause** for compliance / litigation hold scenarios
* **Initiative-decision audit log** in the admin debug surface — for customer escalations

### 9.4 User controls

* **Per-user quiet hours** (extends `auth.preferences`)
* **Max proactive messages per day** (defaults to 3, user-tunable)
* **Per-matter "pause async work"** toggle in the matter dashboard
* **One-click unsubscribe** from a specific matter's proactive surfaces (matches Daily Brief unsub pattern)

---

## 10. Migration / rollout plan

Eight-week phased rollout. Default-on for new tenants from day one; opt-in for existing tenants for the first 30 days.

### Week 1–2 — Schema + matter primitive

* Migrations 074–078 ship: `matters`, `matter_workplans`, `agent_initiative_decisions`, `async_work_queue`, `matter_conversation_links`. RLS on all five.
* `cyrenza/matters/` new module: `matter_resolver` (entity_type+entity_id → matter row, idempotent create), `workplan_loader`, `workplan_writer` (with optimistic locking).
* Backfill: scan existing memory rows + vault folders + entity-scoped artifacts; upsert matter rows for every distinct (tenant, entity_type, entity_id) tuple.
* CI: a proposed matter-workplan-consistency test (not yet created) — pre-existing entities must all map to matter rows after backfill.

**Acceptance:** every existing matter referenced anywhere in the system has a matter row. RLS audit passes.

### Week 3–4 — Workplan state + chat-turn integration

* `pipeline/prompt.py` extends to accept `matter_view` parameter; renders `## MATTER STATE` block.
* `pipeline/stream.py` loads matter view at turn start (when entity scope detected), writes workplan updates at turn end.
* New system-prompt block for agents: "you maintain a workplan for this matter; update it as you work."
* Agents emit structured workplan updates inline via a new tool: `update_matter_workplan` (closes open item, adds blocker, records decision, sets next move).
* Matter dashboard MVP: read-only view of workplan for the user.

**Acceptance:** the user runs three turns on the same matter and sees the agent reference prior decisions naturally without re-stating them. The matter dashboard shows the current workplan.

### Week 5–6 — Async work loop + triggers

* `cyrenza/workers/matter_async_loop.py`: worker tick, claim semantics, sub-task runner.
* Trigger handlers wired into vault upload, connector sync, watcher firing, deadline scan, delegation completion paths.
* `async_budget_check` for the per-tenant cap.
* DLQ + admin surface.
* Cost dashboards in observability.

**Acceptance:** uploading a file to a matter folder triggers an async cycle (visible in `agent_initiative_decisions` table) within 60 seconds; budget gates work; DLQ catches malformed triggers.

### Week 7 — Initiative decider

* `cyrenza/workers/initiative_decider.py`: the LLM call that decides what to do.
* Logging into `agent_initiative_decisions`.
* User controls: quiet hours, max-per-day, pause toggle.
* Customer surfaces: in-app notification, daily-brief integration, in-conversation drop-in.

**Acceptance:** in dev, simulate 20 trigger events across a single matter. The decider produces no more than 3 user-facing surfaces. Audit log is complete.

### Week 8 — Multi-agent coordination + cross-conversation matter view

* `delegate_to_agent` extended with async-mode behaviour.
* `matter_view.py` cross-conversation query.
* `MatterConversationLinkRow` populated on every turn that touches a matter.
* Admin debug surface for the full matter audit trail.

**Acceptance:** delegation initiated in one turn completes asynchronously; calling agent picks up the answer in a later turn; the user sees a clean handoff. Cross-conversation matter view returns coherent state across 3+ conversations on the same matter.

### Weeks 9–10 — Polish, hardening, baseline

* Drift detection on initiative-decider behaviour (false-positive rate, surface-rate per matter)
* Cost reconciliation: per-matter async-work spend visible in billing
* Customer-pilot onboarding: 3 reference customers run for 2 weeks with full instrumentation
* Documentation: customer-facing "How dynamic agents work" guide
* Runbooks: async-work outage, initiative-decider drift, workplan corruption recovery

**Acceptance:** pilot customers run 2 weeks with no escalations. Cost stays within budget. Initiative-decider precision (rate of surfaces the user judged useful, manually tagged) ≥ 80%.

---

## 11. Risks + mitigations

| Risk | Mitigation |
|---|---|
| **Spam — agents annoy users with too many proactive messages** | Initiative-decider LLM with explicit "high bar" criteria; per-user max-per-day cap (default 3); per-matter pause; one-click unsub; precision tracking + drift alert |
| **Cost runaway from async work loops** | Per-tenant async-work budget separate from chat budget; per-matter rate limit (1 cycle / 5 min); per-cycle hard caps (60s wall, 5 tools, 1 LLM beyond decider); DLQ + admin visibility |
| **Workplan drift from reality** | Workplan is "soft state" — agent re-validates source documents at every read; 50-decision cap with rollover; optimistic locking on writes; agent prompt explicitly instructs "if the workplan disagrees with the file, the file wins" |
| **Race conditions — concurrent turns on same matter** | Optimistic locking via `revision` column; on conflict, Haiku-tier merge call (one retry); on second conflict, log + ship with stale state (workplan re-syncs next turn) |
| **Customer privacy — async work raises "who initiated this?" questions** | Full audit log via `agent_initiative_decisions`; admin can review every async cycle; per-matter pause; tenant-level disable; clear UI labelling ("Update from your agent — initiated automatically based on [trigger]") |
| **Compliance — firms need to know what their agent has been doing** | Audit log surfaces in admin; `last_proactive_message_at` per matter; per-matter activity report endpoint; export to firm's existing compliance system via webhook |
| **Customer escalation — "the agent did something I didn't ask for"** | Default per-tenant config: `proactive_surfacing_enabled=true` for new tenants; existing tenants opt-in via admin during 30-day rollout; first 14 days of pilot have manual review of every surface before send |
| **Initiative-decider drift over time** | Weekly drift check on surface-rate per matter; precision target tracked via user feedback (thumbs-up / thumbs-down on every surface); decider system prompt versioned; rollback if precision drops below 70% |
| **Tool-budget overruns from async cycles** | Bounded sub-task runner enforces caps; budget check before every cycle; DLQ + alert when async-budget exhausted before end of day |
| **Cross-tenant data leak risk through matter view** | RLS on every Phase H table; matter view query asserts tenant_id match; CI gate (a proposed matter-view-RLS test, not yet created) |

---

## 12. Success criteria

After 30 days of full rollout:

* **Continuity:** in matters with ≥ 5 turns, ≥ 80% of agent responses reference prior decisions / blockers / open items naturally without the user re-stating them. Measured by sampling + manual tagging.
* **Proactivity precision:** ≥ 80% of proactive surfaces are tagged "useful" by users (thumbs-up rate). False-positive rate < 1 per active matter per week.
* **Async cost:** average async-work spend ≤ $0.50 per active matter per day at p50; p95 ≤ $2.
* **Adoption:** ≥ 60% of pilot customers leave async work enabled after 14 days.
* **Reliability:** initiative-decider availability ≥ 99.5%. DLQ depth < 100 items at any time.
* **Customer escalations:** zero escalations from "agent took an action I didn't authorize" (Phase H is informational, not actionable, by design — but worth tracking).
* **The qualitative bar:** when a partner uses Cyrenza for the first time on a live matter, they describe the experience as "like having an associate" — not "like using a chatbot." (Sampled via customer interviews at 30, 60, 90 days.)

---

## 13. Open questions / decisions needed before kickoff

1. **Default for existing tenants** — opt-in or opt-out for the first 30 days? Recommend opt-in with admin one-click enable, but the customer-success team should weigh in.
2. **Cross-tenant async work in shared workspaces** — does an agent in tenant A's workspace ever fire async work that touches tenant B's data via a connector? If yes, where does the budget land? Recommend: never cross tenants; if a connector is shared, async work runs in the tenant whose user owns the matter.
3. **Matter naming convention** — are matters firm-supplied IDs (`project-triton`) or auto-generated UUIDs (`matter-7f3a2c`)? Recommend firm-supplied with fallback to auto-gen if firm doesn't provide.
4. **Workflow integration** — when a saved workflow runs against a matter, does it create / update the workplan? Recommend yes; the workflow's outputs become workplan items.
5. **Mobile UX** — does the matter dashboard have a mobile view in v1, or is it web-only? Recommend web-only at v1; mobile catches up in Phase I.
6. **Compliance posture for regulated customers** — does Phase H require any new attestations (SOC 2, ISO 27001 carve-outs) given async work between user sessions? Recommend a security review before Week 5.
7. **Pricing implication** — does Phase H change the pricing model? If async-work cost is real, it should either be included in existing seat pricing or unbundled. Recommend including in seat pricing for the pilot, then revisiting after 60 days of cost data.
8. **Sunset path for the existing watcher infrastructure** — does Phase H subsume watchers, or do they coexist? Recommend coexistence: watchers remain the trigger primitive; Phase H consumes their firings.

---

## 14. What this is not

* **Not a workflow engine.** Workflows (saved procedures users invoke) stay. Phase H is matter engagement; workflows are reusable procedures.
* **Not an autonomous-action system.** No agent ever signs a contract, sends an external email, transfers money, or files a court document without explicit user confirmation. Phase H is informational and preparatory.
* **Not a replacement for the chat surface.** Conversations remain the primary user touchpoint. Phase H works underneath conversations as state.
* **Not training data collection.** Agent decisions are logged for audit + tuning, not for retraining external models.

---

## 15. Why ship this

Three reasons.

**Customer-facing.** This is what separates "tool-using LLM" from "associate." Harvey, Hebbia, Legora are converging on similar voice + tool-use baselines. Persistent matter engagement is a structural difference that's hard to reproduce. First mover wins customer affinity at the deal-team level — partners describe the platform as "ours" because it remembers their matters and helps with them.

**Product-strategic.** Every other Phase H feature (proactive briefs, multi-agent coordination, cross-conversation continuity) compounds onto the workplan primitive. Without it, those features are bolt-ons that drift. With it, they're natural extensions of one schema.

**Defensible.** A workplan-based architecture maps cleanly onto enterprise-procurement requirements: audit trails, customer-side controls, compliance attestations. The competitors' chatbot-shaped products struggle to satisfy these because their architecture wasn't designed for them.

**The bar:** Phase H is the difference between a tool a firm tries and a tool a firm depends on.

---

## 16. References

* Existing modules Phase H builds on:
  * `cyrenza/memory/recall.py` — entity-scoped memory
  * `cyrenza/watchers/engine.py` — proactive triggers
  * `cyrenza/observability/task_manager.py` — supervised background tasks
  * `cyrenza/scheduler/runner.py` — cron-style schedules
  * `cyrenza/scheduler/brief_composer.py` — daily brief assembly
  * `cyrenza/learning/` — edit-clustering and prompt refinement
  * `cyrenza/security/walls.py` — ethical-wall exclusions
* Schema additions: migrations 074–078 (5 new tables, all RLS)
* Module additions (proposed — the async-work / matter-view modules below were never created): `cyrenza/matters/`, plus a matter-async-loop worker, an initiative-decider worker, and a matter-view helper under `cyrenza/memory/`
* Test additions (proposed, not created): matter-workplan-consistency, async-work-loop, initiative-decider, and matter-view-RLS test modules, plus `@pytest.mark.real_db` integration tests
* Documentation: customer-facing "How dynamic agents work" guide, internal runbook for async-work outage / initiative-decider drift / workplan corruption recovery

---

## 17. Definition of done

Phase H is done when:

* All five new tables exist with RLS, populated for all existing matters via backfill, and a CI gate locks schema parity with `Base.metadata`
* The chat-turn pipeline reads + writes `MatterWorkplan` on every entity-scoped turn
* The async work loop executes ≥ 95% of enqueued items within 5 minutes
* The initiative decider's precision (user-tagged useful surfaces / total surfaces) is ≥ 80% across a 14-day pilot
* The matter dashboard shows a coherent workplan view that updates within seconds of agent activity
* Customer pilot (3 reference customers, 2 weeks) generates zero "agent did something I didn't authorize" escalations
* Admin debug surfaces the full audit trail per matter
* Per-tenant async-work budget is separately metered in billing
* The customer-facing "How dynamic agents work" guide is published
* The four runbooks (async-work outage, initiative-decider drift, workplan corruption recovery, multi-agent coordination failure) are written and linked from the on-call rotation
