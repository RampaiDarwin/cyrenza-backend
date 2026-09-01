#!/usr/bin/env python
"""Run Atlantic Quarter through the real CRE document-to-decision flow.

The walk uploads actual CSV sources through the public Vault API and waits for
the production CRE parsers. It does not inject extraction results or write
directly to transaction tables. Every run creates an isolated acceptance tenant;
it cannot write Deal or Firm Intelligence records into an existing firm.

Run with the backend and its dependencies available:

    .venv/bin/python -m scripts.cre_acquisition_walk
"""
from __future__ import annotations

import asyncio
import os
import pathlib
import time
from typing import Any

import httpx
from dotenv import dotenv_values
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

BASE = os.environ.get("CYRENZA_BASE_URL", "http://localhost:8000").rstrip("/")
DOCS_DIR = pathlib.Path(__file__).resolve().parent / "slice2_docs"
PASSWORD = "AtlanticQuarter!2026"
EXTRACTION_TIMEOUT_S = int(os.environ.get("CRE_EXTRACTION_TIMEOUT", "120"))

DOCUMENTS = (
    (
        "atlantic_quarter_rent_roll.csv",
        "rent_roll",
        {"as_of_date": "2026-05-31", "is_primary": "true"},
    ),
    (
        "atlantic_quarter_t12_operating_statement.csv",
        "operating_statement",
        {"as_of_date": "2026-05-31", "is_primary": "true"},
    ),
    (
        "atlantic_quarter_anchor_lease_abstract.csv",
        "lease",
        {"effective_date": "2020-07-01", "is_primary": "true"},
    ),
)


class WalkError(RuntimeError):
    pass


def _step(name: str) -> None:
    print(f"\n=== {name} ===", flush=True)


def _require(
    response: httpx.Response,
    expected: int | tuple[int, ...],
    label: str,
) -> dict[str, Any]:
    expected_codes = (expected,) if isinstance(expected, int) else expected
    if response.status_code not in expected_codes:
        raise WalkError(
            f"{label}: expected {expected_codes}, got {response.status_code}: "
            f"{response.text[:500]}"
        )
    print(f"  [PASS] {label}", flush=True)
    if not response.content:
        return {}
    return response.json()


async def _local_invitation_token(invitation_id: str) -> str:
    """Read the local test invitation capability without logging it.

    Hosted invitation delivery belongs to Auth0. The acceptance walk runs only
    against the canonical local database, so it retrieves the token that a
    local email transport would otherwise deliver.
    """
    repository = dotenv_values(pathlib.Path(__file__).resolve().parents[1] / ".env")
    database_url = os.environ.get("WORKER_DATABASE_URL") or str(
        repository.get("WORKER_DATABASE_URL") or ""
    )
    parsed = make_url(database_url)
    if (
        not parsed.drivername.startswith("postgresql")
        or parsed.host not in {None, "", "localhost", "127.0.0.1", "::1"}
        or parsed.database != "cyrenza_cre_enterprise"
    ):
        raise WalkError("Invitation acceptance may inspect only the local development database")
    from cyrenza.models import InvitationRow

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            token = await session.scalar(select(InvitationRow.token).where(
                InvitationRow.id == invitation_id,
            ))
            if not token:
                raise WalkError("Local invitation capability was not persisted")
            return token
    finally:
        await engine.dispose()


def _resolve_all(
    client: httpx.Client,
    deal_id: str,
    professional_work_id: str,
    headers: dict[str, str],
) -> None:
    variances = _require(
        client.get(f"/v1/deals/{deal_id}/variances", headers=headers),
        200,
        "load reconciliation variances",
    ).get("variances", [])
    material_variances = [
        variance
        for variance in variances
        if variance["status"] == "open" and variance["materiality"] == "material"
    ]
    if not material_variances:
        raise WalkError(
            "The real document set must produce at least one material variance"
        )

    _require(
        client.post(
            f"/v1/deals/{deal_id}/diligence/issues/sync",
            headers=headers,
            params={"professional_work_id": professional_work_id},
        ),
        200,
        "sync diligence issue register",
    )
    issues = _require(
        client.get(
            f"/v1/deals/{deal_id}/diligence/issues",
            headers=headers,
        ),
        200,
        "load diligence issues",
    ).get("issues", [])
    if not issues:
        raise WalkError("Material variances did not create diligence issues")
    if not all(issue.get("evidence") for issue in issues):
        raise WalkError("Every generated diligence issue must retain source evidence")
    for issue in issues:
        _require(
            client.post(
                f"/v1/deals/{deal_id}/professional-work/{professional_work_id}/components",
                headers=headers,
                json={
                    "component_type": "diligence_issue",
                    "component_id": issue["issue_id"],
                    "role": "finding",
                },
            ),
            201,
            f"bind diligence issue {issue['issue_id']} to Professional Work",
        )
        if issue["status"] not in {"open", "in_review"}:
            continue
        _require(
            client.patch(
                f"/v1/deals/{deal_id}/diligence/issues/{issue['issue_id']}",
                headers=headers,
                json={
                    "status": "resolved",
                    "resolution": (
                        "Reviewed in the source-linked issue register and accepted "
                        "for the base underwriting case."
                    ),
                },
            ),
            200,
            f"resolve diligence issue {issue['issue_id']}",
        )
    for variance in variances:
        if variance["status"] != "open":
            continue
        _require(
            client.patch(
                f"/v1/deals/{deal_id}/variances/{variance['variance_id']}",
                headers=headers,
                json={
                    "status": "resolved",
                    "resolution": (
                        "Reviewed against the uploaded source documents; "
                        "the normalized transaction value is accepted."
                    ),
                },
            ),
            200,
            f"resolve variance {variance['variance_id']}",
        )


def _approve_source_tables(
    client: httpx.Client,
    deal_id: str,
    headers: dict[str, str],
) -> None:
    for table_name in ("rent-roll", "operating-statement", "leases"):
        table = _require(
            client.get(
                f"/v1/deals/{deal_id}/tables/{table_name}",
                headers=headers,
            ),
            200,
            f"load {table_name} review rows",
        )
        row_ids = [row["id"] for row in table.get("rows", [])]
        if not row_ids:
            raise WalkError(f"{table_name} has no rows to review")
        _require(
            client.post(
                f"/v1/deals/{deal_id}/tables/{table_name}/review",
                headers=headers,
                json={"row_ids": row_ids, "review_status": "approved"},
            ),
            200,
            f"approve {len(row_ids)} {table_name} rows",
        )


def _complete_lease_schedule(
    client: httpx.Client,
    deal_id: str,
    tabular_id: str,
    headers: dict[str, str],
) -> None:
    """Execute, inspect and accept a nonempty schedule from uploaded evidence."""
    route = f"/v1/deals/{deal_id}/tabular-reviews/{tabular_id}"
    for key, label, data_type, instruction in (
        ("monthly_rent", "Monthly base rent", "money",
         "Extract the contractual monthly base rent for this lease from Monthly_Rent_R. Return the numeric amount, not annual rent."),
        ("expiry", "Lease expiry", "date",
         "Extract the current lease expiry from Lease_Expiry as an ISO date."),
    ):
        _require(client.post(f"{route}/columns", headers=headers, json={
            "key": key, "label": label, "data_type": data_type,
            "mode": "extraction", "instruction": instruction, "is_required": True,
        }), 201, f"define {label} against lease evidence")
    run = _require(client.post(f"{route}/runs", headers=headers, json={
        "idempotency_key": f"acceptance-{tabular_id}",
    }), 202, "execute the source-connected lease schedule")
    deadline = time.monotonic() + EXTRACTION_TIMEOUT_S
    while run["status"] in {"queued", "pending", "running"} and time.monotonic() < deadline:
        time.sleep(1)
        response = client.get(f"{route}/runs/{run['id']}", headers=headers)
        response.raise_for_status()
        run = response.json()
    if run["status"] != "completed" or run["completed_cells"] != 2 or run["failed_cells"]:
        raise WalkError(f"Lease schedule failed or remained incomplete: {run}")
    output = _require(client.get(f"{route}/output-context", headers=headers), 200,
                      "inspect executed schedule and its evidence")
    rows = output.get("rows", [])
    if len(rows) != 1 or rows[0]["values"] != {"monthly_rent": 592000.0, "expiry": "2030-06-30"}:
        raise WalkError("Lease schedule does not match the controlled source document")
    if any(not rows[0]["sources"].get(key) for key in ("monthly_rent", "expiry")):
        raise WalkError("Lease schedule is missing cell-level evidence")
    _require(client.post(f"{route}/acceptance", headers=headers, json={
        "decision": "accepted",
        "note": "Controlled-source acceptance: monthly rent and expiry match the uploaded lease abstract.",
    }), 200, "accept the exact source-connected lease schedule")


def _accept_work(
    client: httpx.Client, work_id: str, headers: dict[str, str],
) -> None:
    route = f"/v1/professional-work/{work_id}"
    work = _require(client.get(route, headers=headers), 200,
                    "load workspace-owned Work for review")["professional_work"]
    work = _require(client.post(f"{route}/submit", headers=headers, json={
        "expected_version": work["version"],
        "note": "Submit the completed controlled-evidence production for client review.",
    }), 200, "submit the exact Work production basis")["professional_work"]
    accepted = _require(client.post(f"{route}/acceptances", headers=headers, json={
        "expected_version": work["version"], "decision": "accepted",
        "note": "Reviewed sources, calculations and the exact produced materials.",
        "unresolved_material_matters": [],
        "reviewer_role": "Authorized client professional",
        "authority_source": "Authenticated controlled acceptance run",
    }), 201, "record immutable client Work acceptance")
    if accepted["professional_work"]["status"] != "accepted":
        raise WalkError("The bounded Work was not accepted")


def main() -> int:
    stamp = int(time.time())
    email = f"atlantic-quarter+{stamp}@cyrenza.test"
    client = httpx.Client(
        base_url=BASE,
        timeout=httpx.Timeout(180.0, connect=10.0),
    )
    try:
        _step("1. create firm and workspace")
        auth_response = _require(
            client.post(
                "/v1/auth/signup",
                json={
                    "email": email,
                    "password": PASSWORD,
                    "first_name": "Atlantic",
                    "last_name": "Analyst",
                    "tenant_name": f"Atlantic Quarter Acceptance {stamp}",
                    "industries": ["commercial_real_estate"],
                },
            ),
            201,
            "create isolated CRE acceptance tenant",
        )
        headers = {"Authorization": f"Bearer {auth_response['access_token']}"}
        workspaces = _require(
            client.get("/v1/workspaces", headers=headers),
            200,
            "load workspace",
        )
        workspace_rows = (
            workspaces if isinstance(workspaces, list)
            else workspaces.get("workspaces") or workspaces.get("items") or []
        )
        if len(workspace_rows) != 1 or not workspace_rows[0].get("is_personal"):
            raise WalkError("A new firm owner must begin with one personal workspace")
        _require(
            client.get("/v1/users/me", headers=headers),
            200,
            "load analyst identity",
        )

        shared_workspace = _require(
            client.post(
                "/v1/workspaces",
                headers=headers,
                json={
                    "name": "Atlantic Quarter Acquisitions",
                    "description": "Shared acceptance workspace for acquisition work.",
                },
            ),
            201,
            "create shared acquisitions workspace",
        )
        workspace_id = shared_workspace["workspace_id"]
        approver_email = f"atlantic-approver+{stamp}@cyrenza.test"
        invitation = _require(
            client.post(
                "/v1/org/invitations",
                headers=headers,
                json={
                    "email": approver_email,
                    "role": "member",
                    "workspace_assignments": [{
                        "workspace_id": workspace_id,
                        "role": "editor",
                    }],
                },
            ),
            201,
            "invite independent approving professional",
        )
        invitation_token = asyncio.run(
            _local_invitation_token(invitation["invitation_id"])
        )
        approver_auth = _require(
            client.post(
                "/v1/auth/accept-invite",
                json={
                    "token": invitation_token,
                    "password": PASSWORD,
                    "first_name": "Independent",
                    "last_name": "Approver",
                },
            ),
            201,
            "activate independent approving professional",
        )
        approver_id = approver_auth["user_id"]
        approver_headers = {
            "Authorization": f"Bearer {approver_auth['access_token']}"
        }

        policy_set = _require(
            client.post(
                f"/v1/workspaces/{workspace_id}/firm-policy-sets",
                headers=headers,
                json={
                    "name": "Acquisition Decision Authority",
                    "description": (
                        "Requires an independent professional to approve an "
                        "acquisition decision package."
                    ),
                },
            ),
            201,
            "create governed acquisition authority Standard",
        )
        policy_version = _require(
            client.post(
                f"/v1/workspaces/{workspace_id}/firm-policy-sets/"
                f"{policy_set['policy_set_id']}/versions",
                headers=headers,
                json={
                    "scope": {"deal_types": ["acquisition"]},
                    "change_summary": "Initial independent acquisition authority.",
                },
            ),
            201,
            "create acquisition authority version",
        )
        _require(
            client.post(
                f"/v1/workspaces/{workspace_id}/firm-policy-sets/"
                f"{policy_set['policy_set_id']}/versions/"
                f"{policy_version['policy_version_id']}/rules",
                headers=headers,
                json={
                    "rule_code": f"ACQ-AUTH-{stamp}",
                    "category": "decision_authority",
                    "rule_type": "decision_authority",
                    "severity": "blocking",
                    "title": "Independent acquisition approval",
                    "description": (
                        "An authorized professional independent of the preparer "
                        "must approve the final acquisition package."
                    ),
                    "definition": {
                        "mode": "independent_approver",
                        "decision_gate_types": ["final"],
                        "allow_preparer_to_record": True,
                        "finalizer_must_be_approved_checkpoint": False,
                        "all_assigned_must_decide": True,
                        "decline_is_veto": True,
                        "conditional_votes_require_final_conditions": True,
                        "abstentions_count_for_quorum": False,
                        "allow_additional_checkpoints": False,
                        "permitted_recorder_workspace_roles": ["owner", "admin"],
                        "permitted_recorder_user_ids": [],
                        "minimum_assigned_approvers": 1,
                        "minimum_independent_approvers": 1,
                        "quorum": 1,
                        "minimum_affirmative_votes": 1,
                        "required_checkpoints": [{
                            "code": "investment_committee",
                            "name": "Investment Committee",
                            "required_role": "Committee Member",
                            "minimum_assignments": 1,
                            "minimum_affirmative": 1,
                            "independent_of_preparer": True,
                        }],
                    },
                    "failure_message": (
                        "Independent acquisition approval is incomplete."
                    ),
                    "position": 1,
                },
            ),
            201,
            "define independent acquisition authority",
        )
        _require(
            client.post(
                f"/v1/workspaces/{workspace_id}/firm-policy-sets/"
                f"{policy_set['policy_set_id']}/versions/"
                f"{policy_version['policy_version_id']}/activate",
                headers=headers,
                json={},
            ),
            200,
            "activate acquisition authority Standard",
        )

        _step("2. create property and acquisition Deal")
        property_row = _require(
            client.post(
                "/v1/properties",
                headers=headers,
                json={
                    "workspace_id": workspace_id,
                    "name": "Atlantic Quarter",
                    "asset_class": "mixed_use",
                    "property_code": f"AQ-{stamp}",
                    "address_line_1": "Sea Point Main Road",
                    "city": "Cape Town",
                    "region": "Western Cape",
                    "country_code": "ZA",
                    "gross_leasable_area": "10440",
                    "area_unit": "sqm",
                    "currency": "ZAR",
                },
            ),
            201,
            "create Atlantic Quarter property",
        )["property"]
        deal = _require(
            client.post(
                "/v1/deals",
                headers=headers,
                json={
                    "workspace_id": workspace_id,
                    "property_id": property_row["property_id"],
                    "name": "Atlantic Quarter Acquisition",
                    "deal_type": "acquisition",
                    "deal_code": f"AQ-ACQ-{stamp}",
                    "stage": "due_diligence",
                    "currency": "ZAR",
                    "target_price": "185000000",
                    "as_of_date": "2026-05-31",
                },
            ),
            201,
            "create acquisition Deal",
        )["deal"]
        deal_id = deal["deal_id"]

        _step("3. upload and parse real CRE documents")
        document_ids: list[str] = []
        for filename, document_kind, metadata in DOCUMENTS:
            path = DOCS_DIR / filename
            with path.open("rb") as handle:
                uploaded = _require(
                    client.post(
                        "/v1/vault/upload",
                        params={
                            "workspace_id": workspace_id,
                            "deal_id": deal_id,
                            "document_kind": document_kind,
                        },
                        headers=headers,
                        files={"file": (filename, handle, "text/csv")},
                        data=metadata,
                    ),
                    200,
                    f"upload {filename}",
                )
            document_ids.append(uploaded["deal_document_id"])

        deadline = time.time() + EXTRACTION_TIMEOUT_S
        statuses: dict[str, str] = {}
        while time.time() < deadline:
            rows = _require(
                client.get(f"/v1/deals/{deal_id}/documents", headers=headers),
                200,
                "poll Deal document extraction",
            ).get("documents", [])
            statuses = {
                row["document_id"]: row["extraction_status"]
                for row in rows if row["document_id"] in document_ids
            }
            if len(statuses) == len(document_ids) and all(
                status == "extracted" for status in statuses.values()
            ):
                break
            if any(status in {"failed", "needs_mapping"} for status in statuses.values()):
                break
            time.sleep(1)
        if len(statuses) != len(document_ids) or not all(
            status == "extracted" for status in statuses.values()
        ):
            raise WalkError(f"CRE extraction did not complete: {statuses}")
        print(f"  [PASS] all production parsers completed: {statuses}", flush=True)

        professional_work = _require(
            client.post(
                f"/v1/deals/{deal_id}/professional-work",
                headers=headers,
                json={
                    "assignment_type": "acquisition_analysis",
                    "subject_type": "document_set",
                    "subjects": [
                        {
                            "subject_type": "document",
                            "subject_id": document_id,
                            "role": "primary" if index == 0 else "supporting",
                        }
                        for index, document_id in enumerate(document_ids)
                    ],
                    "title": "Atlantic Quarter acquisition underwriting",
                    "purpose": (
                        "Reconcile the received transaction evidence, complete the "
                        "acquisition economics, and prepare reviewable decision material."
                    ),
                    "expected_outputs": [
                        "source_review", "analysis_results", "live_xlsx_model",
                    ],
                },
            ),
            201,
            "open bounded acquisition Professional Work",
        )["professional_work"]
        professional_work_id = professional_work["professional_work_id"]

        tabular = _require(
            client.post(
                f"/v1/deals/{deal_id}/tabular-reviews",
                headers=headers,
                json={
                    "workspace_id": workspace_id,
                    "title": "Anchor lease review",
                    "purpose": "Establish source-connected anchor rent and expiry for the acquisition.",
                    "row_subject_type": "lease",
                    "source_strategy": "selected",
                    "professional_work_id": professional_work_id,
                },
            ),
            201,
            "create source-connected Tabular workpaper",
        )
        _require(
            client.post(
                f"/v1/deals/{deal_id}/tabular-reviews/{tabular['id']}/compose",
                headers=headers,
                json={"source_document_ids": document_ids},
            ),
            200,
            "compose Tabular subjects from Deal evidence",
        )

        rent_roll = _require(
            client.get(
                f"/v1/deals/{deal_id}/tables/rent-roll",
                headers=headers,
            ),
            200,
            "load normalized rent roll",
        )
        operating_statement = _require(
            client.get(
                f"/v1/deals/{deal_id}/tables/operating-statement",
                headers=headers,
            ),
            200,
            "load normalized operating statement",
        )
        leases = _require(
            client.get(
                f"/v1/deals/{deal_id}/tables/leases",
                headers=headers,
            ),
            200,
            "load normalized lease abstract",
        )
        counts = {
            "rent_roll": len(rent_roll.get("rows", [])),
            "operating_statement": len(operating_statement.get("rows", [])),
            "leases": len(leases.get("rows", [])),
        }
        if min(counts.values()) < 1:
            raise WalkError(f"Normalized CRE tables are incomplete: {counts}")
        print(f"  [PASS] normalized source tables: {counts}", flush=True)
        _step("4. approve normalized source tables")
        _approve_source_tables(client, deal_id, headers)
        _complete_lease_schedule(client, deal_id, tabular["id"], headers)

        _step("5. reconcile and close source-linked diligence")
        _resolve_all(client, deal_id, professional_work_id, headers)

        _step("6. run deterministic acquisition underwriting")
        underwriting = _require(
            client.post(
                f"/v1/deals/{deal_id}/analysis/runs",
                headers=headers,
                json={
                    "professional_work_id": professional_work_id,
                    "cap_rate": "0.085",
                    "annual_rate": "0.115",
                    "max_ltv": "0.60",
                    "amort_years": 20,
                    "downside_rent_delta": "0.05",
                    "downside_vacancy_delta": "0.05",
                    "downside_opex_delta": "0.10",
                    "downside_cap_delta": "0.01",
                },
            ),
            201,
            "complete underwriting run",
        )
        run = underwriting["run"]
        if run["status"] != "completed" or not underwriting.get("artifact"):
            raise WalkError("Underwriting must complete with a live XLSX artifact")
        _require(
            client.post(
                f"/v1/deals/{deal_id}/analysis/runs/{run['run_id']}/review",
                headers=headers,
                json={
                    "review_status": "approved",
                    "note": "Approved after source-table and diligence review.",
                },
            ),
            200,
            "approve completed acquisition analysis",
        )

        workpaper = _require(
            client.get(
                f"/v1/deals/{deal_id}/professional-work/{professional_work_id}/workpaper",
                headers=headers,
            ),
            200,
            "load backend-composed Professional Work workpaper",
        )
        section_kinds = [section["kind"] for section in workpaper["sections"]]
        required_sections = {"schedule", "analysis", "material_matters", "output"}
        if not required_sections.issubset(section_kinds):
            raise WalkError(
                f"Professional Work is incomplete; sections were {section_kinds}"
            )
        if workpaper["review_position"]["blocking_attention_count"]:
            raise WalkError("Completed Professional Work retains blocking attention")
        print(
            f"  [PASS] composed workpaper sections: {section_kinds}", flush=True,
        )

        _accept_work(client, professional_work_id, headers)

        _step("7. review decision materials, then exercise independent authority")
        decision_package = _require(
            client.post(
                f"/v1/deals/{deal_id}/decision-packages",
                headers=headers,
                json={
                    "underwriting_run_id": run["run_id"],
                    "recommendation": "approve",
                    "executive_summary": (
                        "Acquire Atlantic Quarter based on the reconciled rent roll, "
                        "verified trailing operating performance, and source-linked "
                        "anchor lease review."
                    ),
                    "investment_thesis": [
                        "In-place income supports the proposed acquisition basis.",
                        "Vacant space and energy capex provide identifiable upside.",
                    ],
                    "key_risks": [
                        {
                            "risk": "Near-term lease expiries may delay stabilization.",
                            "severity": "moderate",
                            "mitigant": "Carry downtime and leasing costs in the downside case.",
                        }
                    ],
                    "checkpoints": [
                        {
                            "name": "Investment Committee",
                            "required_role": "Committee Member",
                            "assigned_user_id": approver_id,
                        }
                    ],
                },
            ),
            201,
            "create decision package",
        )
        package_id = decision_package["package"]["package_id"]
        position = decision_package["materials_position"]
        if position["ready_for_authority"]:
            raise WalkError("Unaccepted decision materials were incorrectly ready for authority")
        _accept_work(client, position["professional_work_id"], headers)
        package = decision_package["package"]
        _require(client.post(
            f"/v1/deals/{deal_id}/production-deliverables/"
            f"{package['production_deliverable_id']}/versions/"
            f"{package['production_version_id']}/acceptance",
            headers=headers,
            json={
                "decision": "accepted",
                "note": "Accept this exact decision-materials version, not the investment itself.",
                "accepted_by_role": "Authorized client professional",
            },
        ), 201, "accept the exact decision-materials output")
        reviewed_package = _require(client.get(
            f"/v1/deals/{deal_id}/decision-packages/{package_id}", headers=headers,
        ), 200, "check the decision authority boundary")
        if not reviewed_package["materials_position"]["ready_for_authority"]:
            raise WalkError("Accepted Work and output have not enabled decision authority")
        checkpoint_id = decision_package["checkpoints"][0]["checkpoint_id"]
        _require(
            client.patch(
                f"/v1/deals/{deal_id}/decision-packages/{package_id}"
                f"/checkpoints/{checkpoint_id}",
                headers=approver_headers,
                json={
                    "decision": "approved",
                    "note": "Approved on the reconciled base and downside cases.",
                },
            ),
            200,
            "approve committee checkpoint",
        )
        _require(
            client.post(
                f"/v1/deals/{deal_id}/decision-packages/{package_id}/finalize",
                headers=headers,
                json={
                    "decision": "approved",
                    "rationale": (
                        "The source-linked operating case supports the proposed "
                        "basis and debt structure."
                    ),
                },
            ),
            200,
            "finalize investment decision",
        )

        _step("8. verify canonical Firm Intelligence")
        standards = _require(
            client.get(
                "/v1/firm-intelligence/standards",
                headers=headers,
                params={
                    "workspace_id": workspace_id,
                    "deal_type": "acquisition",
                    "policy_set_id": policy_set["policy_set_id"],
                },
            ),
            200,
            "load governed Firm Standards",
        ).get("standards", [])
        if not any(
            row["policy_version_id"] == policy_version["policy_version_id"]
            and row["status"] == "active"
            for row in standards
        ):
            raise WalkError(
                "Firm Intelligence is missing the active acquisition authority Standard"
            )

        precedents = _require(
            client.get(
                "/v1/firm-intelligence/precedent",
                headers=headers,
                params={
                    "workspace_id": workspace_id,
                    "q": "Atlantic Quarter",
                },
            ),
            200,
            "load composed Deal Precedent",
        ).get("precedents", [])
        precedent = next(
            (row for row in precedents if row["deal_id"] == deal_id),
            None,
        )
        if precedent is None or precedent["decision"] != "approved":
            raise WalkError(
                "Firm Intelligence is missing the approved Deal Precedent"
            )

        performance = _require(
            client.get(
                "/v1/firm-intelligence/performance",
                headers=headers,
                params={
                    "workspace_id": workspace_id,
                    "property_id": property_row["property_id"],
                },
            ),
            200,
            "confirm Performance Learning boundary",
        ).get("performance", [])
        if performance:
            raise WalkError(
                "Performance Learning exists before approved subsequent performance"
            )
        print(
            "\nACQUISITION WALK PASSED\n"
            f"  deal_id: {deal_id}\n"
            f"  normalized rows: {counts}\n"
            "  Firm Intelligence: active Standard + approved Deal Precedent\n"
            "  Performance Learning: correctly absent until an approved outcome",
            flush=True,
        )
        return 0
    except (httpx.HTTPError, WalkError, KeyError, IndexError) as exc:
        print(f"\nACQUISITION WALK FAILED: {exc}", flush=True)
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
