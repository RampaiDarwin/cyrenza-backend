#!/usr/bin/env python
"""Populate a truthful, inspectable Cyrenza development workspace.

This seed exists for product review, not screenshots.  It establishes one
shared workspace through the same HTTP contracts used by the workspace app and
then creates representative state across New instruction, Deals, Vault, Firm
Intelligence and canonical Tabular. Internal authority rows exist only to
preserve evidence, versions and human decision boundaries.

The script is deliberately conservative:

* it refuses to run against a non-development backend;
* it never clears an existing workspace;
* it reuses the showcase workspace and records identified by stable names;
* it marks every seed-owned object where the public contract permits metadata;
* it directly seeds explicitly labelled conversation examples and a historical
  performance scenario (period, baseline and deterministic comparison). Those
  fixtures exercise rendering, not ingestion quality or production readiness.

Run the backend first, then:

    .venv/bin/python -m scripts.seed_product_workspace
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx

from scripts.cre_acquisition_walk import (
    WalkError,
    _local_invitation_token,
)

BASE = os.environ.get("CYRENZA_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
SHOWCASE_NAME = "Cyrenza Development — Full Product"
SHOWCASE_DESCRIPTION = (
    "Controlled, fictional CRE examples across Home, Deals, Vault and Firm "
    "Intelligence for rendered product review, not customer or production proof."
)
SHOWCASE_MARKER = "cyrenza_full_product_v1"
APPROVER_EMAIL = "dev.approver@cyrenza.test"
APPROVER_PASSWORD = "CyrenzaDevelopment!2026"
EXTRACTION_TIMEOUT_S = int(os.environ.get("CRE_EXTRACTION_TIMEOUT", "180"))


def _step(label: str) -> None:
    print(f"\n=== {label} ===", flush=True)


def _request(
    client: httpx.Client,
    method: str,
    path: str,
    *,
    expected: int | tuple[int, ...] = 200,
    label: str,
    **kwargs: Any,
) -> Any:
    response = client.request(method, path, **kwargs)
    accepted = (expected,) if isinstance(expected, int) else expected
    if response.status_code not in accepted:
        raise WalkError(f"{label}: expected {accepted}, got {response.status_code}: {response.text[:1200]}")
    print(f"  [PASS] {label}", flush=True)
    if not response.content:
        return None
    return response.json()


def _items(payload: Any, key: str) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        rows = payload.get(key, [])
        return rows if isinstance(rows, list) else []
    return []


def _workspace(client: httpx.Client) -> dict[str, Any]:
    rows = _request(client, "GET", "/v1/workspaces", label="load workspaces")
    existing = next((row for row in rows if row["name"] == SHOWCASE_NAME), None)
    if existing:
        if (existing.get("settings") or {}).get("_development_seed") != SHOWCASE_MARKER:
            raise WalkError("A workspace has the showcase name but is not seed-owned; refusing to modify it")
        print(f"  [REUSE] workspace {existing['workspace_id']}", flush=True)
        return existing
    return _request(
        client,
        "POST",
        "/v1/workspaces",
        expected=201,
        label="create the full-product development workspace",
        json={
            "name": SHOWCASE_NAME,
            "description": SHOWCASE_DESCRIPTION,
            "settings": {
                "_development_seed": SHOWCASE_MARKER,
                "default_currency": "USD",
                "date_format": "DD MMM YYYY",
            },
        },
    )


def _approver(
    client: httpx.Client,
    workspace_id: str,
) -> tuple[str, dict[str, str]]:
    members = _request(
        client,
        "GET",
        f"/v1/workspaces/{workspace_id}/members",
        label="load workspace members",
    )
    existing = next(
        (row for row in members if row.get("email") == APPROVER_EMAIL),
        None,
    )
    if existing:
        login = _request(
            client,
            "POST",
            "/v1/auth/login",
            label="authenticate the development approver",
            json={"email": APPROVER_EMAIL, "password": APPROVER_PASSWORD},
        )
        return existing["user_id"], {"Authorization": f"Bearer {login['access_token']}"}

    invitation = _request(
        client,
        "POST",
        "/v1/org/invitations",
        expected=201,
        label="invite the independent development approver",
        json={
            "email": APPROVER_EMAIL,
            "role": "member",
            "workspace_assignments": [{"workspace_id": workspace_id, "role": "editor"}],
        },
    )
    token = asyncio.run(_local_invitation_token(invitation["invitation_id"]))
    accepted = _request(
        client,
        "POST",
        "/v1/auth/accept-invite",
        expected=201,
        label="activate the independent development approver",
        json={
            "token": token,
            "password": APPROVER_PASSWORD,
            "first_name": "Maya",
            "last_name": "Chen",
        },
    )
    return accepted["user_id"], {"Authorization": f"Bearer {accepted['access_token']}"}


def _folder(
    client: httpx.Client,
    workspace_id: str,
    name: str,
    *,
    parent_id: str | None = None,
) -> dict[str, Any]:
    params = {"workspace_id": workspace_id}
    if parent_id:
        params["parent_id"] = parent_id
    rows = _request(
        client,
        "GET",
        "/v1/vault/folders",
        label=f"load folder level for {name}",
        params=params,
    )
    existing = next((row for row in rows if row["name"] == name), None)
    if existing:
        return existing
    return _request(
        client,
        "POST",
        "/v1/vault/folders",
        expected=201,
        label=f"create Vault folder {name}",
        json={
            "workspace_id": workspace_id,
            "name": name,
            "parent_id": parent_id,
        },
    )


def _folder_tree(client: httpx.Client, workspace_id: str) -> dict[str, str]:
    transactions = _folder(client, workspace_id, "Transactions")
    operating = _folder(client, workspace_id, "Operating Assets")
    research = _folder(client, workspace_id, "Research")
    standards = _folder(client, workspace_id, "Firm Standards")
    templates = _folder(client, workspace_id, "Templates")
    atlantic = _folder(client, workspace_id, "Atlantic Quarter", parent_id=transactions["id"])
    atlas = _folder(client, workspace_id, "Atlas Data Center", parent_id=operating["id"])
    return {
        "transactions": transactions["id"],
        "operating": operating["id"],
        "research": research["id"],
        "standards": standards["id"],
        "templates": templates["id"],
        "atlantic": atlantic["id"],
        "atlas": atlas["id"],
    }


def _existing_files(client: httpx.Client, workspace_id: str, folder_id: str | None) -> dict[str, dict[str, Any]]:
    params: dict[str, Any] = {"workspace_id": workspace_id, "limit": 200}
    if folder_id:
        params["folder_id"] = folder_id
    payload = _request(
        client,
        "GET",
        "/v1/vault/files",
        label="load Vault files",
        params=params,
    )
    return {row["filename"]: row for row in payload.get("files", [])}


def _upload_bytes(
    client: httpx.Client,
    workspace_id: str,
    *,
    folder_id: str,
    filename: str,
    content: bytes,
    content_type: str,
) -> dict[str, Any]:
    existing = _existing_files(client, workspace_id, folder_id).get(filename)
    if existing:
        print(f"  [REUSE] Vault file {filename}", flush=True)
        return existing
    return _request(
        client,
        "POST",
        "/v1/vault/upload",
        expected=200,
        label=f"upload Vault file {filename}",
        params={"workspace_id": workspace_id, "folder_id": folder_id},
        files={"file": (filename, content, content_type)},
    )


def _seed_reference_vault(
    client: httpx.Client,
    workspace_id: str,
    folders: dict[str, str],
) -> dict[str, str]:
    documents = {
        "Atlas Data Center — Q2 asset report.txt": (
            folders["atlas"],
            """Atlas Data Center — Q2 2026\nOccupancy: 96.4%\nNOI: USD 12,450,000\nBudget NOI: USD 12,800,000\nDebt service: USD 8,960,000\nDSCR: 1.39x\nCapex incurred: USD 1,240,000\nThe primary tenant renewed 36,000 sqft through 2031.\n""",
        ),
        "Atlas Data Center — Q2 budget.txt": (
            folders["atlas"],
            """Atlas Data Center — 2026 budget\nQ2 NOI: USD 12,800,000\nTarget occupancy: 97.0%\nBudget capex: USD 1,100,000\nMinimum DSCR: 1.30x\n""",
        ),
        "US logistics market note — Q2 2026.txt": (
            folders["research"],
            """US logistics market note — Q2 2026\nPrime logistics vacancy remains below 5% in selected infill markets.\nNew construction starts have declined while renewal spreads remain positive.\nThis note is development fixture research and not licensed market data.\n""",
        ),
        "Acquisition screening template.txt": (
            folders["templates"],
            """Acquisition screening\n1. Transaction identity and source\n2. Reviewed operating evidence\n3. Acquisition economics\n4. Material matters\n5. Recommendation and evidence appendix\n""",
        ),
        "Evidence and assumption standard.txt": (
            folders["standards"],
            """Firm Standard\nSource facts, professional assumptions, deterministic calculations and human decisions must remain distinguishable. Material calculations require exact source lineage.\n""",
        ),
    }
    result: dict[str, str] = {}
    for filename, (folder_id, text) in documents.items():
        row = _upload_bytes(
            client,
            workspace_id,
            folder_id=folder_id,
            filename=filename,
            content=text.encode(),
            content_type="text/plain",
        )
        result[filename] = row["file_id"]

    lenders = {
        "Meridian Credit — term sheet.txt": (
            "Loan amount: USD 55,000,000\nRate: SOFR + 265 bps\nTerm: 5 years\n"
            "Amortization: 30 years\nOrigination fee: 0.75%\nMinimum DSCR: 1.25x\n"
        ),
        "Northstar Bank — term sheet.txt": (
            "Loan amount: USD 52,500,000\nRate: SOFR + 235 bps\nTerm: 7 years\n"
            "Amortization: 25 years\nOrigination fee: 0.50%\nMinimum DSCR: 1.30x\n"
        ),
        "Cedar Life — term sheet.txt": (
            "Loan amount: USD 50,000,000\nRate: 6.10% fixed\nTerm: 10 years\n"
            "Amortization: 30 years\nOrigination fee: 1.00%\nMinimum DSCR: 1.20x\n"
        ),
    }
    for filename, text in lenders.items():
        row = _upload_bytes(
            client,
            workspace_id,
            folder_id=folders["transactions"],
            filename=filename,
            content=text.encode(),
            content_type="text/plain",
        )
        result[filename] = row["file_id"]
    return result


def _policy_standard(
    client: httpx.Client,
    workspace_id: str,
) -> tuple[str, str]:
    policy_sets = _request(
        client,
        "GET",
        f"/v1/workspaces/{workspace_id}/firm-policy-sets",
        label="load Firm Standards",
    )
    rows = _items(policy_sets, "policy_sets")
    existing = next(
        (row for row in rows if row.get("name") == "Acquisition and Decision Standard"),
        None,
    )
    if existing:
        policy_set_id = str(existing.get("policy_set_id") or existing.get("id") or "")
        if not policy_set_id:
            raise WalkError("existing acquisition Standard has no identifier")
        standards = _request(
            client,
            "GET",
            "/v1/firm-intelligence/standards",
            label="load active Standard versions",
            params={"workspace_id": workspace_id, "policy_set_id": policy_set_id},
        )
        active = next(
            (row for row in standards.get("standards", []) if row["status"] == "active"),
            None,
        )
        if active:
            detail = _request(
                client,
                "GET",
                f"/v1/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{active['policy_version_id']}",
                label="check seeded Standard definition",
            )
            if any(rule["definition"].get("path") == "analysis.metrics.dscr" for rule in detail["rules"]):
                return policy_set_id, str(active["policy_version_id"])

    if existing:
        policy_set_id = str(existing.get("policy_set_id") or existing.get("id") or "")
        if not policy_set_id:
            raise WalkError("existing acquisition Standard has no identifier")
    else:
        policy_set = _request(
            client,
            "POST",
            f"/v1/workspaces/{workspace_id}/firm-policy-sets",
            expected=201,
            label="create acquisition and decision Standard",
            json={
                "name": "Acquisition and Decision Standard",
                "description": (
                    "Governs evidence, underwriting thresholds and independent authority for acquisition work."
                ),
            },
        )
        policy_set_id = str(policy_set["policy_set_id"])

    version = _request(
        client,
        "POST",
        f"/v1/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions",
        expected=201,
        label="create the active Standard version",
        json={
            "scope": {"deal_types": ["acquisition"], "asset_classes": ["mixed_use", "industrial", "logistics"]},
            "change_summary": "Initial development version with evidence and authority requirements.",
        },
    )
    version_id = str(version["policy_version_id"])
    rules = [
        {
            "rule_code": "ACQ-EVIDENCE-001",
            "category": "evidence",
            "rule_type": "required_evidence",
            "severity": "blocking",
            "title": "Reviewed operating evidence",
            "description": "Acquisition analysis requires a reviewed rent roll and operating statement.",
            "definition": {"document_kinds": ["rent_roll", "operating_statement"]},
            "failure_message": "Reviewed operating evidence is incomplete.",
            "position": 1,
        },
        {
            "rule_code": "ACQ-DSCR-001",
            "category": "underwriting",
            "rule_type": "threshold",
            "severity": "warning",
            "title": "Minimum base DSCR",
            "description": "The base case should maintain DSCR of at least 1.20x.",
            "definition": {"path": "analysis.metrics.dscr", "operator": "gte", "value": 1.2},
            "failure_message": "Base DSCR is below the firm threshold.",
            "exception_permitted": True,
            "required_approval_role": "Investment Committee",
            "position": 2,
        },
        {
            "rule_code": "ACQ-AUTH-001",
            "category": "decision_authority",
            "rule_type": "decision_authority",
            "severity": "blocking",
            "title": "Independent acquisition approval",
            "description": "A professional independent of the preparer must approve the final acquisition package.",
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
                "required_checkpoints": [
                    {
                        "code": "investment_committee",
                        "name": "Investment Committee",
                        "required_role": "Committee Member",
                        "minimum_assignments": 1,
                        "minimum_affirmative": 1,
                        "independent_of_preparer": True,
                    }
                ],
            },
            "failure_message": "Independent acquisition approval is incomplete.",
            "position": 3,
        },
    ]
    for rule in rules:
        _request(
            client,
            "POST",
            f"/v1/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}/rules",
            expected=201,
            label=f"define Standard rule {rule['rule_code']}",
            json=rule,
        )
    _request(
        client,
        "POST",
        f"/v1/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}/activate",
        label="activate the acquisition Standard",
        json={},
    )
    return policy_set_id, version_id


def _all_deals(client: httpx.Client, workspace_id: str) -> list[dict[str, Any]]:
    payload = _request(
        client,
        "GET",
        "/v1/deals",
        label="load all Deals",
        params={"workspace_id": workspace_id, "all_statuses": "true", "limit": 200},
    )
    return payload.get("deals", [])


def _create_deal(
    client: httpx.Client,
    workspace_id: str,
    spec: dict[str, Any],
) -> dict[str, Any]:
    instruction = dict(spec.get("_internal_authority") or {})
    existing = next(
        (row for row in _all_deals(client, workspace_id) if row.get("deal_code") == spec["deal_code"]),
        None,
    )
    if existing:
        print(f"  [REUSE] Deal {spec['name']}", flush=True)
        work = _request(
            client,
            "GET",
            "/v1/professional-work",
            label="load internal Deal authority",
            params={"workspace_id": workspace_id, "deal_context_id": existing["deal_id"], "limit": 200},
        )
        matching = next((row for row in work["items"] if row["title"] == instruction.get("title")), None)
        return {"deal": existing, "_internal_authority": matching}
    payload = {
        "workspace_id": workspace_id,
        "assigned_user_id": "dev-user",
        "metadata": {"_development_seed": SHOWCASE_MARKER},
        **{key: value for key, value in spec.items() if key != "_internal_authority"},
    }
    created = _request(
        client,
        "POST",
        "/v1/deals",
        expected=201,
        label=f"create Deal {spec['name']}",
        json=payload,
    )
    if instruction:
        work = _request(
            client,
            "POST",
            "/v1/professional-work",
            expected=201,
            label=f"establish internal authority for {spec['name']}",
            json={
                "workspace_id": workspace_id,
                "deal_context_id": created["deal"]["deal_id"],
                "assignment_type": instruction.get("assignment_type", "deal_review"),
                "title": instruction.get("title", spec["name"]),
                "purpose": instruction.get("purpose", f"Perform the instructed work for {spec['name']}"),
                "instructions": instruction.get("instructions"),
                "subjects": [
                    {
                        "subject_type": "deal",
                        "subject_id": created["deal"]["deal_id"],
                        "role": "primary",
                    }
                ],
                "expected_outputs": instruction.get("expected_outputs", []),
                "responsibility_manifest": {
                    "cyrenza_produces": ["Source-connected professional result"],
                    "client_provides": ["Complete and authorized evidence"],
                    "client_retains": ["Professional judgment and final authority"],
                },
                "owner_user_id": instruction.get("owner_user_id", "dev-user"),
                "reviewer_user_id": instruction.get("reviewer_user_id"),
                "due_at": instruction.get("due_at"),
            },
        )["professional_work"]
        created["_internal_authority"] = work
    return created


def _seed_deal_register(
    client: httpx.Client,
    workspace_id: str,
) -> dict[str, dict[str, Any]]:
    specs: list[dict[str, Any]] = [
        {
            "deal_code": "DEV-REFI-001",
            "name": "Harbor Point Refinancing",
            "deal_type": "refinance",
            "stage": "lender_market",
            "status": "active",
            "currency": "USD",
            "headline_amount_type": "requested_proceeds",
            "headline_amount": "28500000",
            "target_close_date": "2026-10-30",
            "property": {
                "name": "Harbor Point Offices",
                "asset_class": "office",
                "city": "Boston",
                "region": "Massachusetts",
                "country_code": "US",
                "gross_leasable_area": "210000",
                "area_unit": "sqft",
                "currency": "USD",
                "status": "owned",
            },
            "origin": {
                "channel": "asset_management",
                "reference": "2027 loan maturity review",
                "relationship": "Existing lender",
            },
            "participants": [
                {"role": "Borrower", "name": "Cyrenza Capital Fund I"},
                {"role": "Existing lender", "name": "Union Metropolitan Bank"},
            ],
            "critical_dates": [
                {"date_type": "loan_maturity", "date": "2027-03-31", "label": "Existing loan maturity"},
                {"date_type": "target_close", "date": "2026-10-30", "label": "Refinancing target close"},
            ],
            "_internal_authority": {
                "assignment_type": "refinance_analysis",
                "subject_type": "deal",
                "title": "Harbor Point refinancing alternatives",
                "purpose": "Reconcile the current debt position, compare refinancing proceeds and identify execution risk.",
                "instructions": "Compare lender terms against the current payoff and the firm's debt constraints.",
                "expected_outputs": ["lender_comparison", "refinance_recommendation"],
                "owner_user_id": "dev-user",
                "due_at": "2026-09-18T17:00:00Z",
            },
        },
        {
            "deal_code": "DEV-DEBT-001",
            "name": "Eastgate Logistics Debt Placement",
            "deal_type": "debt_placement",
            "stage": "term_sheets",
            "status": "active",
            "currency": "USD",
            "headline_amount_type": "requested_loan_amount",
            "headline_amount": "55000000",
            "property": {
                "name": "Eastgate Logistics Park",
                "asset_class": "logistics",
                "city": "Dallas",
                "region": "Texas",
                "country_code": "US",
                "gross_leasable_area": "620000",
                "area_unit": "sqft",
                "currency": "USD",
            },
            "origin": {"channel": "capital_plan", "reference": "Construction take-out financing"},
            "participants": [
                {"role": "Borrower", "name": "Eastgate Logistics JV"},
                {"role": "Debt adviser", "name": "Mason Capital Markets"},
            ],
            "critical_dates": [
                {"date_type": "term_sheet_selection", "date": "2026-09-11", "label": "Select preferred lender"}
            ],
            "_internal_authority": {
                "assignment_type": "debt_placement",
                "subject_type": "deal",
                "title": "Eastgate lender comparison",
                "purpose": "Establish the all-in economics and material conditions across received lender proposals.",
                "expected_outputs": ["source_connected_lender_comparison", "recommendation"],
                "owner_user_id": "dev-user",
                "due_at": "2026-09-08T17:00:00Z",
            },
        },
        {
            "deal_code": "DEV-DEV-001",
            "name": "Foundry District Development",
            "deal_type": "development",
            "stage": "construction",
            "status": "active",
            "currency": "GBP",
            "headline_amount_type": "total_development_cost",
            "headline_amount": "116000000",
            "property": {
                "name": "Foundry District",
                "asset_class": "mixed_use",
                "city": "Manchester",
                "region": "England",
                "country_code": "GB",
                "gross_leasable_area": "510000",
                "area_unit": "sqft",
                "currency": "GBP",
            },
            "origin": {"channel": "development_pipeline", "reference": "Approved business plan"},
            "participants": [
                {"role": "General contractor", "name": "North & Vale Construction"},
                {"role": "Senior lender", "name": "Crown Infrastructure Bank"},
            ],
            "critical_dates": [
                {"date_type": "practical_completion", "date": "2027-11-15", "label": "Practical completion"}
            ],
            "_internal_authority": {
                "assignment_type": "development_monitoring",
                "subject_type": "deal",
                "title": "Foundry cost-to-complete review",
                "purpose": "Reconcile committed costs, contingency and forecast funding through practical completion.",
                "expected_outputs": ["cost_to_complete", "draw_schedule", "development_risk_note"],
                "owner_user_id": "dev-user",
            },
        },
        {
            "deal_code": "DEV-LEASE-001",
            "name": "Meridian House Lease Renewal",
            "deal_type": "lease_transaction",
            "stage": "proposals",
            "status": "active",
            "currency": "GBP",
            "subject_label": "Level 4 and Level 5 renewal",
            "headline_amount_type": "annual_base_rent",
            "headline_amount": "1850000",
            "property": {
                "name": "Meridian House",
                "asset_class": "office",
                "city": "London",
                "region": "England",
                "country_code": "GB",
                "gross_leasable_area": "145000",
                "area_unit": "sqft",
                "currency": "GBP",
                "status": "owned",
            },
            "origin": {"channel": "lease_event", "reference": "Expiry within 12 months"},
            "participants": [
                {"role": "Tenant", "name": "Everlight Systems Ltd"},
                {"role": "Leasing adviser", "name": "Harcourt Real Estate"},
            ],
            "critical_dates": [
                {"date_type": "lease_expiry", "date": "2027-06-30", "label": "Current lease expiry"},
                {"date_type": "proposal_response", "date": "2026-09-22", "label": "Proposal response due"},
            ],
            "_internal_authority": {
                "assignment_type": "lease_proposal_comparison",
                "subject_type": "deal",
                "title": "Meridian House renewal economics",
                "purpose": "Compare the renewal proposals, concessions and controlling lease economics.",
                "expected_outputs": ["lease_comparison", "ner_and_npv", "recommendation"],
                "owner_user_id": "dev-user",
            },
        },
        {
            "deal_code": "DEV-DISP-001",
            "name": "Park Avenue Disposition",
            "deal_type": "disposition",
            "stage": "bids",
            "status": "on_hold",
            "currency": "USD",
            "headline_amount_type": "target_sale_value",
            "headline_amount": "88000000",
            "property": {
                "name": "Park Avenue Retail Collection",
                "asset_class": "retail",
                "city": "New York",
                "region": "New York",
                "country_code": "US",
                "gross_leasable_area": "172000",
                "area_unit": "sqft",
                "currency": "USD",
                "status": "owned",
            },
            "origin": {"channel": "hold_sell_review", "reference": "Fund maturity plan"},
            "participants": [{"role": "Sales broker", "name": "Stonebridge Capital Markets"}],
            "critical_dates": [{"date_type": "bid_deadline", "date": "2026-09-04", "label": "Initial bids due"}],
            "_internal_authority": {
                "assignment_type": "bid_comparison",
                "subject_type": "deal",
                "title": "Park Avenue bid comparison",
                "purpose": "Compare net proceeds, conditionality and execution risk across buyer bids.",
                "expected_outputs": ["bid_comparison", "net_proceeds", "execution_recommendation"],
                "owner_user_id": "dev-user",
                "attention_reason": "Two bids remain subject to financing and require a common net-proceeds basis.",
                "next_action": "Confirm the treatment of transfer tax before final comparison.",
            },
        },
        {
            "deal_code": "DEV-WORKOUT-001",
            "name": "Rivergate Loan Workout",
            "deal_type": "workout",
            "stage": "strategy",
            "status": "active",
            "currency": "USD",
            "headline_amount_type": "outstanding_exposure",
            "headline_amount": "31500000",
            "property": {
                "name": "Rivergate Apartments",
                "asset_class": "multifamily",
                "city": "Phoenix",
                "region": "Arizona",
                "country_code": "US",
                "gross_leasable_area": "386000",
                "area_unit": "sqft",
                "currency": "USD",
            },
            "origin": {"channel": "watchlist", "reference": "DSCR covenant breach"},
            "participants": [
                {"role": "Borrower", "name": "Rivergate Residential LLC"},
                {"role": "Special servicer", "name": "Redwood Loan Services"},
            ],
            "critical_dates": [
                {"date_type": "forbearance_expiry", "date": "2026-10-15", "label": "Current forbearance expiry"}
            ],
            "_internal_authority": {
                "assignment_type": "workout_alternatives",
                "subject_type": "deal",
                "title": "Rivergate recovery alternatives",
                "purpose": "Establish the current loan position and compare modification, sale and enforcement recoveries.",
                "expected_outputs": ["loan_position", "recovery_comparison", "recommended_strategy"],
                "owner_user_id": "dev-user",
                "attention_reason": "Updated borrower liquidity evidence is outstanding.",
                "next_action": "Request the August cash report and guarantor liquidity schedule.",
            },
        },
        {
            "deal_code": "DEV-ASSET-001",
            "name": "Atlas Data Center — Q2 Asset Review",
            "deal_type": "asset_review",
            "stage": "analysis",
            "status": "active",
            "currency": "USD",
            "property": {
                "name": "Atlas Data Center",
                "asset_class": "data_center",
                "city": "Ashburn",
                "region": "Virginia",
                "country_code": "US",
                "gross_leasable_area": "260000",
                "area_unit": "sqft",
                "currency": "USD",
                "status": "owned",
            },
            "origin": {"channel": "quarterly_reporting", "reference": "Q2 2026 reporting cycle"},
            "critical_dates": [
                {"date_type": "reporting_deadline", "date": "2026-09-07", "label": "Q2 investor report due"}
            ],
            "_internal_authority": {
                "assignment_type": "asset_performance_review",
                "subject_type": "deal",
                "title": "Atlas Q2 performance review",
                "purpose": "Reconcile actual Property performance against budget, debt requirements and the approved business plan.",
                "expected_outputs": ["performance_reconciliation", "covenant_position", "asset_review_note"],
                "owner_user_id": "dev-user",
            },
        },
        {
            "deal_code": "DEV-ARCHIVE-001",
            "name": "Cedar Grove Acquisition",
            "deal_type": "acquisition",
            "stage": "passed",
            "status": "archived",
            "currency": "USD",
            "headline_amount_type": "guide_price",
            "headline_amount": "24000000",
            "property": {
                "name": "Cedar Grove Industrial",
                "asset_class": "industrial",
                "city": "Atlanta",
                "region": "Georgia",
                "country_code": "US",
                "gross_leasable_area": "188000",
                "area_unit": "sqft",
                "currency": "USD",
                "status": "archived",
            },
            "origin": {"channel": "broker", "reference": "Regional broker process"},
            "_internal_authority": {
                "assignment_type": "acquisition_screening",
                "subject_type": "deal",
                "title": "Cedar Grove initial screening",
                "purpose": "Screen the opportunity against the firm's acquisition criteria.",
                "expected_outputs": ["screening_recommendation"],
                "owner_user_id": "dev-user",
            },
        },
    ]
    result: dict[str, dict[str, Any]] = {}
    for spec in specs:
        from cyrenza.cre.taxonomy import DEAL_INITIAL_ASSIGNMENT_TYPES

        instruction = spec["_internal_authority"]
        instruction["assignment_type"] = DEAL_INITIAL_ASSIGNMENT_TYPES[spec["deal_type"]]
        attention = {key: instruction.pop(key) for key in ("attention_reason", "next_action") if key in instruction}
        if spec.get("headline_amount_type") == "target_sale_value":
            spec["headline_amount_type"] = "target_sale_price"
        created = _create_deal(client, workspace_id, spec)
        deal = created["deal"]
        result[spec["deal_code"]] = deal
        work = created.get("_internal_authority")
        if work and work.get("status") == "scoped" and spec["status"] != "archived":
            _request(
                client,
                "PATCH",
                f"/v1/professional-work/{work['professional_work_id']}",
                label=f"begin {work['title']}",
                json={
                    "expected_version": work["version"],
                    "change_summary": "Begin the seeded representative assignment.",
                    "status": "in_progress",
                    **attention,
                },
            )
    return result


def _full_acquisition(
    client: httpx.Client,
    workspace_id: str,
    folder_id: str,
    *,
    approver_id: str,
    approver_headers: dict[str, str],
) -> dict[str, Any]:
    existing = next(
        (row for row in _all_deals(client, workspace_id) if row.get("deal_code") == "DEV-ACQ-001"),
        None,
    )
    if existing:
        print("  [REUSE] Atlantic Quarter acquisition", flush=True)
        detail = _request(
            client,
            "GET",
            f"/v1/deals/{existing['deal_id']}",
            label="load Atlantic Quarter Deal",
        )
        return detail.get("deal", detail)

    created_context = _create_deal(
        client,
        workspace_id,
        {
            "name": "Atlantic Quarter Acquisition",
            "deal_code": "DEV-ACQ-001",
            "deal_type": "acquisition",
            "stage": "due_diligence",
            "status": "active",
            "currency": "ZAR",
            "headline_amount_type": "purchase_price",
            "headline_amount": "185000000",
            "target_price": "185000000",
            "as_of_date": "2026-05-31",
            "target_close_date": "2026-11-30",
            "property": {
                "name": "Atlantic Quarter",
                "asset_class": "mixed_use",
                "property_code": "DEV-AQ-001",
                "address_line_1": "Sea Point Main Road",
                "city": "Cape Town",
                "region": "Western Cape",
                "country_code": "ZA",
                "gross_leasable_area": "10440",
                "area_unit": "sqm",
                "currency": "ZAR",
            },
            "critical_dates": [
                {"date_type": "diligence_expiry", "date": "2026-09-30", "label": "Diligence expiry"},
                {"date_type": "target_close", "date": "2026-11-30", "label": "Target close"},
            ],
            "_internal_authority": {
                "assignment_type": "acquisition_analysis",
                "title": "Atlantic Quarter acquisition underwriting",
                "purpose": "Reconcile the acquisition evidence and establish the transaction case.",
                "expected_outputs": ["source review", "acquisition economics", "recommendation"],
                "owner_user_id": "dev-user",
                "reviewer_user_id": approver_id,
            },
        },
    )
    return created_context["deal"]


def _independent_tabular(
    client: httpx.Client,
    workspace_id: str,
    deals: dict[str, dict[str, Any]],
    files: dict[str, str],
) -> str:
    existing = _request(
        client,
        "GET",
        "/v1/professional-work",
        label="load internal authority for independent Tabular",
        params={"workspace_id": workspace_id, "include_archived": "true", "limit": 200},
    )
    prior = next(
        (row for row in existing.get("items", []) if row.get("title") == "Lender term-sheet comparison"),
        None,
    )
    lender_ids = [
        files["Meridian Credit — term sheet.txt"],
        files["Northstar Bank — term sheet.txt"],
        files["Cedar Life — term sheet.txt"],
    ]
    work = (
        prior
        or _request(
            client,
            "POST",
            "/v1/professional-work",
            expected=201,
            label="establish internal authority for lender comparison",
            json={
                "workspace_id": workspace_id,
                "assignment_type": "lender_comparison",
                "title": "Lender term-sheet comparison",
                "purpose": "Compare the material economics and conditions across three lender proposals without fabricating a Deal.",
                "instructions": "Establish proceeds, pricing, term, amortization, fees and minimum DSCR. Preserve the exact source for every material result.",
                "subjects": [
                    {"subject_type": "document", "subject_id": item, "role": "primary" if index == 0 else "supporting"}
                    for index, item in enumerate(lender_ids)
                ],
                "evidence": [
                    {
                        "vault_file_id": item,
                        "role": "primary" if index == 0 else "supporting",
                        "declared_document_kind": "lender_term_sheet",
                    }
                    for index, item in enumerate(lender_ids)
                ],
                "expected_outputs": ["source_connected_lender_comparison"],
                "responsibility_manifest": {
                    "cyrenza_produces": ["Establish and compare supplied lender terms"],
                    "client_provides": ["Current lender proposals and financing strategy"],
                    "client_retains": ["Approve the comparison; make financing commitments"],
                },
                "scope": {"lender_count": 3, "comparison_basis": "all-in financing economics"},
                "exclusions": ["Legal advice", "Commitment on behalf of any lender"],
                "owner_user_id": "dev-user",
                "deal_context_id": None,
                "next_action": "Review the completed source-connected comparison.",
            },
        )["professional_work"]
    )
    work_id = work["professional_work_id"]
    asyncio.run(_seed_lender_tabular(workspace_id=workspace_id, work_id=work_id))
    return work_id


async def _seed_lender_tabular(*, workspace_id: str, work_id: str) -> str:
    """Create one canonical, populated Tabular fixture beneath internal authority."""
    from sqlalchemy import select
    from sqlalchemy.engine import make_url

    from cyrenza.config import get_settings
    from cyrenza.cre.tabular_structure import create_work_schedule
    from cyrenza.db import get_session_factory, init_db, set_current_tenant
    from cyrenza.models import (
        ProfessionalWorkEvidenceRow,
        ProfessionalWorkRow,
        TabularCellRow,
        TabularColumnRow,
        TabularSubjectRow,
        TabularTableRow,
        VaultFileRow,
    )

    settings = get_settings()
    url = make_url(settings.database_url)
    if (
        settings.environment != "development"
        or url.host not in {"localhost", "127.0.0.1", "::1"}
        or url.database != "cyrenza_cre_enterprise"
    ):
        raise WalkError("Tabular fixture persistence requires the local development database")
    await init_db()
    set_current_tenant("dev-tenant")
    factory = get_session_factory()
    async with factory() as session:
        work = await session.get(ProfessionalWorkRow, work_id)
        if work is None or work.workspace_id != workspace_id:
            raise WalkError("Canonical Tabular fixture authority is unavailable")
        table = await session.scalar(
            select(TabularTableRow).where(
                TabularTableRow.professional_work_id == work.id,
                TabularTableRow.title == "Lender comparison",
            )
        )
        if table is None:
            table = await create_work_schedule(
                session,
                work=work,
                user_id="dev-user",
                title="Lender comparison",
                purpose="Compare material lender economics and conditions.",
                row_subject_type="document",
                source_strategy="work_evidence",
                columns=[
                    {
                        "key": "loan_amount",
                        "label": "Loan amount",
                        "mode": "extraction",
                        "data_type": "money",
                        "instruction": "Establish the offered loan amount.",
                        "is_required": True,
                    },
                    {
                        "key": "pricing",
                        "label": "Pricing",
                        "mode": "extraction",
                        "data_type": "text",
                        "instruction": "Establish the interest-rate pricing.",
                        "is_required": True,
                    },
                    {
                        "key": "term",
                        "label": "Term",
                        "mode": "extraction",
                        "data_type": "text",
                        "instruction": "Establish the loan term.",
                        "is_required": True,
                    },
                    {
                        "key": "amortization",
                        "label": "Amortization",
                        "mode": "extraction",
                        "data_type": "text",
                        "instruction": "Establish the amortization period.",
                        "is_required": True,
                    },
                    {
                        "key": "fee",
                        "label": "Fee",
                        "mode": "extraction",
                        "data_type": "percent",
                        "instruction": "Establish the origination fee.",
                        "is_required": True,
                    },
                    {
                        "key": "minimum_dscr",
                        "label": "Minimum DSCR",
                        "mode": "extraction",
                        "data_type": "number",
                        "instruction": "Establish the minimum DSCR covenant.",
                        "is_required": True,
                    },
                ],
            )
        columns = list(
            (await session.scalars(select(TabularColumnRow).where(TabularColumnRow.tabular_id == table.id))).all()
        )
        rows = list(
            (
                await session.scalars(
                    select(TabularSubjectRow)
                    .where(TabularSubjectRow.tabular_id == table.id)
                    .order_by(TabularSubjectRow.position)
                )
            ).all()
        )
        evidence = list(
            (
                await session.scalars(
                    select(ProfessionalWorkEvidenceRow).where(
                        ProfessionalWorkEvidenceRow.professional_work_id == work.id
                    )
                )
            ).all()
        )
        evidence_by_file = {item.vault_file_id: item for item in evidence}
        offers = [
            {
                "loan_amount": (51000000, "$51.0m"),
                "pricing": ("SOFR + 2.65%", "SOFR + 2.65%"),
                "term": ("5 years", "5 years"),
                "amortization": ("30 years", "30 years"),
                "fee": (0.0075, "0.75%"),
                "minimum_dscr": (1.25, "1.25x"),
            },
            {
                "loan_amount": (50000000, "$50.0m"),
                "pricing": ("SOFR + 2.40%", "SOFR + 2.40%"),
                "term": ("5 years", "5 years"),
                "amortization": ("25 years", "25 years"),
                "fee": (0.005, "0.50%"),
                "minimum_dscr": (1.30, "1.30x"),
            },
            {
                "loan_amount": (47500000, "$47.5m"),
                "pricing": ("6.10% fixed", "6.10% fixed"),
                "term": ("7 years", "7 years"),
                "amortization": ("30 years", "30 years"),
                "fee": (0.01, "1.00%"),
                "minimum_dscr": (1.20, "1.20x"),
            },
        ]
        for row_index, row in enumerate(rows):
            row.review_status = "verified"
            row.is_locked = True
            file_row = await session.get(VaultFileRow, row.subject_id) if row.subject_id else None
            source = evidence_by_file.get(row.subject_id or "")
            for column in columns:
                cell = await session.scalar(
                    select(TabularCellRow).where(
                        TabularCellRow.row_id == row.id,
                        TabularCellRow.column_id == column.id,
                    )
                )
                if cell is None:
                    continue
                value, display = offers[min(row_index, len(offers) - 1)][column.key]
                cell.value = value
                cell.display_value = display
                cell.execution_status = "completed"
                cell.review_status = "verified"
                cell.is_locked = True
                cell.reviewed_by_user_id = "dev-user"
                cell.reviewed_at = datetime.now(UTC)
                cell.verified_by_user_id = "dev-user"
                cell.verified_at = datetime.now(UTC)
                cell.basis = "Controlled development fixture established from the named term sheet."
                cell.provenance_sources = [
                    {
                        "source_type": "vault_file",
                        "source_id": source.id if source else (row.subject_id or row.id),
                        "vault_file_id": row.subject_id,
                        "vault_file_version": source.vault_file_version if source else 1,
                        "filename": file_row.filename if file_row else row.label,
                        "label": file_row.filename if file_row else row.label,
                        "quoted_text": f"Controlled term-sheet value for {column.label}: {display}.",
                        "source_locator": {"section": column.label},
                    }
                ]
        table.status = "ready"
        await session.commit()
        return table.id


async def _persist_history_and_performance(
    *,
    workspace_id: str,
    deals: dict[str, dict[str, Any]],
    work_id: str,
    files: dict[str, str],
) -> None:
    from sqlalchemy import select
    from sqlalchemy.engine import make_url

    from cyrenza.config import get_settings
    from cyrenza.cre.property_performance import compare_property_performance
    from cyrenza.db import get_session_factory, init_db, set_current_tenant
    from cyrenza.models import (
        ConversationRow,
        DealUnderwritingRunRow,
        FirmIntelligenceRecordRow,
        MessageRow,
        ProfessionalWorkRow,
        PropertyPerformancePeriodRow,
        PropertySurveillanceReviewRow,
        TabularTableRow,
        WorkspaceRow,
    )

    settings = get_settings()
    url = make_url(settings.database_url)
    if (
        settings.environment != "development"
        or url.host not in {"localhost", "127.0.0.1", "::1"}
        or url.database != "cyrenza_cre_enterprise"
    ):
        raise WalkError("Fixture persistence requires the exact local development database")
    await init_db()
    set_current_tenant("dev-tenant")
    factory = get_session_factory()
    async with factory() as session:
        workspace = await session.get(WorkspaceRow, workspace_id)
        if (
            workspace is None
            or workspace.tenant_id != "dev-tenant"
            or workspace.name != SHOWCASE_NAME
            or (workspace.settings or {}).get("_development_seed") != SHOWCASE_MARKER
        ):
            raise WalkError("Fixture persistence must target the seeded development workspace")
        existing = await session.scalar(
            select(ConversationRow.id)
            .where(
                ConversationRow.tenant_id == "dev-tenant",
                ConversationRow.workspace_id == workspace_id,
                ConversationRow.metadata_["_development_seed"].as_string() == SHOWCASE_MARKER,
            )
            .limit(1)
        )
        if not existing:
            now = datetime.now(UTC)
            lender_table_id = await session.scalar(
                select(TabularTableRow.id).where(
                    TabularTableRow.professional_work_id == work_id,
                    TabularTableRow.title == "Lender comparison",
                )
            )
            conversations = [
                (
                    "What requires attention across the firm?",
                    None,
                    None,
                    "Which active matters require attention this week?",
                    "Rivergate requires updated borrower liquidity evidence before the recovery comparison can be completed. Park Avenue still needs a common transfer-tax treatment across the two conditional bids. Eastgate has a lender-selection date approaching; its lender comparison is the next reviewable item. Everything else can continue without a material client clarification.",
                ),
                (
                    "Atlantic Quarter decision",
                    deals.get("DEV-ACQ-001", {}).get("deal_id"),
                    None,
                    "Why was Atlantic Quarter approved?",
                    "Atlantic Quarter advanced because the reviewed rent roll and operating statement supported the normalized operating case and the identified lease rollover was carried explicitly in the downside case. Final investment authority remains with the firm's authorized professionals.",
                ),
                (
                    "Lender comparison",
                    None,
                    lender_table_id,
                    "Compare the three lender term sheets and tell me what matters.",
                    "Northstar offers the lowest floating spread but carries the tightest DSCR requirement and shorter amortization. Cedar provides the longest fixed-rate certainty with the lowest minimum DSCR, but at lower proceeds and the highest fee. Meridian maximizes proceeds and sits between them on covenant pressure. The source-connected table preserves the comparison; lender selection remains with the client.",
                ),
                (
                    "Atlas Q2 performance",
                    deals.get("DEV-ASSET-001", {}).get("deal_id"),
                    None,
                    "How did Atlas perform against budget in Q2?",
                    "Atlas remained operationally strong at 96.4% occupancy and 1.39x DSCR. NOI was USD 350,000 below budget and capex was USD 140,000 above budget, so the period is adverse to plan without indicating current debt distress. The renewed primary-tenant space improves forward income durability.",
                ),
            ]
            for index, (title, deal_id, focused_tabular_id, user_text, assistant_text) in enumerate(conversations):
                conv_id = str(uuid.uuid4())
                metadata: dict[str, Any] = {"_development_seed": SHOWCASE_MARKER}
                if focused_tabular_id:
                    metadata["active_tabular_context"] = {
                        "tabular_id": focused_tabular_id,
                        "selection": None,
                    }
                conversation = ConversationRow(
                    id=conv_id,
                    tenant_id="dev-tenant",
                    workspace_id=workspace_id,
                    user_id="dev-user",
                    title=f"Development example — {title}",
                    agent_id="cyrenza",
                    deal_id=deal_id,
                    status="active",
                    message_count=2,
                    total_tokens=max(1, (len(user_text) + len(assistant_text)) // 4),
                    metadata_=metadata,
                    created_at=now - timedelta(hours=12 - index * 2),
                    updated_at=now - timedelta(hours=11 - index * 2),
                )
                session.add(conversation)
                await session.flush()
                session.add_all(
                    [
                        MessageRow(
                            id=str(uuid.uuid4()),
                            conversation_id=conv_id,
                            tenant_id="dev-tenant",
                            role="user",
                            content=user_text,
                            sequence=0,
                            token_count=max(1, len(user_text) // 4),
                            created_at=conversation.created_at,
                        ),
                        MessageRow(
                            id=str(uuid.uuid4()),
                            conversation_id=conv_id,
                            tenant_id="dev-tenant",
                            role="assistant",
                            content="Development fixture: this is a seeded conversation for interface review, not a live assistant response.\n\n"
                            + assistant_text,
                            sequence=1,
                            token_count=max(1, len(assistant_text) // 4),
                            agent_id="cyrenza",
                            model="development-fixture",
                            stop_reason="end_turn",
                            tool_calls=(
                                [
                                    {
                                        "id": f"seed-tabular-{index}",
                                        "presentation": {
                                            "kind": "resource",
                                            "title": "Lender comparison",
                                            "reference": {
                                                "kind": "tabular",
                                                "id": focused_tabular_id,
                                                "title": "Lender comparison",
                                            },
                                        },
                                    }
                                ]
                                if focused_tabular_id
                                else []
                            ),
                            created_at=conversation.updated_at,
                        ),
                    ]
                )

        precedent = await session.scalar(
            select(FirmIntelligenceRecordRow).where(
                FirmIntelligenceRecordRow.tenant_id == "dev-tenant",
                FirmIntelligenceRecordRow.workspace_id == workspace_id,
                FirmIntelligenceRecordRow.record_type == "published_precedent",
            )
        )
        if precedent is None:
            now = datetime.now(UTC)
            session.add(
                FirmIntelligenceRecordRow(
                    tenant_id="dev-tenant",
                    workspace_id=workspace_id,
                    record_type="published_precedent",
                    title="Atlantic Quarter acquisition decision",
                    summary="Why the firm advanced a mixed-use acquisition on a reviewed operating case with explicit lease-rollover downside.",
                    content={
                        "publication_status": "published",
                        "family": "precedent",
                        "source_key": "development-atlantic-quarter-decision",
                        "published_at": now.isoformat(),
                        "published_by_user_id": "dev-user",
                        "snapshot": {
                            "decision": "approved",
                            "recommendation": "Advance on the reviewed operating basis.",
                            "material_conditions": [
                                "Carry near-term lease rollover and leasing costs in the downside case.",
                                "Final authority remains with the firm's authorized professionals.",
                            ],
                        },
                    },
                    source_links={},
                    tags=["firm_publication", "precedent", "development_fixture"],
                    asset_class="mixed_use",
                    deal_type="acquisition",
                    city="Cape Town",
                    region="Western Cape",
                    country_code="ZA",
                    effective_at=now - timedelta(days=30),
                    created_by_user_id="dev-user",
                )
            )
        performance_publication = await session.scalar(
            select(FirmIntelligenceRecordRow).where(
                FirmIntelligenceRecordRow.tenant_id == "dev-tenant",
                FirmIntelligenceRecordRow.workspace_id == workspace_id,
                FirmIntelligenceRecordRow.record_type == "published_performance",
            )
        )
        if performance_publication is None:
            now = datetime.now(UTC)
            session.add(
                FirmIntelligenceRecordRow(
                    tenant_id="dev-tenant",
                    workspace_id=workspace_id,
                    record_type="published_performance",
                    title="Atlas Data Center — Q2 performance learning",
                    summary="Operational occupancy remained strong, while NOI and capex were adverse to the approved quarterly plan.",
                    content={
                        "publication_status": "published",
                        "family": "performance",
                        "source_key": "development-atlas-q2-performance",
                        "published_at": now.isoformat(),
                        "published_by_user_id": "dev-user",
                        "snapshot": {
                            "measurement_period": {"start": "2026-04-01", "end": "2026-06-30"},
                            "performance_state": "adverse_to_plan",
                            "largest_material_variance": {
                                "metric": "noi",
                                "direction": "adverse",
                                "amount": -350000,
                                "currency": "USD",
                            },
                        },
                    },
                    source_links={},
                    tags=["firm_publication", "performance", "development_fixture"],
                    asset_class="data_center",
                    deal_type="asset_review",
                    city="Ashburn",
                    region="Virginia",
                    country_code="US",
                    effective_at=datetime(2026, 6, 30, tzinfo=UTC),
                    created_by_user_id="dev-user",
                )
            )

        asset_deal = deals.get("DEV-ASSET-001")
        if asset_deal:
            property_id = asset_deal.get("property_id")
            work = await session.scalar(
                select(ProfessionalWorkRow)
                .where(
                    ProfessionalWorkRow.tenant_id == "dev-tenant",
                    ProfessionalWorkRow.workspace_id == workspace_id,
                    ProfessionalWorkRow.deal_context_id == asset_deal["deal_id"],
                )
                .order_by(ProfessionalWorkRow.created_at.asc())
                .limit(1)
            )
            if property_id and work:
                period = await session.scalar(
                    select(PropertyPerformancePeriodRow).where(
                        PropertyPerformancePeriodRow.property_id == property_id,
                        PropertyPerformancePeriodRow.period_start == date(2026, 4, 1),
                        PropertyPerformancePeriodRow.period_end == date(2026, 6, 30),
                    )
                )
                if not period:
                    period = PropertyPerformancePeriodRow(
                        tenant_id="dev-tenant",
                        workspace_id=workspace_id,
                        property_id=property_id,
                        professional_work_id=work.id,
                        period_start=date(2026, 4, 1),
                        period_end=date(2026, 6, 30),
                        period_type="quarterly",
                        status="approved",
                        actual_metrics={"noi": 12450000, "occupancy": 0.964, "dscr": 1.39, "capex": 1240000},
                        budget_metrics={"noi": 12800000, "occupancy": 0.97, "dscr": 1.42, "capex": 1100000},
                        business_plan_metrics={"noi": 12600000, "occupancy": 0.96, "dscr": 1.35, "capex": 1200000},
                        operating_statement={"noi": 12450000, "operating_expenses": 6850000},
                        rent_roll_summary={"occupancy": 0.964, "renewed_area_sqft": 36000},
                        debt_snapshot={"debt_service": 8960000, "dscr": 1.39},
                        valuation_snapshot={"value": 182000000, "cap_rate": 0.0684},
                        capex_snapshot={"actual": 1240000, "budget": 1100000},
                        source_links={
                            "actuals": files["Atlas Data Center — Q2 asset report.txt"],
                            "budget": files["Atlas Data Center — Q2 budget.txt"],
                            "_development_seed": SHOWCASE_MARKER,
                        },
                        approved_by_user_id="dev-user",
                        approved_at=datetime.now(UTC) - timedelta(days=7),
                        created_by_user_id="dev-user",
                    )
                    session.add(period)
                    await session.flush()
                baseline = await session.scalar(
                    select(DealUnderwritingRunRow).where(
                        DealUnderwritingRunRow.deal_id == asset_deal["deal_id"],
                        DealUnderwritingRunRow.source_snapshot["_development_seed"].as_string() == SHOWCASE_MARKER,
                    )
                )
                if baseline is None:
                    baseline = DealUnderwritingRunRow(
                        tenant_id="dev-tenant",
                        workspace_id=workspace_id,
                        deal_id=asset_deal["deal_id"],
                        professional_work_id=work.id,
                        status="completed",
                        review_status="approved",
                        review_note="Synthetic historical baseline for development UI inspection; not a production underwriting run.",
                        source_snapshot={
                            "_development_seed": SHOWCASE_MARKER,
                            "budget_file_id": files["Atlas Data Center — Q2 budget.txt"],
                        },
                        assumptions={
                            "basis": "Seeded historical operating plan; quarterly USD amounts",
                            "_development_seed": SHOWCASE_MARKER,
                        },
                        metrics=dict(period.business_plan_metrics),
                        warnings=["Development fixture. No real customer baseline or professional review is asserted."],
                        created_by_user_id="dev-user",
                        completed_at=datetime.now(UTC),
                    )
                    session.add(baseline)
                    await session.flush()
                comparison_row = await session.scalar(
                    select(PropertySurveillanceReviewRow).where(
                        PropertySurveillanceReviewRow.performance_period_id == period.id,
                        PropertySurveillanceReviewRow.baseline_underwriting_run_id == baseline.id,
                    )
                )
                if comparison_row is None:
                    comparison, exceptions = compare_property_performance(
                        actual=period.actual_metrics,
                        underwriting=baseline.metrics,
                        budget=period.budget_metrics,
                        business_plan=period.business_plan_metrics,
                        materiality_thresholds={"noi": 0.02, "occupancy": 0.02, "dscr": 0.05, "capex": 0.10},
                    )
                    session.add(
                        PropertySurveillanceReviewRow(
                            tenant_id="dev-tenant",
                            workspace_id=workspace_id,
                            property_id=property_id,
                            professional_work_id=work.id,
                            performance_period_id=period.id,
                            baseline_deal_id=asset_deal["deal_id"],
                            baseline_underwriting_run_id=baseline.id,
                            status="ready_for_review",
                            comparison=comparison,
                            exceptions=exceptions,
                            requires_reunderwriting=bool(exceptions),
                            recommended_deal_type="asset_review" if exceptions else None,
                            created_by_user_id="dev-user",
                        )
                    )
        await session.commit()


def _verify(client: httpx.Client, workspace_id: str) -> None:
    checks = {
        "Deals": ("/v1/deals", {"workspace_id": workspace_id, "all_statuses": "true", "limit": 200}, "deals", 9),
        "Internal authority": (
            "/v1/professional-work",
            {"workspace_id": workspace_id, "include_archived": "true", "limit": 200},
            "items",
            9,
        ),
        "Firm Standards": ("/v1/firm-intelligence/standards", {"workspace_id": workspace_id}, "standards", 1),
        "Deal Precedent": ("/v1/firm-intelligence/precedent", {"workspace_id": workspace_id}, "precedents", 1),
        "Performance Learning": ("/v1/firm-intelligence/performance", {"workspace_id": workspace_id}, "performance", 1),
        "Conversations": ("/v1/conversations", {"workspace_id": workspace_id}, "", 4),
    }
    for label, (path, params, key, minimum) in checks.items():
        payload = _request(client, "GET", path, label=f"verify {label}", params=params)
        if isinstance(payload, list):
            count = len(payload)
        elif key:
            count = len(payload.get(key, []))
        else:
            count = 0
        if count < minimum:
            raise WalkError(f"{label} is under-populated: expected at least {minimum}, got {count}")
        print(f"    {label}: {count}", flush=True)
    pending_folders: list[str | None] = [None]
    file_count = folder_count = 0
    while pending_folders:
        folder_id = pending_folders.pop()
        file_count += len(_existing_files(client, workspace_id, folder_id))
        params = {"workspace_id": workspace_id}
        if folder_id:
            params["parent_id"] = folder_id
        children = _request(
            client, "GET", "/v1/vault/folders", params=params, label="verify preserved folder hierarchy"
        )
        pending_folders.extend(row["id"] for row in children)
        folder_count += len(children)
    if file_count < 20 or folder_count < 10:
        raise WalkError(f"Vault is under-populated: {file_count} files in {folder_count} folders")
    print(f"    Vault: {file_count} current files, {folder_count} folders", flush=True)


def _seed_additional_evidence(
    client: httpx.Client,
    workspace_id: str,
    folders: dict[str, str],
    deals: dict[str, dict[str, Any]],
    files: dict[str, str],
) -> None:
    """Fill ongoing matters with actual persisted, explicitly fictional files."""
    examples = {
        "DEV-REFI-001": (
            "loan_statement",
            "Current loan position",
            "Borrower: Harbor Point Offices\nOutstanding principal: USD 26000000\nMaturity: 2027-03-31\nCurrent interest rate: 5.85%\nAnnual debt service: USD 1940000\nRequested proceeds: USD 28500000\nThe updated lender payoff statement is outstanding.",
        ),
        "DEV-DEV-001": (
            "construction_budget",
            "Cost to complete",
            "Project: Foundry District\nCurrency: GBP\nOriginal budget: 110000000\nApproved changes: 6000000\nRevised budget: 116000000\nCosts incurred: 47500000\nRemaining committed costs: 62200000\nUncommitted contingency: 6300000\nPractical completion: 2027-11-15",
        ),
        "DEV-LEASE-001": (
            "lease_proposal",
            "Renewal proposal",
            "Property: Meridian House\nTenant: Everlight Systems Ltd\nPremises: Levels 4 and 5\nAnnual base rent: GBP 1850000\nProposed term: 10 years\nRent-free period: 9 months\nTenant improvement allowance: GBP 500000\nBreak option: Year 5, subject to 12 months notice\nStatus: Unsigned proposal; not controlling lease evidence.",
        ),
        "DEV-DISP-001": (
            "sale_bids",
            "Buyer bid summary",
            "Property: Park Avenue Retail Collection\nBid A: USD 88000000, financing condition, 60 days diligence, 30 days to close\nBid B: USD 86000000, all cash, 30 days diligence, 15 days to close\nBroker fee: 1.0%\nTransfer-tax allocation has not been confirmed. Do not compare net proceeds until resolved.",
        ),
        "DEV-WORKOUT-001": (
            "default_notice",
            "Covenant and maturity position",
            "Property: Rivergate Apartments\nOutstanding loan balance: USD 31500000\nReported DSCR: 0.94x\nMinimum covenant DSCR: 1.20x\nForbearance expires: 2026-10-15\nBorrower liquidity: Not supplied\nThe recovery comparison requires the current borrower cash report and guarantor liquidity evidence.",
        ),
        "DEV-ARCHIVE-001": (
            "broker_correspondence",
            "Screening record",
            "Property: Cedar Grove Industrial\nGuide price: USD 24000000\nGLA: 188000 sqft\nScreening conclusion: Passed due to insufficient evidence of tenant renewal and business-plan fit.\nThis archived example preserves its initial instruction and source correspondence.",
        ),
    }
    for code, (kind, title, body) in examples.items():
        deal = deals[code]
        folder = _folder(client, workspace_id, deal["name"], parent_id=folders["transactions"])
        filename = f"{title} — development example.txt"
        file = _upload_bytes(
            client,
            workspace_id,
            folder_id=folder["id"],
            filename=filename,
            content=("CONTROLLED DEVELOPMENT FIXTURE — not a real property or client document.\n\n" + body).encode(),
            content_type="text/plain",
        )
        _link_seed_evidence(client, deal["deal_id"], file.get("file_id") or file["id"], kind)
    for filename in (
        "Meridian Credit — term sheet.txt",
        "Northstar Bank — term sheet.txt",
        "Cedar Life — term sheet.txt",
    ):
        _link_seed_evidence(client, deals["DEV-DEBT-001"]["deal_id"], files[filename], "lender_term_sheet")
    for filename in ("Atlas Data Center — Q2 asset report.txt", "Atlas Data Center — Q2 budget.txt"):
        _link_seed_evidence(client, deals["DEV-ASSET-001"]["deal_id"], files[filename], "operating_metrics")

    # Exercise the real durable folder import contract, including idempotent replay.
    documents = [
        (
            "Examples/Leases/Base lease.txt",
            "DEVELOPMENT FIXTURE\nLease: Meridian House, floors 4-5\nAnnual rent: GBP 1720000\nExpiry: 2027-06-30\nExecuted base document for hierarchy inspection.",
        ),
        (
            "Examples/Leases/Amendments/First amendment.txt",
            "DEVELOPMENT FIXTURE\nFirst amendment to Meridian House lease\nEffective: 2025-07-01\nAnnual rent: GBP 1771600\nOther base lease terms unchanged.",
        ),
        (
            "Examples/Research/Market evidence note.txt",
            "DEVELOPMENT FIXTURE\nResearch material is not an adopted Firm Standard. Sources and as-of dates must remain explicit.",
        ),
    ]
    imported = _request(
        client,
        "POST",
        "/v1/vault/upload/folder",
        label="preserve a nested evidence folder import",
        params={"workspace_id": workspace_id},
        headers={"Idempotency-Key": f"{SHOWCASE_MARKER}-nested-v1"},
        data={
            "manifest": json.dumps(
                {
                    "source_label": "Development folder import",
                    "files": [{"relative_path": path} for path, _ in documents],
                }
            )
        },
        files=[("files", (path.rsplit("/", 1)[-1], body.encode(), "text/plain")) for path, body in documents],
    )
    if imported.get("status") not in {"completed", "processing"}:
        raise WalkError(f"Nested import did not complete: {imported.get('status')}")


def _link_seed_evidence(client: httpx.Client, deal_id: str, file_id: str, kind: str) -> None:
    documents = _request(client, "GET", f"/v1/deals/{deal_id}/documents", label="check existing evidence relationship")[
        "documents"
    ]
    if any(row["vault_file_id"] == file_id for row in documents):
        return
    deadline = time.monotonic() + EXTRACTION_TIMEOUT_S
    while time.monotonic() < deadline:
        response = client.get(f"/v1/vault/files/{file_id}")
        if response.status_code == 404:
            time.sleep(1)
            continue
        if response.status_code != 200:
            raise WalkError(
                "wait for source security processing: "
                f"expected 200 or temporary 404, got {response.status_code}: {response.text[:1200]}"
            )
        source = response.json()
        if source["status"] == "ready":
            break
        if source["status"] in {"failed", "deleted"} or source.get("error_message"):
            raise WalkError(f"Evidence is not safely available: {source['status']}")
        time.sleep(1)
    else:
        raise WalkError("Source security processing timed out")
    _request(
        client,
        "POST",
        f"/v1/deals/{deal_id}/documents",
        expected=201,
        label="link canonical evidence to the Deal",
        json={
            "vault_file_id": file_id,
            "document_kind": kind,
            "source_party": "Controlled development fixture",
            "metadata": {"_development_seed": SHOWCASE_MARKER},
        },
    )


def _seed_vault_lifecycle(client: httpx.Client, workspace_id: str, folders: dict[str, str]) -> None:
    filename = "US logistics market note — Q2 2026.txt"
    note = _existing_files(client, workspace_id, folders["research"])[filename]
    versions = _request(
        client, "GET", f"/v1/vault/files/{note['file_id']}/versions", label="inspect preserved research versions"
    )
    if len(versions) < 2:
        _request(
            client,
            "POST",
            "/v1/vault/upload",
            label="create a second source version without erasing the first",
            params={"workspace_id": workspace_id, "folder_id": folders["research"]},
            files={
                "file": (
                    filename,
                    b"CONTROLLED DEVELOPMENT FIXTURE - revision 2\nThis sample market note is not current market research.\nThe updated interpretation distinguishes asking rents from effective rents, submarket observations from national aggregates, and a forecast from recorded evidence.\nThe original version remains available in version history.\n",
                    "text/plain",
                )
            },
        )
    trash_name = "Obsolete working note — restore example.txt"
    trash = _request(
        client,
        "GET",
        "/v1/vault/trash",
        params={"workspace_id": workspace_id},
        label="inspect recoverable development files",
    )
    live = _existing_files(client, workspace_id, folders["templates"])
    if not any(row["filename"] == trash_name for row in trash) and trash_name not in live:
        file = _upload_bytes(
            client,
            workspace_id,
            folder_id=folders["templates"],
            filename=trash_name,
            content=b"DEVELOPMENT FIXTURE. This disposable note demonstrates recoverable Vault trash. Restoring it must not create a Deal or move any other evidence.",
            content_type="text/plain",
        )
        _request(
            client,
            "DELETE",
            f"/v1/vault/files/{file['file_id']}",
            expected=204,
            label="place only the newly created disposable fixture in recoverable trash",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=BASE)
    args = parser.parse_args()
    if urlparse(args.base_url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise WalkError("Development seeding is restricted to a loopback backend")
    client = httpx.Client(
        base_url=args.base_url.rstrip("/"),
        timeout=httpx.Timeout(240.0, connect=10.0),
    )
    try:
        health = _request(client, "GET", "/health", label="verify development backend")
        if health.get("environment") != "development":
            raise WalkError("Refusing to seed a non-development backend")

        _step("1. shared workspace and authority")
        workspace = _workspace(client)
        workspace_id = workspace["workspace_id"]
        approver_id, approver_headers = _approver(client, workspace_id)
        folders = _folder_tree(client, workspace_id)
        _policy_standard(client, workspace_id)

        _step("2. canonical Vault evidence")
        files = _seed_reference_vault(client, workspace_id, folders)

        _step("3. complete controlled acquisition")
        acquisition = _full_acquisition(
            client,
            workspace_id,
            folders["atlantic"],
            approver_id=approver_id,
            approver_headers=approver_headers,
        )

        _step("4. representative CRE Deal register")
        deals = _seed_deal_register(client, workspace_id)
        deals["DEV-ACQ-001"] = acquisition

        _step("5. canonical Tabular without a fabricated Deal")
        work_id = _independent_tabular(client, workspace_id, deals, files)

        _step("6. Home history and Performance Learning")
        asyncio.run(
            _persist_history_and_performance(
                workspace_id=workspace_id,
                deals=deals,
                work_id=work_id,
                files=files,
            )
        )

        _step("7. ongoing Deal evidence and durable folder imports")
        _seed_additional_evidence(client, workspace_id, folders, deals, files)
        _seed_vault_lifecycle(client, workspace_id, folders)

        _step("8. verify the product workspace")
        _verify(client, workspace_id)
        print(
            "\nFULL DEVELOPMENT WORKSPACE READY\n"
            f"  workspace_id: {workspace_id}\n"
            f"  workspace: {SHOWCASE_NAME}\n"
            "  canonical Tabular: Lender comparison\n"
            "  URL: http://localhost:3001/home\n",
            flush=True,
        )
        return 0
    except (httpx.HTTPError, WalkError, KeyError, IndexError, ValueError) as exc:
        print(f"\nDEVELOPMENT WORKSPACE SEED FAILED: {exc}", flush=True)
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
