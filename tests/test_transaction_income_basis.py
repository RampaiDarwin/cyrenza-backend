"""Do not count the same rent twice or replace an explicit zero NOI."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.cre.transaction_underwriting import _derive_assumptions


@pytest.mark.asyncio
@pytest.mark.parametrize("noi,rental,expected",[(None,100,80),(0,100,0),(None,0,-20),(None,None,130)])
async def test_operating_income_and_rent_roll_are_alternative_rental_bases(monkeypatch,noi,rental,expected):
    rows=[SimpleNamespace(normalized_category="property_tax",normalized_amount=20,amount=20)]
    if rental is not None:
        rows.append(SimpleNamespace(normalized_category="rental_income",normalized_amount=rental,amount=rental))
    if noi is not None:
        rows.append(SimpleNamespace(normalized_category="net_operating_income",normalized_amount=noi,amount=noi))
    session=SimpleNamespace(scalars=AsyncMock(side_effect=[
        SimpleNamespace(all=lambda:rows),
        SimpleNamespace(all=lambda:[SimpleNamespace(base_rent_annual=150,occupancy_status="occupied")]),
    ]))
    async def native(db,deal,values):
        return values
    monkeypatch.setattr("cyrenza.cre.transaction_underwriting._derive_native_assumptions",native)
    deal=SimpleNamespace(id="d",tenant_id="t",deal_type="refinance",target_price=None,property_id=None)
    result=await _derive_assumptions(session,deal,{
        "operating_statement":SimpleNamespace(id="statement"),"rent_roll":SimpleNamespace(id="rent-roll"),
    },{})
    assert result["noi"]==expected
    assert session.scalars.await_count==(2 if noi is None and rental is None else 1)
