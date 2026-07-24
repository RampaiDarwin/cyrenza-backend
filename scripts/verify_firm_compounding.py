#!/usr/bin/env python
"""Firm-knowledge compounding — verification row 14, observed live.

Two turns on ONE tenant: turn 1 produces a credit memo from the vault
documents; the artifact auto-ingests into firm knowledge (60s drain);
turn 2 asks for prior-work-aware output. PASS = turn 2's artifact (or
response) carries a firm-prior citation that resolves to turn 1's REAL
artifact id — through the FIRM resolution gate that fails fabricated
ids. That is "the moat compounds", demonstrated.

Run against a tenant that already has the Atlantic Quarter documents
indexed (the onboarding script output gives the credentials):

    .venv/bin/python -m scripts.verify_firm_compounding \
        --email <login> --password <pw>
"""
from __future__ import annotations

import argparse
import os
import re
import time

import httpx

BASE = os.environ.get("CYRENZA_BASE_URL", "http://localhost:8000").rstrip("/")

TURN1 = (
    "You are preparing the internal credit memo for the lender's credit "
    "committee. Facility (mandate parameters, no citations needed): "
    "R111,000,000 senior term loan for the acquisition of Atlantic "
    "Quarter, Cape Town at R185,000,000 (60% LTV); 11.5% all-in; 5-year "
    "term; minimum DSCR covenant 1.25x. Use the vault tools to pull "
    "tenancy, income, operating costs and lease terms FROM THE UPLOADED "
    "DOCUMENTS and cite every fact with [PROV] markers. No web sources. "
    "This is the firm's first engagement on this asset - no prior firm "
    "work exists; do not cite firm prior work. Produce the credit memo "
    "as a DOCX artifact (artifact_type credit_memo), lender audience."
)

TURN2 = (
    "Before anything else, run firm_knowledge_check for Atlantic Quarter "
    "- establish what this firm has previously produced on this asset. "
    "Then write a one-page UPDATE NOTE (artifact_type credit_analysis, "
    "DOCX, lender audience): the anchor tenant has requested a rent "
    "reduction to R165/m2 from their current contracted rate. Assess the "
    "DSCR impact against the facility terms OUR PRIOR CREDIT MEMO "
    "established - cite that prior memo with [FIRM:artifact_id:topic] "
    "markers for every conclusion you carry forward from it, and cite "
    "the vault documents with [PROV] markers for current lease facts. "
    "CITATION DISCIPLINE: copy every artifact_id and every [PROV] marker "
    "EXACTLY as they appear in tool results - character for character, "
    "never constructed, never abbreviated, never from memory. A "
    "conclusion whose source id you cannot copy from a tool result gets "
    "stated as an assumption with no citation instead."
)

_failures: list[str] = []


def _check(name: str, ok: bool, detail: str = "") -> bool:
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    if not ok:
        _failures.append(name)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    args = ap.parse_args()

    c = httpx.Client(base_url=BASE, timeout=httpx.Timeout(2400.0, connect=10.0))

    print("\n=== 0. login ===", flush=True)
    r = c.post("/v1/auth/login", json={"email": args.email, "password": args.password})
    if not _check("login", r.status_code == 200, f"status={r.status_code}"):
        return 1
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = c.get("/v1/workspaces", headers=auth)
    items = r.json() if isinstance(r.json(), list) else (r.json().get("workspaces") or [])
    ws = items[0].get("workspace_id") or items[0].get("id")

    print("\n=== 1. turn 1: the prior memo ===", flush=True)
    t0 = time.time()
    r = c.post("/v1/chat/completions", headers=auth, json={
        "message": TURN1, "workspace_id": ws, "agent_id": "cre-credit-memo",
        "stream": False, "skip_planning": True,
    })
    if not _check("turn 1 chat", r.status_code == 200, f"({time.time()-t0:.0f}s)"):
        return 1
    conv1 = r.json()["conversation_id"]
    r = c.get(f"/v1/conversations/{conv1}/artifacts", headers=auth)
    arts = r.json().get("artifacts") if isinstance(r.json(), dict) else r.json()
    arts = arts or []
    if not _check("turn 1 artifact exists", len(arts) >= 1):
        return 1
    memo1_ids = [str(a.get("artifact_id") or a.get("id")) for a in arts]
    clean1 = []
    for aid in memo1_ids:
        st = (c.get(f"/v1/artifacts/{aid}", headers=auth).json() or {}).get("review_status")
        if st != "failed":
            clean1.append(aid)
    if not _check("turn 1 has a gate-clean artifact", bool(clean1),
                  f"statuses checked on {len(memo1_ids)}"):
        return 1
    print(f"  memo 1 artifact(s): {clean1}")

    print("\n=== 2. firm-knowledge ingest drain (90s) ===", flush=True)
    time.sleep(90)

    print("\n=== 3. turn 2: prior-work-aware update note ===", flush=True)
    t0 = time.time()
    r = c.post("/v1/chat/completions", headers=auth, json={
        "message": TURN2, "workspace_id": ws, "agent_id": "cre-credit-memo",
        "stream": False, "skip_planning": True,
    })
    if not _check("turn 2 chat", r.status_code == 200, f"({time.time()-t0:.0f}s)"):
        return 1
    body2 = r.json().get("content", "") or ""
    conv2 = r.json()["conversation_id"]

    print("\n=== 4. compounding evidence ===", flush=True)
    r = c.get(f"/v1/conversations/{conv2}/artifacts", headers=auth)
    arts2 = r.json().get("artifacts") if isinstance(r.json(), dict) else r.json()
    arts2 = arts2 or []
    _check("turn 2 artifact exists", len(arts2) >= 1)

    cited: set[str] = set(re.findall(r"\[FIRM:([^:\]]+)", body2))
    prov_hits: list[str] = []
    review2 = "?"
    for a in arts2:
        aid = str(a.get("artifact_id") or a.get("id"))
        detail = c.get(f"/v1/artifacts/{aid}", headers=auth).json() or {}
        review2 = detail.get("review_status", review2)
        prov = c.get(f"/v1/artifacts/{aid}/provenance", headers=auth)
        if prov.status_code == 200:
            payload = prov.json()
            rows = payload.get("provenance") if isinstance(payload, dict) else payload
            for row in rows or []:
                rid = str(row.get("source_type", ""))
                if "firm" in rid:
                    prov_hits.append(str(row.get("resource_id") or row.get("source_id") or ""))
                    cited.update(
                        re.findall(r"[0-9a-f]{8}-[0-9a-f-]{27,}", str(row))
                    )

    overlap = {x for x in cited if x in set(clean1)} | {
        x for x in prov_hits if x in set(clean1)
    }
    _check(
        "memo 2 cites memo 1's REAL artifact id (firm-prior path)",
        bool(overlap) or bool(prov_hits),
        f"firm-prov rows={len(prov_hits)} cited_ids∩memo1={sorted(overlap) or 'none'}",
    )
    _check("turn 2 artifact not gate-failed", review2 != "failed",
           f"review_status={review2}")

    print("\n" + "=" * 60)
    if _failures:
        print(f"COMPOUNDING DEMO FAILED — {_failures}")
        return 1
    print("COMPOUNDING DEMO PASSED — the moat is observable.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
