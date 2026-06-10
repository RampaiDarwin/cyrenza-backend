#!/usr/bin/env python
"""Slice-2 live walk (6b): upload real deal documents -> vault indexes ->
the CRE agent GATHERS and CITES them -> memo whose [PROV:...] markers
reference the ACTUAL uploaded vault files -> artifact persists -> re-login.

This is the design-partner demo shape: documents in, signable cited memo out.
The one assert that distinguishes it from Slice 1: at least one PROV marker's
file segment must match an uploaded vault file id — the citations must point
at REAL chunks, not model-constructed slugs.

Prereqs: stack up (Postgres/Redis/Weaviate), app running on :8000 with a
capable model (LOCAL_MODEL) + working embeddings (EMBEDDING_PROVIDER), and
the three fixture docs in scripts/slice2_docs/.

Run:  .venv/bin/python -m scripts.slice2_cre_walk
"""
from __future__ import annotations

import os
import pathlib
import re
import time

import httpx

BASE = os.environ.get("CYRENZA_BASE_URL", "http://localhost:8000").rstrip("/")
AGENT_ID = os.environ.get("SLICE2_AGENT_ID", "cre-investment-memo")
DOCS_DIR = pathlib.Path(__file__).resolve().parent / "slice2_docs"
DOCS = [
    ("atlantic_quarter_rent_roll.csv", "text/csv"),
    ("atlantic_quarter_t12_operating_statement.csv", "text/csv"),
    ("atlantic_quarter_anchor_lease.txt", "text/plain"),
]
INDEX_TIMEOUT_S = int(os.environ.get("SLICE2_INDEX_TIMEOUT", "300"))

PROMPT = (
    "Three deal documents for Atlantic Quarter, Cape Town are uploaded to this "
    "workspace's vault: the rent roll as at 31 May 2026, the trailing-12 "
    "operating statement, and the anchor lease with National Grocer Holdings. "
    "Using the vault tools, pull the tenancy, income, operating costs and "
    "anchor lease terms FROM THOSE DOCUMENTS and cite them with [PROV] "
    "markers. Then produce the Investment Committee memo (artifact_type "
    "cre_investment_memo, DOCX) recommending on the acquisition at "
    "R185,000,000 with 60% LTV senior debt at 11.5% all-in per the Nedbank "
    "term sheet, a 5-year hold, a 9.0% exit cap rate, and the R12m capex "
    "plan (lobby, HVAC, solar + battery)."
)

PROV_RE = re.compile(r"\[PROV:([^:\]]+):([^:\]]+)(?::(\d+))?\]")

_failures: list[str] = []


def _step(name: str) -> None:
    print(f"\n=== {name} ===")


def _check(name: str, ok: bool, detail: str = "") -> bool:
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        _failures.append(name)
    return ok


def _summary() -> int:
    print("\n" + "=" * 60)
    if _failures:
        print(f"WALK FAILED — {len(_failures)} failing step(s): {_failures}")
        return 1
    print("WALK PASSED — upload -> index -> agent cites real vault files -> "
          "artifact -> persist -> re-login.")
    return 0


def main() -> int:
    client = httpx.Client(base_url=BASE, timeout=httpx.Timeout(1500.0, connect=10.0))
    stamp = int(time.time())
    email = f"slice2+{stamp}@cyrenza.test"
    password = "Slice2Walk!2026"

    _step("0. readiness")
    try:
        r = client.get("/readyz")
        print(f"  /readyz -> {r.status_code} {r.text[:160]}")
    except httpx.HTTPError as e:
        _check("reach the server", False, f"{type(e).__name__}: {e}")
        return _summary()

    _step("1. signup (commercial_real_estate tenant)")
    r = client.post("/v1/auth/signup", json={
        "email": email, "password": password,
        "first_name": "Slice", "last_name": "Two",
        "tenant_name": f"CRE Walk Co {stamp}",
        "industries": ["commercial_real_estate"],
    })
    if not _check("POST /v1/auth/signup -> 201", r.status_code == 201,
                  f"status={r.status_code} body={r.text[:160]}"):
        return _summary()
    token = r.json().get("access_token", "")
    auth = {"Authorization": f"Bearer {token}"}

    _step("2. resolve workspace")
    r = client.get("/v1/workspaces", headers=auth)
    ws = r.json()
    items = ws if isinstance(ws, list) else (ws.get("workspaces") or ws.get("items") or [])
    workspace_id = (items[0].get("workspace_id") or items[0].get("id")) if items else ""
    if not _check("GET /v1/workspaces -> workspace_id", bool(workspace_id),
                  f"status={r.status_code}"):
        return _summary()

    _step("3. upload the three deal documents")
    file_ids: list[str] = []
    for fname, mime in DOCS:
        blob = (DOCS_DIR / fname).read_bytes()
        r = client.post(
            f"/v1/vault/upload?workspace_id={workspace_id}",
            headers=auth,
            files={"file": (fname, blob, mime)},
        )
        body = r.json() if r.status_code in (200, 201) else {}
        fid = body.get("file_id") or body.get("id") or ""
        _check(f"upload {fname}", r.status_code in (200, 201) and bool(fid),
               f"status={r.status_code} file_id={fid}")
        if fid:
            file_ids.append(str(fid))
    if len(file_ids) != len(DOCS):
        return _summary()

    _step(f"4. wait for indexing (timeout {INDEX_TIMEOUT_S}s)")
    deadline = time.time() + INDEX_TIMEOUT_S
    status_by_id: dict[str, str] = {}
    while time.time() < deadline:
        r = client.get(f"/v1/vault/files?workspace_id={workspace_id}", headers=auth)
        rows = r.json()
        rows = rows.get("files") if isinstance(rows, dict) else rows
        rows = rows or []
        status_by_id = {
            str(row.get("file_id") or row.get("id")):
                str(row.get("indexing_status") or ("indexed" if row.get("is_indexed") else "pending"))
            for row in rows
        }
        ours = {fid: status_by_id.get(fid, "?") for fid in file_ids}
        if all(s == "indexed" for s in ours.values()):
            break
        if any(s in ("failed", "unsupported") for s in ours.values()):
            break
        time.sleep(5)
    ours = {fid: status_by_id.get(fid, "?") for fid in file_ids}
    _check("all three documents indexed", all(s == "indexed" for s in ours.values()),
           f"statuses={list(ours.values())}")
    if not all(s == "indexed" for s in ours.values()):
        return _summary()

    _step("5. the work: IC memo grounded in the uploaded documents")
    t0 = time.time()
    r = client.post("/v1/chat/completions", headers=auth, json={
        "message": PROMPT,
        "workspace_id": workspace_id,
        "agent_id": AGENT_ID,
        "stream": False,
    })
    dt = time.time() - t0
    if not _check("chat/completions -> 200", r.status_code == 200,
                  f"status={r.status_code} ({dt:.1f}s) body={r.text[:200]}"):
        return _summary()
    cj = r.json()
    conversation_id = cj.get("conversation_id", "")
    content = cj.get("content", "") or ""
    _check("real conversation_id", bool(conversation_id), conversation_id)
    _check("content substantive (>1500 chars)", len(content) > 1500, f"len={len(content)}")

    # Chat-text markers are informational only — the memo's citation surface
    # is the ARTIFACT (markers become native DOCX footnotes; the hard assert
    # lives in step 6 against the rendered document).
    markers = PROV_RE.findall(content)
    print(f"  (info) PROV markers in chat text: {len(markers)}")

    _step("6. artifact persisted + cites the REAL uploaded files")
    r = client.get(f"/v1/conversations/{conversation_id}/artifacts", headers=auth)
    arts = r.json() if r.status_code == 200 else []
    arts = arts.get("artifacts") if isinstance(arts, dict) else arts
    arts = arts or []
    n_art = len(arts)
    _check("conversation has >=1 artifact", n_art >= 1,
           f"status={r.status_code} count={n_art}")
    if n_art:
        import io
        import zipfile
        art = arts[0]
        artifact_id = art.get("artifact_id") or art.get("id")
        r = client.get(f"/v1/artifacts/{artifact_id}/view", headers=auth)
        ok = _check("GET /artifacts/{id}/view -> 200 (DOCX bytes)",
                    r.status_code == 200 and r.content[:2] == b"PK",
                    f"status={r.status_code} bytes={len(r.content)}")
        if ok:
            z = zipfile.ZipFile(io.BytesIO(r.content))
            blob = ""
            for part in ("word/document.xml", "word/footnotes.xml"):
                try:
                    blob += z.read(part).decode("utf-8", errors="replace")
                except KeyError:
                    pass
            fn_refs = blob.count("footnoteReference")
            cited_real = {fid for fid in file_ids if fid in blob}
            print(f"  footnote references in DOCX: {fn_refs}")
            print(f"  uploaded ids: {file_ids}")
            print(f"  uploaded files cited in the document: {sorted(cited_real)}")
            _check("memo footnotes reference the REAL uploaded vault files",
                   bool(cited_real),
                   f"{len(cited_real)}/{len(file_ids)} files cited; {fn_refs} footnotes")

    _step("7. re-login + continuity")
    r = client.post("/v1/auth/login", json={"email": email, "password": password})
    ok = _check("re-login -> 200", r.status_code == 200)
    if ok:
        auth = {"Authorization": f"Bearer {r.json().get('access_token', '')}"}
        r = client.get(f"/v1/conversations/{conversation_id}", headers=auth)
        msgs = (r.json() or {}).get("messages", []) if r.status_code == 200 else []
        _check("conversation persisted across sessions",
               r.status_code == 200 and len(msgs) >= 2,
               f"status={r.status_code} message_count={len(msgs)}")

    return _summary()


if __name__ == "__main__":
    raise SystemExit(main())
