"""Learning pipeline — Tranche 8 Loop B.

Turns captured workflow-output edits into per-tenant prompt overrides:

  Edits → clusters → candidate override → admin approval → live injection.

The live-injection path runs at prompt-assembly time in
:mod:`cyrenza.pipeline.stream` via
:func:`cyrenza.learning.overrides.load_live_overrides_for_agent`.

The refinement pipeline runs nightly from the scheduler and writes
``status='candidate'`` rows into ``tenant_prompt_overrides``. Admin
approval (``/v1/admin/firm-knowledge/overrides/{id}/approve``)
promotes them to ``status='live'``.

Rollback is a single SQL UPDATE. The canonical agent YAMLs are never
mutated — overrides stack at prompt-assembly time only.
"""

from cyrenza.learning.edit_clustering import (
    classify_edit,
    run_edit_clustering,
)
from cyrenza.learning.lesson_distiller import (
    distill_lessons_for_tenant,
)

__all__ = [
    "classify_edit",
    "distill_lessons_for_tenant",
    "run_edit_clustering",
]
