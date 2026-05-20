"""Routing v2 — typed, observable, config-driven LLM routing.

Phase 0 ships the foundation types only. Phase 1 will add the executor
and error classifier; Phase 2 adds the capability-aware router. Until
then this package exposes only the ``RoutingDecision`` dataclass.

See ``/Users/tumelorampai/.claude/plans/linked-scribbling-minsky.md`` for
the full phased overhaul plan.
"""

from cyrenza.llm.routing.decision import RoutingDecision

__all__ = ["RoutingDecision"]
