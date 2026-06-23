"""Platform-wide finance utilities.

Phase 8 Extension Wave 6.7 entry point — FX-rate service that lets the
artifact synthesis pipeline produce currency-converted figures with
audit-ready "as-of date" footnotes. Future Wave 6+ additions land
here too (rate-limit policies for finance APIs, common multiplier
dictionaries, etc.).
"""

from cyrenza.finance.fx_rates import (
    FX_BASE_CURRENCY,
    FxRateUnavailable,
    get_fx_rate,
    get_fx_rate_with_metadata,
)

__all__ = [
    "FX_BASE_CURRENCY",
    "FxRateUnavailable",
    "get_fx_rate",
    "get_fx_rate_with_metadata",
]
