"""Explicit Work owners for low-level production fixtures (not API flow tests)."""
import uuid

from cyrenza.models import ProfessionalWorkRow


def own_production(session, row, *, user_id=None):
    work = ProfessionalWorkRow(
        id=str(uuid.uuid4()), tenant_id=row.tenant_id, workspace_id=row.workspace_id,
        deal_context_id=row.deal_id, assignment_type="other_cre_work",
        title="Controlled production fixture", purpose="Exercise the native production contract",
        status="in_progress", expected_outputs=["reviewable professional work"],
        responsibility_manifest={"cyrenza_produces": ["reviewable work"],
                                 "client_provides": ["evidence"], "client_retains": ["final authority"]},
        created_by_user_id=user_id or row.created_by_user_id,
    )
    row.professional_work_id = work.id
    session.add(work)
    return work
