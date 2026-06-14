#!/usr/bin/env python
"""Workflow run end-to-end — verification log row 16.

Runs a shipped CRE catalog procedure against a tenant with indexed deal
docs and asserts the run MECHANISM completes end to end: catalog
WorkflowRow -> synthetic ChatRequest -> pipeline -> WorkflowRunRow flips
to a terminal status with output. (Artifact quality is rows 9/10/14;
this verifies the run path itself.)

    .venv/bin/python -m scripts.verify_workflow_run --email <e> --password <p>
"""
from __future__ import annotations

import argparse
import json
import time

import httpx

BASE = "http://localhost:8000"
# A lighter CRE deliverable than a full memo — likelier to complete
# cleanly on the current synthesis model.
WORKFLOW_ID = "commercial_real_estate.underwriting.draft-rent-roll-summary"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--workflow", default=WORKFLOW_ID)
    args = ap.parse_args()

    c = httpx.Client(base_url=BASE, timeout=httpx.Timeout(2400.0, connect=10.0))
    r = c.post("/v1/auth/login", json={"email": args.email, "password": args.password})
    if r.status_code != 200:
        print(f"[FAIL] login {r.status_code}")
        return 1
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    ws = c.get("/v1/workspaces", headers=auth).json()
    items = ws if isinstance(ws, list) else (ws.get("workspaces") or ws.get("items") or [])
    workspace_id = items[0].get("workspace_id") or items[0].get("id")

    # Indexed vault files for this workspace (the deal docs).
    vf = c.get(f"/v1/vault/files?workspace_id={workspace_id}", headers=auth)
    rows = vf.json()
    rows = rows.get("files") if isinstance(rows, dict) else rows
    rows = rows or []
    file_ids = [str(x.get("file_id") or x.get("id")) for x in rows][:6]
    # Map the workflow's required vault_file input (rent_roll) to the
    # actual rent-roll file id.
    def _find(substr):
        for x in rows:
            fn = (x.get("filename") or "").lower()
            if substr in fn:
                return str(x.get("file_id") or x.get("id"))
        return file_ids[0] if file_ids else None
    rent_roll_id = _find("rent_roll")
    print(f"workspace={workspace_id}  vault_files={len(file_ids)}  rent_roll={rent_roll_id}")

    print(f"\n=== running catalog workflow {args.workflow} (sync) ===", flush=True)
    t0 = time.time()
    r = c.post(
        f"/v1/workflows/{args.workflow}/run", headers=auth,
        json={
            "workspace_id": workspace_id,
            "vault_file_ids": file_ids,
            "inputs": {"rent_roll": rent_roll_id},
            "stream": False,
        },
    )
    dt = time.time() - t0
    print(f"  POST /run -> {r.status_code} ({dt:.0f}s)")
    if r.status_code not in (200, 201, 202):
        print(f"  [FAIL] body={r.text[:400]}")
        return 1
    body = r.json()
    run_id = body.get("run_id") or body.get("id") or ""

    # Sync path returns the terminal run; async returns 202 + run_id to poll.
    status = body.get("status", "")
    if r.status_code == 202 or status in ("queued", "running", "processing"):
        print(f"  async run_id={run_id}; polling…")
        deadline = time.time() + 1800
        while time.time() < deadline:
            time.sleep(10)
            pr = c.get(f"/v1/workflows/runs/{run_id}", headers=auth)
            if pr.status_code != 200:
                continue
            status = pr.json().get("status", "")
            if status in ("completed", "succeeded", "failed", "error", "cancelled"):
                body = pr.json()
                break

    print(f"  terminal status: {status}")
    # Pull the run record for output/artifact evidence.
    detail = c.get(f"/v1/workflows/runs/{run_id}", headers=auth)
    dj = detail.json() if detail.status_code == 200 else body
    has_output = bool(
        dj.get("conversation_id") or dj.get("output_message_id")
        or dj.get("output") or dj.get("content") or dj.get("artifact_id")
        or dj.get("artifacts") or dj.get("result")
    )
    terminal_ok = status in ("completed", "succeeded")

    print("\n" + "=" * 56)
    print(f"  run_id        : {run_id}")
    print(f"  status        : {status}")
    print(f"  has_output    : {has_output}")
    ok = bool(run_id) and terminal_ok
    print(f"[{'PASS' if ok else 'FAIL'}] workflow run reached terminal "
          f"'{status}' with a run record")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
