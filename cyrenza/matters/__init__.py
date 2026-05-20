"""Phase H — matter primitives.

The matter is the unit of dynamic work. See
``docs/architecture/phase_h_dynamic_workers.md`` for the full design.

Public API:

    from cyrenza.matters import (
        resolve_matter,           # idempotent (entity_type, entity_id) → MatterRow
        load_workplan,            # MatterWorkplanRow for a matter (or None)
        load_or_create_workplan,  # idempotent — same shape as resolve_matter
        update_workplan,          # optimistic-locked write
        WorkplanUpdate,           # the dataclass writers pass to update_workplan
        WorkplanConflictError,    # raised when optimistic locking can't merge
    )

Modules retained as private (single-underscore) so the public surface stays
narrow and the call sites don't have to know which file each helper lives in.
"""
from cyrenza.matters.co_owners import (
    MatterOwner,
    active_owner_agents_for_matter,
    add_matter_owner,
    list_matter_owners,
    remove_matter_owner,
)
from cyrenza.matters.cross_matter import (
    CrossMatterFinding,
    analyse_user_cross_workspace,
    analyse_workspace,
    persist_findings_as_memories,
)
from cyrenza.matters.decision_promotion import promote_decisions_for_matter
from cyrenza.matters.kpis import (
    MatterKpis,
    compute_matter_kpis,
    persist_daily_snapshot,
)
from cyrenza.matters.linking import link_conversation_to_matter
from cyrenza.matters.reassignment import (
    ReassignmentSuggestion,
    suggest_matter_reassignment,
)
from cyrenza.matters.resolver import resolve_matter
from cyrenza.matters.staleness import (
    StalenessReason,
    StalenessReport,
    check_message_staleness,
)
from cyrenza.matters.view import (
    MatterView,
    load_matter_view,
    load_pending_surfaces,
    render_matter_state_block,
    render_pending_surfaces_block,
)
from cyrenza.matters.workplan import (
    WorkplanConflictError,
    WorkplanUpdate,
    load_or_create_workplan,
    load_workplan,
    update_workplan,
)


__all__ = [
    "resolve_matter",
    "load_workplan",
    "load_or_create_workplan",
    "update_workplan",
    "WorkplanUpdate",
    "WorkplanConflictError",
    "MatterView",
    "load_matter_view",
    "load_pending_surfaces",
    "render_matter_state_block",
    "render_pending_surfaces_block",
    "link_conversation_to_matter",
    "ReassignmentSuggestion",
    "suggest_matter_reassignment",
    "StalenessReason",
    "StalenessReport",
    "check_message_staleness",
    "promote_decisions_for_matter",
    "MatterKpis",
    "compute_matter_kpis",
    "persist_daily_snapshot",
    "MatterOwner",
    "list_matter_owners",
    "active_owner_agents_for_matter",
    "add_matter_owner",
    "remove_matter_owner",
    "CrossMatterFinding",
    "analyse_workspace",
    "analyse_user_cross_workspace",
    "persist_findings_as_memories",
]
