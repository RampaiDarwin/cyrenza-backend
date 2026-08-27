"""Seed the LOCAL dev workspace for frontend verification.

Creates, idempotently, under the dev tenant / dev-workspace:

  * One LONG conversation (~220 messages) — to exercise Session-thread
    virtualization + the streaming sticky-bottom coupling (audit P5.1).
    Message lengths vary deliberately so the windowing has variable row
    heights to deal with.
  * A few real artifacts (a sourced DOCX, a PPTX, a sourced PDF) with
    provenance rows (WEB / FACT / FIRM) — to render the appendix chips
    (P6.7) and the DOCX modal (P6.8). Bytes go through the same
    store_artifact path the real pipeline uses, so download works.

Run from the repo root WITH the dev backend's env (local Postgres):

    .venv/bin/python scripts/seed_dev_fe.py             # seed (cleans prior seed first)
    .venv/bin/python scripts/seed_dev_fe.py --dry-run   # build + report, no DB writes / no bytes
    .venv/bin/python scripts/seed_dev_fe.py --clean     # remove the prior seed only

Idempotent: every conversation + artifact it creates carries
``metadata_['_fe_seed'] = True``; a normal run removes the prior seed
first, so re-running never piles up duplicates. Refuses to run unless
``environment == development`` so it can never touch a real tenant.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEV_EMAIL = "dev@cyrenza.com"
DEV_WORKSPACE_ID = "dev-workspace"
# Persist only Cyrenza's public Assistant identity. Capability packs are an
# internal runtime concern and must not leak into seeded customer history.
SEED_AGENT = "cyrenza"
LONG_THREAD_MESSAGES = 220

# Deterministic, varied CRE deal-desk turns. Cycled with an index so the
# long thread reads like real work and has variable message lengths.
_USER_TURNS = [
    "What cap rate did the seller use, and does it hold against the rent roll?",
    "Walk me through the going-in vs stabilized yield on this one.",
    "The DSCR looks tight at the quoted rate — what's the breakeven occupancy?",
    "Summarize the lease expiry schedule and the WALT.",
    "How does the in-place NOI compare to the T-12, and where's the gap?",
    "What's the exit assumption, and is the residual cap defensible?",
    "Flag any tenant-credit concerns in the top five tenants.",
    "Re-run the waterfall with a 9% pref and a 20% promote over a 1.8x.",
    "Is the capex reserve adequate given the building age and the roof note?",
    "Compare this to the last two industrial deals we underwrote.",
]
_ASSISTANT_TURNS = [
    "The seller applied a 5.75% cap to a stated NOI of R12.4m [W1]. Re-deriving "
    "NOI off the rent roll nets R11.6m after a 6% vacancy and the unreimbursed "
    "CAM, which implies an effective 5.4% — about 35bps tighter than quoted. I'd "
    "underwrite to the rent-roll-derived figure and treat the seller's NOI as "
    "the optimistic case.",
    "Going-in yield is 5.4% on the rent-roll NOI; stabilized reaches 6.3% by "
    "year three once the two vacant suites lease at market and the below-market "
    "renewals reset [F1]. The 90bps of spread is almost entirely lease-up, so "
    "the thesis lives or dies on the leasing timeline.",
    "At the quoted 7.1% all-in rate the DSCR is 1.21x. Breakeven occupancy "
    "(DSCR = 1.0x) sits at 83.5%, against in-place 91%. The cushion is real but "
    "thin — a single anchor rolling early would pressure the coverage covenant.",
    "WALT is 4.8 years. The expiry schedule is front-loaded: 28% of income rolls "
    "in years 1-2, concentrated in the two largest tenants, then a long tail to "
    "year nine. That near-term roll is the main risk to the going-in coverage.",
    "In-place NOI is R11.6m; the T-12 shows R10.9m. The R0.7m gap is the two "
    "renewals signed in the last quarter plus the recovery true-up — it's "
    "contractual, not pro-forma, so I'm comfortable carrying it.",
    "Exit is modeled at a 6.25% residual cap, 50bps above going-in. Given the "
    "asset's age and the submarket's recent prints [W1] that's defensible, maybe "
    "even conservative; a flat-cap exit would add roughly 180bps to the IRR.",
    "Top five by income: the anchor (BBB-, 31% of NOI) is solid; tenant two is a "
    "private logistics operator with no public rating — I'd ask for two years of "
    "financials. The remaining three are investment-grade or government-backed [F1].",
    "With a 9% pref and a 20% promote over a 1.8x, the GP carry kicks in only in "
    "the base and upside cases; the downside returns sit below the hurdle so the "
    "promote is zero there. LP net IRR lands at 14.2% base / 19.6% upside.",
    "The R45/sqm reserve is light for a 2009 building with the flagged roof "
    "membrane. I'd model R70/sqm for the first three years to fund the roof and "
    "the HVAC replacements, which trims the stabilized yield by about 15bps.",
    "Versus the last two industrial deals, this trades 40bps wider on going-in "
    "cap but carries shorter WALT and more near-term roll [FIRM1]. On a "
    "risk-adjusted basis it's comparable, not clearly better — the wider cap is "
    "compensation for the lease-up, not a free discount.",
]


def _artifact_specs():
    """(filename, fmt, title, content) for each seeded artifact."""
    memo = (
        "## Executive Summary\n\n"
        "Atlantic Quarter is a 14,200 sqm multi-tenant industrial asset in the "
        "Epping node. We recommend proceeding to LOI at or below R182m, a 5.4% "
        "going-in cap on rent-roll-derived NOI of R11.6m [W1]. The thesis is "
        "lease-up of two vacant suites and the reset of below-market renewals to "
        "a 6.3% stabilized yield by year three [F1].\n\n"
        "## Underwriting\n\n"
        "Seller NOI of R12.4m reflects a 5.75% cap; our rent-roll derivation nets "
        "R11.6m after a 6% vacancy allowance and unreimbursed CAM. At the quoted "
        "7.1% all-in rate the DSCR is 1.21x, with breakeven occupancy at 83.5% "
        "against in-place 91%.\n\n"
        "## Tenancy & Risk\n\n"
        "WALT is 4.8 years with 28% of income rolling in years 1-2, concentrated "
        "in the two largest tenants. The anchor is BBB-; the second-largest tenant "
        "is unrated and we recommend obtaining two years of financials [F1]. This "
        "profile is 40bps wider on going-in cap than our last two industrial "
        "deals, compensation for the near-term roll [FIRM1].\n\n"
        "## Recommendation\n\n"
        "Proceed to LOI at <= R182m with a R70/sqm capex reserve for the first "
        "three years to fund the roof membrane and HVAC replacements."
    )
    deck = (
        "## Atlantic Quarter — IC Deck\n\n"
        "Recommendation: proceed to LOI at <= R182m (5.4% going-in) [W1].\n\n"
        "## Returns\n\n"
        "LP net IRR 14.2% base / 19.6% upside; 6.3% stabilized yield by year 3 [F1].\n\n"
        "## Key Risks\n\n"
        "Near-term roll (28% in yrs 1-2); unrated second tenant; roof capex [FIRM1]."
    )
    return [
        ("atlantic_quarter_ic_memo.docx", "docx",
         "Atlantic Quarter - Investment Committee Memo", memo),
        ("atlantic_quarter_ic_deck.pptx", "pptx",
         "Atlantic Quarter - IC Deck", deck),
        ("atlantic_quarter_ic_memo.pdf", "pdf",
         "Atlantic Quarter - Investment Committee Memo (PDF)", memo),
    ]


def _provenance_rows_for(artifact_id, tenant_id, prov_row, st):
    """Three provenance rows (WEB / FACT / FIRM) with rich detail so the
    appendix chips render with real content."""
    now = datetime.now(UTC)
    return [
        prov_row(
            id=str(uuid.uuid4()), artifact_id=artifact_id, tenant_id=tenant_id,
            marker_id="W1", source_type=st["web"], ordinal=1,
            resolution_status="resolved",
            quoted_text="Epping industrial cap rates compressed to 5.5-6.0% in Q2.",
            provenance_detail={
                "url": "https://example-research.co.za/cre/epping-industrial-q2",
                "domain": "example-research.co.za",
                "title": "Cape Town Industrial Market Report — Q2",
                "published_at": "2026-04-30", "trust_tier": 1,
                "snippet": "Epping industrial cap rates compressed to 5.5-6.0% in Q2.",
            }, created_at=now,
        ),
        prov_row(
            id=str(uuid.uuid4()), artifact_id=artifact_id, tenant_id=tenant_id,
            marker_id="F1", source_type=st["fact"], ordinal=2,
            resolution_status="resolved",
            quoted_text="Stabilized yield 6.3% by year three.",
            provenance_detail={
                "kind": "aggregate", "value": "6.3%",
                "label": "Stabilized yield (yr 3)", "source": "underwriting_model",
            }, created_at=now,
        ),
        prov_row(
            id=str(uuid.uuid4()), artifact_id=artifact_id, tenant_id=tenant_id,
            marker_id="FIRM1", source_type=st["firm"], ordinal=3,
            resolution_status="resolved",
            quoted_text="Comparable to our last two industrial underwritings.",
            provenance_detail={
                "artifact_id": "seed-prior-industrial-2025",
                "deal": "Lakeside Industrial Park - Phase II",
                "title": "Lakeside II Investment Memo",
            }, created_at=now,
        ),
    ]


async def _resolve_dev(session, text):
    from sqlalchemy import select

    from cyrenza.models import UserRow
    res = await session.execute(select(UserRow).where(UserRow.email == DEV_EMAIL))
    user = res.scalar_one_or_none()
    if not user:
        raise SystemExit(f"dev user {DEV_EMAIL} not seeded — start the backend once first")
    return user.id, user.tenant_id


async def _clean(session, tenant_id):
    """Remove the prior seed (conversations + their messages + artifacts +
    provenance). Returns (n_convos, n_artifacts) removed."""
    from sqlalchemy import delete, select

    from cyrenza.models import (
        ArtifactProvenanceRow,
        ArtifactRow,
        ConversationRow,
        MessageRow,
    )

    conv_ids = (await session.execute(
        select(ConversationRow.id).where(
            ConversationRow.tenant_id == tenant_id,
            ConversationRow.metadata_["_fe_seed"].as_boolean().is_(True),
        )
    )).scalars().all()
    art_ids = (await session.execute(
        select(ArtifactRow.id).where(
            ArtifactRow.tenant_id == tenant_id,
            ArtifactRow.metadata_["_fe_seed"].as_boolean().is_(True),
        )
    )).scalars().all()

    if art_ids:
        await session.execute(delete(ArtifactProvenanceRow).where(
            ArtifactProvenanceRow.artifact_id.in_(art_ids)))
        await session.execute(delete(ArtifactRow).where(ArtifactRow.id.in_(art_ids)))
    if conv_ids:
        await session.execute(delete(MessageRow).where(
            MessageRow.conversation_id.in_(conv_ids)))
        await session.execute(delete(ConversationRow).where(
            ConversationRow.id.in_(conv_ids)))
    return len(conv_ids), len(art_ids)


async def main(dry_run: bool, clean_only: bool):
    from cyrenza.config import get_settings
    if get_settings().environment != "development":
        raise SystemExit(
            f"refusing to seed: environment={get_settings().environment!r} "
            "(this script only runs against a development env)"
        )

    from sqlalchemy import text

    from cyrenza.db import get_session_factory, init_db, set_current_tenant
    from cyrenza.models import (
        ArtifactProvenanceRow,
        ArtifactRow,
        ConversationRow,
        MessageRow,
    )
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
    from cyrenza.tools.artifact_synthesis.provenance import (
        SOURCE_TYPE_FACT,
        SOURCE_TYPE_FIRM_PRIOR,
        SOURCE_TYPE_WEB,
    )
    st = {"web": SOURCE_TYPE_WEB, "fact": SOURCE_TYPE_FACT, "firm": SOURCE_TYPE_FIRM_PRIOR}

    await init_db()
    sf = get_session_factory()

    # The dev user lives in the dev tenant; set the RLS context up front so
    # the (cross-tenant) lookup and all inserts run under the right tenant.
    set_current_tenant("dev-tenant")
    async with sf() as session:
        user_id, tenant_id = await _resolve_dev(session, text)
        set_current_tenant(tenant_id)
        print(f"dev user={user_id} tenant={tenant_id} workspace={DEV_WORKSPACE_ID}")

        n_c, n_a = await _clean(session, tenant_id)
        print(f"cleaned prior seed: {n_c} conversation(s), {n_a} artifact(s)")
        if clean_only:
            if not dry_run:
                await session.commit()
            print("clean-only: done")
            return

        now = datetime.now(UTC)

        # --- 1. Long conversation -------------------------------------------
        long_id = str(uuid.uuid4())
        msgs: list[MessageRow] = []
        total_tokens = 0
        for i in range(LONG_THREAD_MESSAGES):
            is_user = i % 2 == 0
            if is_user:
                body = _USER_TURNS[(i // 2) % len(_USER_TURNS)]
            else:
                body = _ASSISTANT_TURNS[(i // 2) % len(_ASSISTANT_TURNS)]
                # vary length: every 5th assistant turn is a long one
                if (i // 2) % 5 == 0:
                    body = body + "\n\n" + body
            tok = max(1, len(body) // 4)
            total_tokens += tok
            msgs.append(MessageRow(
                id=str(uuid.uuid4()), conversation_id=long_id, tenant_id=tenant_id,
                role="user" if is_user else "assistant",
                content=body, sequence=i, token_count=tok,
                agent_id=None if is_user else SEED_AGENT,
                model=None if is_user else "claude-sonnet-4-6",
                stop_reason=None if is_user else "end_turn",
                created_at=now - timedelta(minutes=(LONG_THREAD_MESSAGES - i)),
            ))
        long_conv = ConversationRow(
            id=long_id, tenant_id=tenant_id, workspace_id=DEV_WORKSPACE_ID,
            user_id=user_id, title="FE Seed - Long Thread (virtualization)",
            agent_id=SEED_AGENT, status="active",
            message_count=len(msgs), total_tokens=total_tokens,
            metadata_={"_fe_seed": True}, created_at=now - timedelta(hours=4),
            updated_at=now,
        )

        # --- 2. Short conversation that owns the seeded artifacts -----------
        art_conv_id = str(uuid.uuid4())
        art_user_msg = MessageRow(
            id=str(uuid.uuid4()), conversation_id=art_conv_id, tenant_id=tenant_id,
            role="user", sequence=0, token_count=20,
            content="Produce an IC memo and deck for Atlantic Quarter.",
            created_at=now - timedelta(minutes=10),
        )
        art_asst_msg = MessageRow(
            id=str(uuid.uuid4()), conversation_id=art_conv_id, tenant_id=tenant_id,
            role="assistant", sequence=1, token_count=400, agent_id=SEED_AGENT,
            model="claude-opus-4-6", stop_reason="end_turn",
            content="Here is the Atlantic Quarter IC memo and deck, fully sourced.",
            created_at=now - timedelta(minutes=9),
        )
        art_conv = ConversationRow(
            id=art_conv_id, tenant_id=tenant_id, workspace_id=DEV_WORKSPACE_ID,
            user_id=user_id, title="FE Seed - Sourced Artifacts",
            agent_id=SEED_AGENT, status="active", message_count=2, total_tokens=420,
            metadata_={"_fe_seed": True}, created_at=now - timedelta(minutes=10),
            updated_at=now,
        )

        # --- 3. Render + (optionally) store the artifacts -------------------
        artifacts = []
        provenance = []
        for filename, fmt, title, content in _artifact_specs():
            spec = RenderSpec(
                title=title, content=content, sections=None, branding=None,
                charts=[], table_data=None, agent_name=SEED_AGENT,
                professional_format=True,
            )
            blob = RENDERERS[fmt].render(spec)
            art_id = str(uuid.uuid4())
            if dry_run:
                storage_path = f"artifacts/{tenant_id}/{art_id}/{filename}"
                download_url = f"/v1/artifacts/{art_id}/download"
            else:
                from cyrenza.vault.storage import store_artifact
                storage_path, download_url = await store_artifact(
                    artifact_id=art_id, filename=filename, content=blob,
                    tenant_id=tenant_id,
                )
            artifacts.append(ArtifactRow(
                id=art_id, tenant_id=tenant_id, conversation_id=art_conv_id,
                message_id=art_asst_msg.id, title=title, format=fmt,
                storage_path=storage_path, size_bytes=len(blob),
                download_url=download_url, artifact_type="investment_memo",
                audience="internal", review_status="passed", version=1,
                is_latest=True, metadata_={"_fe_seed": True}, created_at=now,
            ))
            provenance.extend(
                _provenance_rows_for(art_id, tenant_id, ArtifactProvenanceRow, st))
            print(f"  rendered {fmt:4s} {len(blob):>7d} bytes  {filename}")

        if dry_run:
            print(
                f"DRY RUN — would insert: 1 long conversation ({len(msgs)} msgs), "
                f"1 artifact conversation (2 msgs), {len(artifacts)} artifacts, "
                f"{len(provenance)} provenance rows. No DB writes, no bytes stored."
            )
            return

        session.add(long_conv)
        session.add_all(msgs)
        session.add(art_conv)
        session.add_all([art_user_msg, art_asst_msg])
        await session.flush()  # ensure message_id FK targets exist
        session.add_all(artifacts)
        await session.flush()  # artifacts must exist before their provenance FK rows
        session.add_all(provenance)
        await session.commit()

        print(
            f"SEEDED: long thread {long_id} ({len(msgs)} msgs); "
            f"{len(artifacts)} artifacts ({len(provenance)} provenance rows) "
            f"in conversation {art_conv_id}."
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Seed the local dev workspace for FE verification.")
    ap.add_argument("--dry-run", action="store_true", help="build + report, no DB writes / no bytes")
    ap.add_argument("--clean", action="store_true", help="remove the prior seed only")
    a = ap.parse_args()
    asyncio.run(main(dry_run=a.dry_run, clean_only=a.clean))
