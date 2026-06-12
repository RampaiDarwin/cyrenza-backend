#!/usr/bin/env python
"""Design-partner onboarding — one command from zero to an indexed corpus.

Creates the firm's tenant + admin user + workspace against a running
Cyrenza deployment, uploads every document in a folder into the vault,
waits for indexing, and prints the credentials + next steps. Built on
the same proven path the bake harness uses (signup -> workspace ->
upload -> index), so what this script proves is exactly what the
partner's first session will exercise.

Usage (local stack):

    .venv/bin/python -m scripts.onboard_design_partner \
        --firm "Mallory Property Finance" \
        --email partner@malloryproperty.test \
        --docs scripts/slice2_docs

Against a deployed pilot:

    CYRENZA_BASE_URL=https://pilot.example.com \
    .venv/bin/python -m scripts.onboard_design_partner --firm ... --email ... --docs ...

Optional:
    --password     set explicitly (otherwise generated and printed once)
    --smoke        after indexing, ask the cre-credit-memo agent one
                   short vault-grounded question (NO artifact — fast)
                   to prove retrieval works end-to-end
    --industries   defaults to commercial_real_estate

Exit code 0 only when every step (and the smoke, if requested) passed.
"""
from __future__ import annotations

import argparse
import mimetypes
import os
import pathlib
import secrets
import string
import sys
import time

import httpx

BASE = os.environ.get("CYRENZA_BASE_URL", "http://localhost:8000").rstrip("/")
INDEX_TIMEOUT_S = int(os.environ.get("ONBOARD_INDEX_TIMEOUT", "600"))
SMOKE_PROMPT = (
    "From the documents in this workspace's vault, list every tenant on "
    "the rent roll with GLA and monthly rent, citing each row's source "
    "document. Keep it short - no artifact needed."
)

_failures: list[str] = []


def _step(name: str) -> None:
    print(f"\n=== {name} ===", flush=True)


def _check(name: str, ok: bool, detail: str = "") -> bool:
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    if not ok:
        _failures.append(name)
    return ok


def _gen_password() -> str:
    alphabet = string.ascii_letters + string.digits
    core = "".join(secrets.choice(alphabet) for _ in range(14))
    return f"Cy-{core}!7"  # satisfies length + class requirements


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--firm", required=True, help="Tenant display name")
    ap.add_argument("--email", required=True, help="Admin user email")
    ap.add_argument("--password", default="", help="Admin password (generated if omitted)")
    ap.add_argument("--docs", default="", help="Folder of documents to upload")
    ap.add_argument(
        "--industries", default="commercial_real_estate",
        help="Comma-separated verticals to enable",
    )
    ap.add_argument("--smoke", action="store_true",
                    help="Run a short vault-grounded retrieval check after indexing")
    args = ap.parse_args()

    password = args.password or _gen_password()
    industries = [s.strip() for s in args.industries.split(",") if s.strip()]
    client = httpx.Client(base_url=BASE, timeout=httpx.Timeout(2400.0, connect=10.0))

    _step("0. readiness")
    try:
        r = client.get("/readyz")
    except httpx.HTTPError as e:
        _check("reach the server", False, f"{type(e).__name__}: {e}")
        return 1
    if not _check("/readyz -> 200 ready", r.status_code == 200 and r.json().get("ready") is True,
                  r.text[:160]):
        return 1

    _step(f"1. tenant + admin user ({args.email})")
    r = client.post("/v1/auth/signup", json={
        "email": args.email, "password": password,
        "first_name": "Pilot", "last_name": "Admin",
        "tenant_name": args.firm,
        "industries": industries,
    })
    generated_now = True
    if r.status_code == 201:
        _check("signup -> 201 (new tenant created)", True)
        token = r.json().get("access_token", "")
    else:
        # Re-run: the email already exists. Log in with the supplied
        # password instead of failing the onboarding.
        generated_now = False
        r2 = client.post("/v1/auth/login", json={
            "email": args.email, "password": password,
        })
        if not _check("existing user -> login", r2.status_code == 200,
                      f"signup={r.status_code} login={r2.status_code} "
                      "(re-running? pass the original --password)"):
            return 1
        token = r2.json().get("access_token", "")
    auth = {"Authorization": f"Bearer {token}"}

    _step("2. resolve workspace")
    r = client.get("/v1/workspaces", headers=auth)
    ws = r.json()
    items = ws if isinstance(ws, list) else (ws.get("workspaces") or ws.get("items") or [])
    workspace_id = (items[0].get("workspace_id") or items[0].get("id")) if items else ""
    if not _check("workspace_id resolved", bool(workspace_id), f"status={r.status_code}"):
        return 1

    file_ids: list[str] = []
    name_by_id: dict[str, str] = {}
    if args.docs:
        docs_dir = pathlib.Path(args.docs)
        files = sorted(
            p for p in docs_dir.iterdir()
            if p.is_file() and not p.name.startswith(".")
        ) if docs_dir.is_dir() else []
        if not _check(
            f"documents folder readable ({args.docs})", bool(files),
            f"{len(files)} file(s)" if files
            else ("no files found" if docs_dir.is_dir() else "not a directory"),
        ):
            return 1

        _step(f"3. upload {len(files)} document(s)")
        for path in files:
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            r = client.post(
                f"/v1/vault/upload?workspace_id={workspace_id}",
                headers=auth,
                files={"file": (path.name, path.read_bytes(), mime)},
            )
            body = r.json() if r.status_code in (200, 201) else {}
            fid = str(body.get("file_id") or body.get("id") or "")
            _check(f"upload {path.name}", r.status_code in (200, 201) and bool(fid),
                   f"status={r.status_code}")
            if fid:
                file_ids.append(fid)
                name_by_id[fid] = path.name
        if len(file_ids) != len(files):
            return 1

        _step(f"4. wait for indexing (timeout {INDEX_TIMEOUT_S}s)")
        deadline = time.time() + INDEX_TIMEOUT_S
        status_by_id: dict[str, str] = {}
        while time.time() < deadline:
            r = client.get(f"/v1/vault/files?workspace_id={workspace_id}", headers=auth)
            rows = r.json()
            rows = rows.get("files") if isinstance(rows, dict) else rows
            status_by_id = {
                str(row.get("file_id") or row.get("id")):
                    str(row.get("indexing_status") or ("indexed" if row.get("is_indexed") else "pending"))
                for row in (rows or [])
            }
            ours = {fid: status_by_id.get(fid, "?") for fid in file_ids}
            if all(s == "indexed" for s in ours.values()):
                break
            if any(s in ("failed", "unsupported") for s in ours.values()):
                break
            time.sleep(5)
        ours = {fid: status_by_id.get(fid, "?") for fid in file_ids}
        if not _check("all documents indexed", all(s == "indexed" for s in ours.values()),
                      f"statuses={ {name_by_id[k]: v for k, v in ours.items()} }"):
            if any(s == "processing" for s in ours.values()):
                print(
                    "  hint: files stuck in 'processing' usually mean the "
                    "embedding provider is rate-limiting (429) — /readyz can "
                    "still show embeddings up because its single probe "
                    "succeeds. Check the app log for 429s; free-tier "
                    "embedding quotas die under bulk indexing.",
                )
            return 1

    if args.smoke:
        _step("5. smoke: vault-grounded retrieval through an agent")
        t0 = time.time()
        r = client.post("/v1/chat/completions", headers=auth, json={
            "message": SMOKE_PROMPT,
            "workspace_id": workspace_id,
            "agent_id": "cre-rent-roll",
            "stream": False,
            "skip_planning": True,
        })
        dt = time.time() - t0
        ok = r.status_code == 200 and len((r.json() or {}).get("content", "")) > 200
        _check("agent answered from the vault", ok,
               f"status={r.status_code} ({dt:.0f}s) chars={len((r.json() or {}).get('content', '')) if r.status_code == 200 else 0}")

    print("\n" + "=" * 62)
    if _failures:
        print(f"ONBOARDING FAILED — {_failures}")
        return 1
    print("ONBOARDING COMPLETE")
    print(f"  base_url     : {BASE}")
    print(f"  firm         : {args.firm}")
    print(f"  login        : {args.email}")
    if generated_now and not args.password:
        print(f"  password     : {password}   <- generated; share once, rotate after first login")
    print(f"  workspace_id : {workspace_id}")
    print(f"  documents    : {len(file_ids)} indexed")
    print("  next         : docs/runbooks/design_partner_onboarding.md — 'The first memo'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
