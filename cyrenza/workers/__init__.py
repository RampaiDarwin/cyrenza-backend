"""Phase H Week 5 — async work loop + initiative decider.

The matter is the SSoT for engagement identity (Phase H Week 1).
The chat-turn pipeline reads + writes the workplan (Phase H Week 3).
This module makes work happen *between* user turns: triggers fire,
the worker claims items off the queue, runs bounded sub-tasks, and
the initiative decider decides whether to surface results to the
user, queue them for the daily brief, or just update the workplan
silently.

Public API:

    from cyrenza.workers import (
        enqueue_trigger,        # add a work item to the queue
        run_async_worker_tick,  # claim and process up to N items (called from scheduler)
        decide_initiative,      # the LLM call that decides surface vs queue vs silent
    )

The worker tick is supposed to run every ~60 seconds via the existing
scheduler (cyrenza/scheduler/runner.py); the trigger enqueue API is
called from anywhere a matter event happens (vault upload, connector
sync, watcher firing, deadline approach, cross-agent delegation
completion).

See ``docs/architecture/phase_h_dynamic_workers.md`` §6 for the design
of the async loop and §6.1 for the initiative decider's criteria.
"""
from cyrenza.workers.initiative_decider import (
    InitiativeDecision,
    decide_initiative,
)
from cyrenza.workers.matter_async_loop import (
    claim_work,
    process_work_item,
    run_async_worker_tick,
)
from cyrenza.workers.triggers import (
    TriggerKind,
    enqueue_trigger,
)


__all__ = [
    "enqueue_trigger",
    "TriggerKind",
    "run_async_worker_tick",
    "claim_work",
    "process_work_item",
    "decide_initiative",
    "InitiativeDecision",
]
