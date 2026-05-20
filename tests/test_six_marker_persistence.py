"""Phase B six-marker persistence contract.

Locks the (in, out) shape of
:func:`cyrenza.tools._artifact_persistence.persist_artifact` so every
registered citation marker type produces a sidecar
``ArtifactProvenanceRow``. Before Phase B the persistence loop wrote
rows for PROV (vault) and WEB only; the other four marker types
(FACT, CONSULT, FIRM, and the three domain providers CAPIQ /
WESTLAW / COSTAR) parsed and rendered but never landed as rows. The
audit called this the "half-shipped six-marker story." These tests
verify the consolidated write path.

The test exercises ``persist_artifact`` with an in-memory SQLite
session and a synthesised content blob that contains one marker per
type. Each marker must produce exactly one row keyed by
``source_type`` and carry the right ``marker_id`` + ``source_file_id``
+ ``provenance_detail`` shape.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    Base,
    ConversationRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.tools._artifact_persistence import persist_artifact
from cyrenza.tools.artifact_synthesis.provenance import (
    SOURCE_TYPE_CAPIQ,
    SOURCE_TYPE_CONSULTATION,
    SOURCE_TYPE_COSTAR,
    SOURCE_TYPE_FACT,
    SOURCE_TYPE_FIRM_PRIOR,
    SOURCE_TYPE_VAULT,
    SOURCE_TYPE_WEB,
    SOURCE_TYPE_WESTLAW,
)


TENANT_ID = "t-six"
USER_ID = "u-six"
WORKSPACE_ID = "w-six"
CONVERSATION_ID = "conv-six"


@pytest_asyncio.fixture
async def session(tmp_path):
    db_path = tmp_path / "six_marker_persist.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        # Seed parents — ArtifactRow.conversation_id is NOT NULL with
        # FK to conversations; the conversation needs a workspace +
        # tenant + user. Phase B persistence tests target the marker
        # rows only, so the parents stay minimal.
        s.add(TenantRow(id=TENANT_ID, name=TENANT_ID, slug=TENANT_ID, plan="pro"))
        s.add(UserRow(
            id=USER_ID, tenant_id=TENANT_ID,
            email=f"{USER_ID}@x.test", username=USER_ID,
            password_hash="x", role="owner",
        ))
        s.add(WorkspaceRow(
            id=WORKSPACE_ID, tenant_id=TENANT_ID, name="ws", slug="ws",
            owner_id=USER_ID, is_personal=True,
        ))
        s.add(ConversationRow(
            id=CONVERSATION_ID, tenant_id=TENANT_ID,
            workspace_id=WORKSPACE_ID, user_id=USER_ID,
            agent_id="finance-credit-risk",
        ))
        await s.commit()
        yield s
    await engine.dispose()


def _ctx(db) -> SimpleNamespace:
    """Minimal context surface persist_artifact reads from."""
    return SimpleNamespace(
        db=db,
        tenant_id=TENANT_ID,
        conversation_id=CONVERSATION_ID,
        message_id=None,
        agent_industry="finance",
        tool_results_this_turn={
            "agent_consultation": [
                {
                    "consultation_id": "a1b2c3d4e5f6",
                    "from_agent": "cre-investment-memo",
                    "to_agent": "credit-risk",
                    "sub_question": "DSCR sweep at 1.25x?",
                    "answer_summary": "Yes — sweep triggers.",
                    "confidence": 0.85,
                },
            ],
            "capiq_query": [
                {
                    "resource_id": "IQ12345",
                    "display_name": "Polaris Industries Inc.",
                },
            ],
            "westlaw_query": [
                {
                    "resource_id": "Smith-v-Jones-2024",
                    "citation": "Smith v. Jones, 600 U.S. 1 (2024)",
                },
            ],
            "costar_query": [
                {
                    "resource_id": "CRE-LA-001",
                    "address": "12345 Sunset Blvd, Los Angeles, CA",
                },
            ],
        },
    )


async def _seed_firm_prior_artifact(db, artifact_id: str) -> None:
    """Drop a stub ArtifactRow so the FIRM join lookup hits."""
    db.add(ArtifactRow(
        id=artifact_id,
        tenant_id=TENANT_ID,
        conversation_id=CONVERSATION_ID,
        title="Prior Aurora Investment Memo",
        format="docx",
        storage_path="vault://t-six/aurora-memo.docx",
        size_bytes=4096,
        artifact_type="investment_memo",
    ))
    await db.flush()


def _synthesised_content() -> str:
    """Markdown with exactly one marker per registered type."""
    return (
        "Aurora Q3 leverage is 5.2x EBITDA "
        "[PROV:c9feacf7-8e80-4638-8fcd-df2a9bce7c3f:f1a2b3:7] — within "
        "the firm's tolerance band per "
        "[FIRM:firm-prior-aurora:project-aurora]. The Fed signalled "
        "cautious balance "
        "[WEB:abc123def456:reuters.com:2026-04-18] and credit "
        "spreads widened "
        "[FACT:0123456789ab:reuters.com:knowledge_graph]. Credit "
        "risk concurred "
        "[CONSULT:a1b2c3d4e5f6:cre-investment-memo:credit-risk]. "
        "Public filings on the target "
        "[CAPIQ:IQ12345:2026-03-31] confirm the LBO "
        "structure; the controlling shareholder agreement is governed "
        "by [WESTLAW:Smith-v-Jones-2024:good] and the "
        "headquarters lease backs to "
        "[COSTAR:CRE-LA-001:2026-04-15]."
    )


@pytest.mark.asyncio
async def test_persist_writes_one_row_per_marker_type(session):
    """End-to-end persistence: every registered marker type produces
    exactly one ``ArtifactProvenanceRow`` row with the correct
    ``source_type``."""
    artifact_id = "art-six-1"
    # Seed the FIRM-cited artifact so the join populates the detail.
    await _seed_firm_prior_artifact(session, "firm-prior-aurora")

    ctx = _ctx(session)
    await persist_artifact(
        ctx=ctx,
        artifact_id=artifact_id,
        title="Project Aurora — Six-Marker Coverage",
        fmt="docx",
        storage_path="vault://t-six/aurora.docx",
        download_url=None,
        file_bytes=b"x" * 4096,
        content=_synthesised_content(),
        args={"artifact_type": "investment_memo", "audience": "investment_committee"},
        synthesis_used=True,
        synthesis_result=SimpleNamespace(
            model_used="claude-opus-4-6",
            input_tokens=200,
            output_tokens=400,
            quality_score=0.82,
        ),
        review_status="passed",
        reviewer_model_used="reviewer-opus",
        review_issues_payload=None,
        review_retry_count_value=0,
        prov_resolution_report=None,
    )
    await session.commit()

    rows = (
        await session.execute(
            select(ArtifactProvenanceRow).where(
                ArtifactProvenanceRow.artifact_id == artifact_id,
            )
        )
    ).scalars().all()

    by_type: dict[str, list[ArtifactProvenanceRow]] = {}
    for r in rows:
        by_type.setdefault(r.source_type, []).append(r)

    # Exactly eight rows: one per marker type registered today.
    expected_types = {
        SOURCE_TYPE_VAULT,
        SOURCE_TYPE_WEB,
        SOURCE_TYPE_FACT,
        SOURCE_TYPE_CONSULTATION,
        SOURCE_TYPE_FIRM_PRIOR,
        SOURCE_TYPE_CAPIQ,
        SOURCE_TYPE_WESTLAW,
        SOURCE_TYPE_COSTAR,
    }
    assert set(by_type.keys()) == expected_types, (
        f"Missing or extra source_types persisted. "
        f"Got: {sorted(by_type.keys())}; expected: {sorted(expected_types)}"
    )
    for source_type, type_rows in by_type.items():
        assert len(type_rows) == 1, (
            f"source_type={source_type} produced {len(type_rows)} rows; "
            "expected exactly one per marker."
        )


@pytest.mark.asyncio
async def test_persist_fact_row_carries_kind_and_source_id(session):
    """FACT rows must surface ``fact_id`` / ``source_id`` / ``kind``
    on the persisted provenance_detail so the FE drawer can render
    the knowledge-graph / answer-box / aggregate distinction."""
    artifact_id = "art-six-2"
    ctx = _ctx(session)
    await persist_artifact(
        ctx=ctx,
        artifact_id=artifact_id,
        title="Fact-only test",
        fmt="md",
        storage_path="vault://t-six/fact.md",
        download_url=None,
        file_bytes=b"x" * 4096,
        content=(
            "Inflation came in at 3.1% in March "
            "[FACT:abcdef012345:bls.gov:answer_box]."
        ),
        args={"artifact_type": "memo", "audience": "internal_peer"},
        synthesis_used=True,
        synthesis_result=SimpleNamespace(
            model_used="claude-opus-4-6",
            input_tokens=100, output_tokens=100, quality_score=0.7,
        ),
        review_status="passed",
        reviewer_model_used="reviewer-opus",
        review_issues_payload=None,
        review_retry_count_value=0,
        prov_resolution_report=None,
    )
    await session.commit()

    row = (
        await session.execute(
            select(ArtifactProvenanceRow).where(
                ArtifactProvenanceRow.artifact_id == artifact_id,
                ArtifactProvenanceRow.source_type == SOURCE_TYPE_FACT,
            )
        )
    ).scalar_one()
    assert row.source_file_id == "bls.gov"
    detail = row.provenance_detail or {}
    assert detail.get("fact_id") == "abcdef012345"
    assert detail.get("source_id") == "bls.gov"
    assert detail.get("kind") == "answer_box"


@pytest.mark.asyncio
async def test_persist_consult_row_joins_turn_log_payload(session):
    """CONSULT rows must join the rich payload (sub_question /
    answer_summary / confidence) from
    ``ctx.tool_results_this_turn['agent_consultation']`` into
    provenance_detail so the FE doesn't have to round-trip to
    AgentConsultationRow."""
    artifact_id = "art-six-3"
    ctx = _ctx(session)
    await persist_artifact(
        ctx=ctx,
        artifact_id=artifact_id,
        title="Consult-only test",
        fmt="md",
        storage_path="vault://t-six/consult.md",
        download_url=None,
        file_bytes=b"x" * 4096,
        content=(
            "Credit risk concurred "
            "[CONSULT:a1b2c3d4e5f6:cre-investment-memo:credit-risk]."
        ),
        args={"artifact_type": "memo", "audience": "internal_peer"},
        synthesis_used=True,
        synthesis_result=SimpleNamespace(
            model_used="claude-opus-4-6",
            input_tokens=50, output_tokens=50, quality_score=0.7,
        ),
        review_status="passed",
        reviewer_model_used="reviewer-opus",
        review_issues_payload=None,
        review_retry_count_value=0,
        prov_resolution_report=None,
    )
    await session.commit()

    row = (
        await session.execute(
            select(ArtifactProvenanceRow).where(
                ArtifactProvenanceRow.artifact_id == artifact_id,
                ArtifactProvenanceRow.source_type == SOURCE_TYPE_CONSULTATION,
            )
        )
    ).scalar_one()
    detail = row.provenance_detail or {}
    assert detail["consultation_id"] == "a1b2c3d4e5f6"
    assert detail["from_agent"] == "cre-investment-memo"
    assert detail["to_agent"] == "credit-risk"
    assert detail["sub_question"].startswith("DSCR sweep")
    assert detail["answer_summary"].endswith("triggers.")
    assert detail["confidence"] == 0.85


@pytest.mark.asyncio
async def test_persist_firm_row_joins_prior_artifact(session):
    """FIRM rows must include the cited artifact's title / format /
    type from the ArtifactRow lookup so the FE appendix can name the
    prior work without a second query."""
    artifact_id = "art-six-4"
    await _seed_firm_prior_artifact(session, "firm-prior-aurora")
    ctx = _ctx(session)
    await persist_artifact(
        ctx=ctx,
        artifact_id=artifact_id,
        title="Firm-only test",
        fmt="md",
        storage_path="vault://t-six/firm.md",
        download_url=None,
        file_bytes=b"x" * 4096,
        content=(
            "We previously concluded on the structure "
            "[FIRM:firm-prior-aurora:project-aurora]."
        ),
        args={"artifact_type": "memo", "audience": "internal_peer"},
        synthesis_used=True,
        synthesis_result=SimpleNamespace(
            model_used="claude-opus-4-6",
            input_tokens=80, output_tokens=80, quality_score=0.7,
        ),
        review_status="passed",
        reviewer_model_used="reviewer-opus",
        review_issues_payload=None,
        review_retry_count_value=0,
        prov_resolution_report=None,
    )
    await session.commit()

    row = (
        await session.execute(
            select(ArtifactProvenanceRow).where(
                ArtifactProvenanceRow.artifact_id == artifact_id,
                ArtifactProvenanceRow.source_type == SOURCE_TYPE_FIRM_PRIOR,
            )
        )
    ).scalar_one()
    assert row.source_file_id == "firm-prior-aurora"
    detail = row.provenance_detail or {}
    assert detail["artifact_id"] == "firm-prior-aurora"
    assert detail["matter_id_or_topic"] == "project-aurora"
    # Joined enrichment from the seeded prior artifact:
    assert "Aurora" in (detail.get("title") or "")
    assert detail.get("artifact_type") == "investment_memo"


@pytest.mark.asyncio
async def test_persist_domain_rows_carry_provider_and_resource_id(session):
    """Each domain-native row (CAPIQ / WESTLAW / COSTAR) must carry
    the provider discriminator and the resource_id on provenance_detail
    so a single SQL filter on source_type distinguishes the providers."""
    artifact_id = "art-six-5"
    ctx = _ctx(session)
    await persist_artifact(
        ctx=ctx,
        artifact_id=artifact_id,
        title="Domain-only test",
        fmt="md",
        storage_path="vault://t-six/domain.md",
        download_url=None,
        file_bytes=b"x" * 4096,
        content=(
            "Filings show leverage [CAPIQ:IQ12345:2026-03-31]. "
            "Controlling-shareholder case "
            "[WESTLAW:Smith-v-Jones-2024:good]. "
            "Headquarters lease "
            "[COSTAR:CRE-LA-001:2026-04-15]."
        ),
        args={"artifact_type": "memo", "audience": "internal_peer"},
        synthesis_used=True,
        synthesis_result=SimpleNamespace(
            model_used="claude-opus-4-6",
            input_tokens=100, output_tokens=100, quality_score=0.7,
        ),
        review_status="passed",
        reviewer_model_used="reviewer-opus",
        review_issues_payload=None,
        review_retry_count_value=0,
        prov_resolution_report=None,
    )
    await session.commit()

    by_type = {
        r.source_type: r
        for r in (
            await session.execute(
                select(ArtifactProvenanceRow).where(
                    ArtifactProvenanceRow.artifact_id == artifact_id,
                    ArtifactProvenanceRow.source_type.in_(
                        [SOURCE_TYPE_CAPIQ, SOURCE_TYPE_WESTLAW, SOURCE_TYPE_COSTAR],
                    ),
                )
            )
        ).scalars().all()
    }

    assert by_type[SOURCE_TYPE_CAPIQ].source_file_id == "IQ12345"
    assert by_type[SOURCE_TYPE_CAPIQ].provenance_detail["provider"] == "capiq"
    assert by_type[SOURCE_TYPE_CAPIQ].provenance_detail.get("display_name") == (
        "Polaris Industries Inc."
    )

    assert by_type[SOURCE_TYPE_WESTLAW].source_file_id == "Smith-v-Jones-2024"
    assert by_type[SOURCE_TYPE_WESTLAW].provenance_detail["provider"] == "westlaw"
    assert by_type[SOURCE_TYPE_WESTLAW].provenance_detail.get("citation") == (
        "Smith v. Jones, 600 U.S. 1 (2024)"
    )

    assert by_type[SOURCE_TYPE_COSTAR].source_file_id == "CRE-LA-001"
    assert by_type[SOURCE_TYPE_COSTAR].provenance_detail["provider"] == "costar"
    assert by_type[SOURCE_TYPE_COSTAR].provenance_detail.get("address") == (
        "12345 Sunset Blvd, Los Angeles, CA"
    )
