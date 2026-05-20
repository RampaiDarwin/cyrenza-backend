"""Unit tests for the Wave 6.7 FX-rate service.

Tests the public API contract + the typed-error fallback paths.
HTTP calls are mocked so the suite runs offline. A separate
``test_fx_rates_real_api`` integration test (under @pytest.mark.real_http)
verifies the live Frankfurter API contract — kept out of the default
suite so the unit test loop stays fast + offline.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.finance.fx_rates import (
    FX_BASE_CURRENCY,
    FxRateResult,
    FxRateUnavailable,
    get_fx_rate,
    get_fx_rate_with_metadata,
)


# Sample EUR-base rate payload — shape matches Frankfurter's actual response
_SAMPLE_PAYLOAD = {
    "amount": 1.0,
    "base": "EUR",
    "date": "2026-05-03",
    "rates": {
        "USD": 1.0850,
        "GBP": 0.8520,
        "JPY": 162.45,
        "CHF": 0.9650,
        "AUD": 1.6450,
        "CAD": 1.4720,
        "SGD": 1.4650,
        "HKD": 8.4500,
        "INR": 90.50,
    },
}


@pytest.fixture
def mock_httpx_success():
    """Patch httpx so all FX calls return _SAMPLE_PAYLOAD."""
    with patch("cyrenza.finance.fx_rates.httpx.AsyncClient") as mock_client:
        mock_resp = MagicMock()
        mock_resp.json.return_value = _SAMPLE_PAYLOAD
        mock_resp.raise_for_status = MagicMock()
        instance = AsyncMock()
        instance.get = AsyncMock(return_value=mock_resp)
        mock_client.return_value.__aenter__.return_value = instance
        yield instance


@pytest.fixture
def mock_redis_unavailable():
    """Patch Redis so cache always misses (forces fresh API hit)."""
    with patch("cyrenza.finance.fx_rates._redis_get",
               new_callable=AsyncMock, return_value=None):
        with patch("cyrenza.finance.fx_rates._redis_set",
                   new_callable=AsyncMock, return_value=None):
            yield


# ---------------------------------------------------------------------------
# Same-currency (identity) — no network hit
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_same_currency_returns_identity_rate():
    """USD → USD must return rate=1.0 with zero network calls."""
    result = await get_fx_rate_with_metadata("USD", "USD")
    assert result.rate == 1.0
    assert result.from_currency == "USD"
    assert result.to_currency == "USD"
    assert "identity" in result.source.lower()


@pytest.mark.asyncio
async def test_get_fx_rate_convenience_wrapper():
    """The bare ``get_fx_rate`` returns the float directly."""
    rate = await get_fx_rate("EUR", "EUR")
    assert rate == 1.0


# ---------------------------------------------------------------------------
# Cross-rate math
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_eur_base_pair(mock_httpx_success, mock_redis_unavailable):
    """EUR → USD should return rates[USD] directly (1.085)."""
    result = await get_fx_rate_with_metadata("EUR", "USD")
    assert result.rate == pytest.approx(1.0850, rel=1e-4)
    assert result.from_currency == "EUR"
    assert result.to_currency == "USD"
    assert result.as_of_date == "2026-05-03"


@pytest.mark.asyncio
async def test_non_eur_cross_rate(mock_httpx_success, mock_redis_unavailable):
    """USD → GBP should compute as rates[GBP] / rates[USD] = 0.8520 / 1.0850."""
    result = await get_fx_rate_with_metadata("USD", "GBP")
    expected = 0.8520 / 1.0850
    assert result.rate == pytest.approx(expected, rel=1e-4)


@pytest.mark.asyncio
async def test_currency_to_eur_inverts(mock_httpx_success, mock_redis_unavailable):
    """USD → EUR should be 1 / rates[USD] = 1 / 1.0850."""
    result = await get_fx_rate_with_metadata("USD", "EUR")
    expected = 1.0 / 1.0850
    assert result.rate == pytest.approx(expected, rel=1e-4)


# ---------------------------------------------------------------------------
# Error paths — typed FxRateUnavailable
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unknown_currency_raises_typed_error(
    mock_httpx_success, mock_redis_unavailable,
):
    """A currency not in the ECB reference set (e.g., ZWG) must raise."""
    with pytest.raises(FxRateUnavailable, match="not in ECB reference set"):
        await get_fx_rate_with_metadata("USD", "ZWG")


@pytest.mark.asyncio
async def test_empty_currency_code_raises():
    with pytest.raises(FxRateUnavailable, match="Currency code missing"):
        await get_fx_rate_with_metadata("", "USD")
    with pytest.raises(FxRateUnavailable, match="Currency code missing"):
        await get_fx_rate_with_metadata("USD", "")


@pytest.mark.asyncio
async def test_api_unreachable_raises_typed_error(mock_redis_unavailable):
    """When httpx fails the wrapper must raise FxRateUnavailable."""
    import httpx
    with patch("cyrenza.finance.fx_rates.httpx.AsyncClient") as mock_client:
        instance = AsyncMock()
        instance.get = AsyncMock(side_effect=httpx.ConnectError("boom"))
        mock_client.return_value.__aenter__.return_value = instance
        with pytest.raises(FxRateUnavailable, match="API unreachable"):
            await get_fx_rate_with_metadata("USD", "GBP")


@pytest.mark.asyncio
async def test_malformed_payload_raises(mock_redis_unavailable):
    """Empty / missing 'rates' key must raise FxRateUnavailable."""
    with patch("cyrenza.finance.fx_rates.httpx.AsyncClient") as mock_client:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"date": "2026-05-03"}  # no rates key
        mock_resp.raise_for_status = MagicMock()
        instance = AsyncMock()
        instance.get = AsyncMock(return_value=mock_resp)
        mock_client.return_value.__aenter__.return_value = instance
        with pytest.raises(FxRateUnavailable, match="returned no rates"):
            await get_fx_rate_with_metadata("USD", "GBP")


# ---------------------------------------------------------------------------
# Footnote contract — used by the synthesis prompt for audit footers
# ---------------------------------------------------------------------------


def test_footnote_carries_rate_pair_and_date():
    r = FxRateResult(
        from_currency="USD", to_currency="GBP", rate=0.7895,
        as_of_date="2026-05-03",
    )
    fn = r.to_footnote()
    assert "USD" in fn and "GBP" in fn
    assert "0.7895" in fn
    assert "2026-05-03" in fn
    assert "ECB" in fn  # source attribution


# ---------------------------------------------------------------------------
# Cache hit path — when Redis returns a cached payload, no httpx call fires
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cache_hit_skips_http():
    """Cached payload bypasses httpx entirely."""
    import json
    with patch("cyrenza.finance.fx_rates._redis_get",
               new_callable=AsyncMock,
               return_value=json.dumps(_SAMPLE_PAYLOAD)):
        with patch("cyrenza.finance.fx_rates.httpx.AsyncClient") as mock_client:
            result = await get_fx_rate_with_metadata("EUR", "USD")
            assert result.rate == pytest.approx(1.0850, rel=1e-4)
            mock_client.assert_not_called()


@pytest.mark.asyncio
async def test_corrupt_cache_falls_through_to_http(
    mock_httpx_success, mock_redis_unavailable,
):
    """Malformed cache value (bad JSON) must trigger a fresh fetch."""
    with patch("cyrenza.finance.fx_rates._redis_get",
               new_callable=AsyncMock, return_value="not-json{"):
        result = await get_fx_rate_with_metadata("EUR", "USD")
        assert result.rate == pytest.approx(1.0850, rel=1e-4)
