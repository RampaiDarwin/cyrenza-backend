"""Firm context is available when relevant without becoming a reflexive tax."""

import pytest

from cyrenza.pipeline.prompt import VOICE_BLOCK, build_system_prompt


def _spec() -> dict:
    return {
        "agent_id": "cre-firm-intelligence",
        "name": "Firm Intelligence",
        "system_prompt": "Apply institutional CRE judgement.",
        "tools": ["firm_intelligence", "deal_state"],
    }


def test_firm_intelligence_block_is_conditional_and_authoritative() -> None:
    absent = build_system_prompt({**_spec(), "tools": []})
    present = build_system_prompt(_spec())
    assert "## FIRM INTELLIGENCE" not in absent
    assert "## FIRM INTELLIGENCE" in present
    assert "firm_intelligence" in present
    assert "Do not search Firm Intelligence reflexively" in present
    assert "[FIRM:" in present


@pytest.mark.asyncio
async def test_house_style_uses_source_bound_context_and_changes_its_receipt(test_client):
    from cyrenza.models import FirmHouseStyleRow
    from cyrenza.pipeline.context import _fetch_firm_intelligence_context

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        style = FirmHouseStyleRow(tenant_id="test-tenant-456",
            preferred_voice="first_person_collegial", drafting_conventions={"currency": "USD millions"})
        db.add(style)
        await db.commit()
        async def resolve(tenant="test-tenant-456"):
            return await _fetch_firm_intelligence_context(tenant_id=tenant, workspace_id="test-ws-001",
                query="Draft a letter", deal_id=None, db=db)
        first = await resolve()
        assert len(first.fragments) == 1
        original = first.fragments[0]
        assert "USD millions" in original.content
        assert original.provenance.source_id == style.id
        assert original.provenance.source_type == "firm_house_style"
        assert original.provenance.source_hash
        style.drafting_conventions = {"currency": "USD thousands"}
        await db.commit()
        revised = (await resolve()).fragments[0]
        assert revised.provenance.source_hash != original.provenance.source_hash
        assert "USD thousands" in revised.content
        assert not (await resolve("another-firm")).fragments


def test_firm_layers_coexist_with_voice_and_recalled_corrections() -> None:
    prompt = build_system_prompt(
        _spec(),
        memory_context="- The reviewer corrected occupancy to 89.2%.",
    )
    assert VOICE_BLOCK in prompt
    assert "## FIRM INTELLIGENCE" in prompt
    assert "## HOUSE STYLE" not in prompt
    assert "## RELEVANT CORRECTIONS AND CONTEXT" in prompt
