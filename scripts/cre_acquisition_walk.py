#!/usr/bin/env python
"""Run Atlantic Quarter through the real CRE document-to-decision flow.

The walk uploads actual CSV sources through the public Vault API and waits for
the production CRE parsers. It does not inject extraction results or write
directly to transaction tables.

Run with the backend and its dependencies available:

    .venv/bin/python -m scripts.cre_acquisition_walk
"""
from __future__ import annotations

import os
import pathlib
import time
from typing import Any

import httpx

BASE = os.environ.get("CYRENZA_BASE_URL", "http://localhost:8000").rstrip("/")
DOCS_DIR = pathlib.Path(__file__).resolve().parent / "slice2_docs"
PASSWORD = "AtlanticQuarter!2026"
EXISTING_EMAIL = os.environ.get("CRE_WALK_EMAIL", "").strip()
EXISTING_PASSWORD = os.environ.get("CRE_WALK_PASSWORD", "").strip()
SEED_ONLY = os.environ.get("CRE_WALK_SEED_ONLY", "").strip().lower() in {
    "1", "true", "yes",
}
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


def _resolve_all(client: httpx.Client, deal_id: str, headers: dict[str, str]) -> None:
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


def main() -> int:
    stamp = int(time.time())
    email = f"atlantic-quarter+{stamp}@cyrenza.test"
    client = httpx.Client(
        base_url=BASE,
        timeout=httpx.Timeout(180.0, connect=10.0),
    )
    try:
        _step("1. create firm and workspace")
        if EXISTING_EMAIL and EXISTING_PASSWORD:
            auth_response = _require(
                client.post(
                    "/v1/auth/login",
                    json={
                        "email": EXISTING_EMAIL,
                        "password": EXISTING_PASSWORD,
                    },
                ),
                200,
                "authenticate existing CRE workspace",
            )
        else:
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
                "create CRE tenant",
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
        workspace_id = workspace_rows[0].get("workspace_id") or workspace_rows[0]["id"]
        user_id = _require(
            client.get("/v1/users/me", headers=headers),
            200,
            "load analyst identity",
        )["user_id"]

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
        if SEED_ONLY:
            _require(
                client.post(
                    f"/v1/deals/{deal_id}/diligence/issues/sync",
                    headers=headers,
                ),
                200,
                "seed source-linked diligence issues",
            )
            print(
                "\nACQUISITION REVIEW SEED READY\n"
                f"  deal_id: {deal_id}\n"
                f"  normalized rows: {counts}",
                flush=True,
            )
            return 0

        _step("4. approve normalized source tables")
        _approve_source_tables(client, deal_id, headers)

        _step("5. reconcile and close source-linked diligence")
        _resolve_all(client, deal_id, headers)

        _step("6. run deterministic acquisition underwriting")
        underwriting = _require(
            client.post(
                f"/v1/deals/{deal_id}/underwriting/runs",
                headers=headers,
                json={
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

        _step("7. approve the investment decision")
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
                            "assigned_user_id": user_id,
                        }
                    ],
                },
            ),
            201,
            "create decision package",
        )
        package_id = decision_package["package"]["package_id"]
        checkpoint_id = decision_package["checkpoints"][0]["checkpoint_id"]
        _require(
            client.patch(
                f"/v1/deals/{deal_id}/decision-packages/{package_id}"
                f"/checkpoints/{checkpoint_id}",
                headers=headers,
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

        _step("8. verify Firm Intelligence learning")
        intelligence = _require(
            client.get(
                "/v1/firm-intelligence/records",
                headers=headers,
                params={"deal_id": deal_id},
            ),
            200,
            "load promoted Firm Intelligence",
        ).get("records", [])
        record_types = {row["record_type"] for row in intelligence}
        expected_types = {"decision", "assumption", "benchmark", "risk", "criteria"}
        if not expected_types.issubset(record_types):
            raise WalkError(
                f"Firm Intelligence is missing {sorted(expected_types - record_types)}"
            )
        print(
            "\nACQUISITION WALK PASSED\n"
            f"  deal_id: {deal_id}\n"
            f"  normalized rows: {counts}\n"
            f"  Firm Intelligence: {sorted(record_types)}",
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
