#!/usr/bin/env python
"""Grounded re-bake of the lender credit memo (the wave-1 gap).

The first credit memo was graded DO-NOT-SHOW: its footnotes cited sources
that were never uploaded (the prompt itself invited this by referencing a
"Nedbank term sheet" document that did not exist). This bake fixes the
protocol: every deal parameter the agent needs that is NOT in a document is
stated inline as a mandate parameter, and the agent is told to ground every
property/tenancy/financial fact in the uploaded vault documents only.

Same shape as scripts/slice2_cre_walk.py: fresh tenant -> upload the real
Atlantic Quarter documents -> wait for indexing -> cre-credit-memo agent
produces artifact_type=credit_memo DOCX -> download + self-inspect.

The candidate lands at docs/demo/_candidate_credit_memo_lender.docx and is
promoted to the demo asset name + PROOF_REGISTER.md only after the
inspection output is reviewed (footnote bodies are dumped for grading).

Run:  .venv/bin/python -m scripts.bake_credit_memo_grounded
"""
from __future__ import annotations

import io
import os
import pathlib
import re
import time
import zipfile

import httpx

BASE = os.environ.get("CYRENZA_BASE_URL", "http://localhost:8000").rstrip("/")
AGENT_ID = "cre-credit-memo"
DOCS_DIR = pathlib.Path(__file__).resolve().parent / "slice2_docs"
OUT_DIR = pathlib.Path(__file__).resolve().parent.parent / "docs" / "demo"
DOCS = [
    ("atlantic_quarter_rent_roll.csv", "text/csv"),
    ("atlantic_quarter_t12_operating_statement.csv", "text/csv"),
    ("atlantic_quarter_anchor_lease.txt", "text/plain"),
    ("atlantic_quarter_jv_term_sheet.txt", "text/plain"),
]
INDEX_TIMEOUT_S = int(os.environ.get("BAKE_INDEX_TIMEOUT", "300"))

PROMPT = (
    "You are preparing the internal credit memo for Nedbank CIB's property "
    "finance credit committee. Facility under consideration (these terms are "
    "the mandate parameters for this memo - treat them as given, they do not "
    "need citations): R111,000,000 senior term loan to fund the acquisition "
    "of Atlantic Quarter, Cape Town at a purchase price of R185,000,000 "
    "(60% LTV); pricing 11.5% all-in fixed; 5-year term; amortisation "
    "sweeping to 55% LTV by maturity; minimum DSCR covenant 1.25x tested "
    "quarterly; borrower is a single-asset SPV.\n\n"
    "Four deal documents are uploaded to this workspace's vault: the rent "
    "roll as at 31 May 2026, the trailing-12 operating statement, the anchor "
    "lease with National Grocer Holdings, and the JV term sheet describing "
    "the sponsor equity structure. Using the vault tools, pull the tenancy, "
    "income, operating costs, anchor lease terms, and sponsor/equity "
    "structure FROM THOSE DOCUMENTS and cite every property, tenancy, "
    "financial and sponsor fact with [PROV] markers pointing at those "
    "files. Do NOT use web sources and do NOT cite any document that is not "
    "in the vault - if a market-level claim has no uploaded source, present "
    "it as a stated assumption without a citation rather than attributing "
    "it to a source. This is the firm's FIRST engagement on this asset and "
    "with this borrower: no prior firm work product exists, so do not "
    "reference or cite firm prior work, and make no claims about the "
    "borrower's credit history with any lender - the documents contain "
    "none. When citing, copy each [PROV:...] marker EXACTLY as it appears "
    "in the vault tool results - never construct, modify, or abbreviate a "
    "marker. Where the memo needs derived credit metrics (NOI, "
    "DSCR at the proposed debt service, debt yield, interest cover), "
    "compute them from the cited document figures and show the arithmetic.\n\n"
    "Produce the credit memo as a DOCX artifact (artifact_type credit_memo) "
    "for a lender credit-committee audience, with a clear recommendation "
    "and conditions precedent."
)

PROV_RE = re.compile(r"\[PROV:([^:\]]+):([^:\]]+)(?::(\d+))?\]")
NARRATION_PATTERNS = [
    "I'll ", "I will ", "Let me ", "I've ", "I have now", "Here is the",
    "Here's the", "I am going to", "as requested",
]

_failures: list[str] = []


def _step(name: str) -> None:
    print(f"\n=== {name} ===", flush=True)


def _check(name: str, ok: bool, detail: str = "") -> bool:
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    if not ok:
        _failures.append(name)
    return ok


def main() -> int:
    client = httpx.Client(base_url=BASE, timeout=httpx.Timeout(2400.0, connect=10.0))
    stamp = int(time.time())
    email = f"bake-credit+{stamp}@cyrenza.test"
    password = "BakeCredit!2026"

    _step("0. readiness")
    r = client.get("/readyz")
    print(f"  /readyz -> {r.status_code} {r.text[:160]}")

    _step("1. signup (commercial_real_estate tenant)")
    r = client.post("/v1/auth/signup", json={
        "email": email, "password": password,
        "first_name": "Bake", "last_name": "Credit",
        "tenant_name": f"Credit Bake Co {stamp}",
        "industries": ["commercial_real_estate"],
    })
    if not _check("signup -> 201", r.status_code == 201, f"status={r.status_code} {r.text[:160]}"):
        return 1
    auth = {"Authorization": f"Bearer {r.json().get('access_token', '')}"}

    _step("2. resolve workspace")
    r = client.get("/v1/workspaces", headers=auth)
    ws = r.json()
    items = ws if isinstance(ws, list) else (ws.get("workspaces") or ws.get("items") or [])
    workspace_id = (items[0].get("workspace_id") or items[0].get("id")) if items else ""
    if not _check("workspace_id resolved", bool(workspace_id)):
        return 1

    _step("3. upload the four deal documents")
    file_ids: list[str] = []
    name_by_id: dict[str, str] = {}
    for fname, mime in DOCS:
        blob = (DOCS_DIR / fname).read_bytes()
        r = client.post(
            f"/v1/vault/upload?workspace_id={workspace_id}",
            headers=auth, files={"file": (fname, blob, mime)},
        )
        body = r.json() if r.status_code in (200, 201) else {}
        fid = str(body.get("file_id") or body.get("id") or "")
        _check(f"upload {fname}", r.status_code in (200, 201) and bool(fid), f"file_id={fid}")
        if fid:
            file_ids.append(fid)
            name_by_id[fid] = fname
    if len(file_ids) != len(DOCS):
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
    if not _check("all four documents indexed", all(s == "indexed" for s in ours.values()),
                  f"statuses={list(ours.values())}"):
        return 1

    _step("5. the bake: grounded lender credit memo")
    t0 = time.time()
    r = client.post("/v1/chat/completions", headers=auth, json={
        "message": PROMPT,
        "workspace_id": workspace_id,
        "agent_id": AGENT_ID,
        "stream": False,
        # cre-credit-memo is plan_mode_policy: always — without this the
        # first turn emits a PROPOSED PLAN and stops before create_artifact.
        "skip_planning": True,
    })
    dt = time.time() - t0
    if not _check("chat -> 200", r.status_code == 200, f"status={r.status_code} ({dt:.0f}s) {r.text[:200]}"):
        return 1
    cj = r.json()
    conversation_id = cj.get("conversation_id", "")
    content = cj.get("content", "") or ""
    print(f"  ({dt:.0f}s) chat text: {len(content)} chars, "
          f"{len(PROV_RE.findall(content))} PROV markers in chat surface")

    _step("6. artifact download")
    r = client.get(f"/v1/conversations/{conversation_id}/artifacts", headers=auth)
    arts = r.json() if r.status_code == 200 else []
    arts = arts.get("artifacts") if isinstance(arts, dict) else arts
    arts = arts or []
    if not _check("conversation has >=1 artifact", len(arts) >= 1, f"count={len(arts)}"):
        return 1
    # The server-side resolution gates (PROV chunks vs Weaviate, FIRM
    # artifact ids vs the artifacts table) flip review_status to
    # 'failed' on any fabricated citation — a gate-tripped artifact is
    # never promotable. A turn can produce several artifacts (the agent
    # retries after seeing gate issues in its tool result), so evaluate
    # every one and proceed with the first gate-clean candidate.
    statuses: dict[str, str] = {}
    artifact_id = ""
    for art in arts:
        aid = art.get("artifact_id") or art.get("id")
        r = client.get(f"/v1/artifacts/{aid}", headers=auth)
        st = (r.json() or {}).get("review_status", "?") if r.status_code == 200 else "?"
        statuses[str(aid)] = str(st)
        if st not in ("failed",) and not artifact_id:
            artifact_id = str(aid)
    if not _check("a gate-clean artifact exists (gates did not fire on all)",
                  bool(artifact_id), f"statuses={statuses}"):
        return 1
    print(f"  inspecting artifact {artifact_id} (statuses={statuses})")

    r = client.get(f"/v1/artifacts/{artifact_id}/view", headers=auth)
    if not _check("artifact bytes are DOCX", r.status_code == 200 and r.content[:2] == b"PK",
                  f"bytes={len(r.content)}"):
        return 1
    blob = r.content
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    candidate = OUT_DIR / "_candidate_credit_memo_lender.docx"
    candidate.write_bytes(blob)
    print(f"  saved -> {candidate}")

    _step("7. self-inspection (register criteria)")
    z = zipfile.ZipFile(io.BytesIO(blob))
    docxml = z.read("word/document.xml").decode("utf-8", errors="replace")
    try:
        footxml = z.read("word/footnotes.xml").decode("utf-8", errors="replace")
    except KeyError:
        footxml = ""
    both = docxml + footxml

    fn_refs = docxml.count("footnoteReference")
    _check("structural footnotes present (>=40)", fn_refs >= 40, f"footnoteReference={fn_refs}")

    cited_real = {fid for fid in file_ids if fid in both}
    _check("uploaded vault files cited", len(cited_real) >= 3,
           f"{len(cited_real)}/{len(file_ids)} files appear: "
           f"{sorted(name_by_id[f] for f in cited_real)}")

    orphans = both.count("[?]")
    _check("zero orphan [?] sentinels", orphans == 0, f"count={orphans}")

    leaks = sum(docxml.count(t) for t in ("[PROV:", "[WEB:", "[FACT:", "[FIRM:"))
    _check("zero raw marker leaks in body", leaks == 0, f"count={leaks}")

    text_only = re.sub(r"<[^>]+>", "", docxml)
    narration_hits = [p for p in NARRATION_PATTERNS if p in text_only]
    _check("zero chat narration in document", not narration_hits, f"hits={narration_hits}")

    # This bake runs on a freshly-created tenant with zero prior
    # artifacts, so ANY firm-prior footnote is fabricated by
    # construction (the exact failure that sank the first memo).
    firm_refs = footxml.count("Firm prior work")
    _check("zero firm-prior footnotes (fresh tenant => all fabricated)",
           firm_refs == 0, f"count={firm_refs}")

    words = len(re.sub(r"\s+", " ", text_only).split())
    print(f"  body words (xml-stripped): {words}")

    # Footnote bodies, deduped, for the fabricated-source review. Every
    # distinct footnote is printed; the grader checks each source attribution
    # maps to one of the four uploaded files.
    _step("8. footnote bodies for grading (deduped)")
    foot_text = re.sub(r"<[^>]+>", "\n", footxml)
    bodies = sorted({ln.strip() for ln in foot_text.splitlines()
                     if len(ln.strip()) > 12})
    print(f"  distinct footnote lines: {len(bodies)}")
    for b in bodies:
        print(f"   - {b[:220]}")

    print("\n" + "=" * 60)
    if _failures:
        print(f"BAKE FAILED CHECKS — {_failures}")
        return 1
    print("BAKE STRUCTURALLY CLEAN — review footnote bodies above, then "
          "promote the candidate + add the register row.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
