"""Native table exports must not turn source text into executable formulas."""
import io

import pytest
from openpyxl import load_workbook

from cyrenza.cre.tabular import export_review_xlsx
from cyrenza.models import ProfessionalWorkRow, TabularCellRow, TabularColumnRow, TabularSubjectRow, TabularTableRow


@pytest.mark.asyncio
async def test_untrusted_labels_values_and_evidence_export_as_literal_text(test_client):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        scope = {"tenant_id": "test-tenant-456", "workspace_id": "test-ws-001"}
        work = ProfessionalWorkRow(id="literal-work", **scope, created_by_user_id="test-user-123",
            assignment_type="lease_review", title="Literal export", purpose="Inspect supplied text")
        db.add(work)
        await db.flush()
        table = TabularTableRow(id="literal-table", **scope, professional_work_id=work.id,
            created_by_user_id="test-user-123", owner_user_id="test-user-123", title="=1+1",
            table_kind="flexible", row_subject_type="custom")
        db.add(table)
        await db.flush()
        column = TabularColumnRow(id="literal-column", **scope, tabular_id=table.id,
            key="literal", label="=2+2", data_type="text", mode="extraction", created_by_user_id="test-user-123")
        row = TabularSubjectRow(id="literal-row", **scope, tabular_id=table.id,
            record_key="literal", label="=3+3", subject_type="custom", created_by_user_id="test-user-123")
        db.add_all([column, row])
        await db.flush()
        db.add(TabularCellRow(id="literal-cell", **scope, tabular_id=table.id, row_id=row.id,
            column_id=column.id, value="=4+4", display_value="=4+4", execution_status="completed",
            provenance_sources=[{"source_type": "vault", "source_id": "literal-source", "quoted_text": "=5+5"}]))
        await db.commit()
        raw = await export_review_xlsx(db, table)
    workbook = load_workbook(io.BytesIO(raw), data_only=False)
    assert workbook.properties.title == "=1+1"
    assert workbook.sheetnames == ["Review", "Sources"]
    expected = {"=2+2", "=3+3", "=4+4", "=5+5"}
    found = set()
    for sheet in workbook:
        for row in sheet:
            for cell in row:
                assert cell.data_type != "f", (sheet.title, cell.coordinate, cell.value)
                assert cell.value not in {"literal-work", "test-user-123", "literal-cell"}
                if cell.value in expected:
                    found.add(cell.value)
    assert found == expected
    workbook.close()
