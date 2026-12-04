"""Small current work is the same authorized context and verification basis."""
# ruff: noqa: F811 -- pytest fixture imports are intentionally injected by name.
import json

import pytest
from fastapi import HTTPException

from cyrenza.models import TabularCellRow, TabularTableRow, VaultFileRow
from cyrenza.pipeline._chat_reviewer import review_basis
from cyrenza.pipeline.context import _fetch_tabular_context, _saved_tabular_reference
from tests.test_native_context_security import native_correction_case, native_security_case  # noqa: F401

pytestmark = pytest.mark.asyncio


async def _fragment(cc, db):
    return await _saved_tabular_reference(table_id='correction-table', auth=cc.case.actor,
        db=db, workspace_id=cc.context.workspace_id, query='Report the current saved expense comparison.')


async def _basis(cc, db, fragment, calls=None):
    return await review_basis(messages=[], calls=calls or [], tabular_ids=set(), db=db,
        auth=cc.case.actor, context_fragments=[fragment], conversation_id=cc.context.conversation_id)


async def test_complete_small_result_is_current_context_without_repeating_a_tool(native_correction_case):
    cc = native_correction_case
    async with cc.case.factory() as db:
        fragment = await _fragment(cc, db)
        assert fragment.provenance.authority_status == 'current_result_snapshot'
        current = json.loads(fragment.content)['current_result']
        basis = await _basis(cc, db, fragment)
        assert current['rows'][0]['values']['actual'] == 125000
        assert basis['current_tables'][0]['rows'][0]['values'] == current['rows'][0]['values']
        assert basis['execution_receipts'] == []  # Context read is not a fabricated tool effect.


async def test_active_table_uses_the_same_current_envelope_as_saved_discovery(native_correction_case):
    cc = native_correction_case
    async with cc.case.factory() as db:
        provider = await _fetch_tabular_context(tenant_id=cc.case.actor.tenant_id,
            workspace_id=cc.context.workspace_id, user_id=cc.case.actor.user_id,
            tabular_context={'tabular_id': 'correction-table'}, db=db)
        assert provider.state.value == 'found'
        fragment, = provider.fragments
        assert fragment.provenance.authority_status == 'current_result_snapshot'
        assert fragment.content == (await _fragment(cc, db)).content
        assert (await _basis(cc, db, fragment))['current_tables'][0]['rows'][0]['values']['actual'] == 125000


async def test_old_compiled_values_cannot_survive_a_new_cell_revision(native_correction_case):
    cc = native_correction_case
    async with cc.case.factory() as db:
        fragment = await _fragment(cc, db)
    async with cc.case.factory() as writer:
        cell = await writer.get(TabularCellRow, 'cell-actual')
        cell.value, cell.revision_number = 115000, cell.revision_number + 1
        await writer.commit()
    async with cc.case.factory() as db:
        with pytest.raises(ValueError, match='changed after context compilation'):
            await _basis(cc, db, fragment)


async def test_successful_same_turn_read_supersedes_its_initial_context(native_correction_case):
    cc = native_correction_case
    async with cc.case.factory() as db:
        fragment = await _fragment(cc, db)
    async with cc.case.factory() as writer:
        cell = await writer.get(TabularCellRow, 'cell-actual')
        cell.value, cell.revision_number = 115000, cell.revision_number + 1
        variance = await writer.get(TabularCellRow, 'cell-variance')
        variance.value, variance.revision_number = 15000, variance.revision_number + 1
        await writer.commit()
    async with cc.case.factory() as db:
        current = await _basis(cc, db, fragment, calls=[{'name': 'tabular', 'result_is_error': False,
            'result_content': json.dumps({'tabular_id': 'correction-table'})}])
        assert current['current_tables'][0]['rows'][0]['values']['actual'] == 115000
        assert current['current_tables'][0]['rows'][0]['values']['variance'] == 15000


@pytest.mark.parametrize('state', ['running', 'stale'])
async def test_unfinished_work_remains_a_reference_not_current_values(native_correction_case, state):
    cc = native_correction_case
    async with cc.case.factory() as db:
        if state == 'running':
            (await db.get(TabularTableRow, 'correction-table')).status = 'running'
        else:
            (await db.get(TabularCellRow, 'cell-actual')).is_stale = True
        await db.commit()
        fragment = await _fragment(cc, db)
        assert fragment.provenance.authority_status == 'saved_result_reference'
        assert 'current_result' not in json.loads(fragment.content)


async def test_reopening_context_still_rechecks_underlying_source_access(native_correction_case):
    from datetime import UTC, datetime

    cc = native_correction_case
    async with cc.case.factory() as db:
        fragment = await _fragment(cc, db)
    async with cc.case.factory() as writer:
        source = await writer.get(VaultFileRow, cc.source.capture_file_id)
        source.deleted_at = datetime.now(UTC)
        await writer.commit()
    async with cc.case.factory() as db:
        with pytest.raises(HTTPException) as denied:
            await _basis(cc, db, fragment)
        assert denied.value.status_code in {403, 404}
