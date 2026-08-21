"""Conservative, versioned jurisdiction overlays for CRE execution.

These packs encode safe conventions and required confirmations, not legal or
tax advice. Unknown jurisdictions receive no imported defaults.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class JurisdictionPack:
    pack_id: str
    version: str
    country_code: str | None
    validation_status: str
    currency: str | None
    preferred_area_units: tuple[str, ...]
    required_confirmations: tuple[str, ...]

    def to_dict(self) -> dict:
        return asdict(self)


_GLOBAL = JurisdictionPack(
    pack_id="global-conservative",
    version="1.0.0",
    country_code=None,
    validation_status="conservative_fallback",
    currency=None,
    preferred_area_units=(),
    required_confirmations=(
        "currency and area unit",
        "rent quotation period and basis",
        "tax, transfer, VAT or sales-tax treatment",
        "lease, lending and legal conventions",
        "measurement standard",
    ),
)

_ZA = JurisdictionPack(
    pack_id="za-cre-conservative",
    version="1.0.0",
    country_code="ZA",
    validation_status="initial_validated_conventions",
    currency="ZAR",
    preferred_area_units=("sqm",),
    required_confirmations=(
        "rent quotation period and whether amounts include or exclude VAT",
        "recoveries, municipal charges and operating-cost treatment",
        "transfer duty, VAT and transaction-tax treatment from approved advice",
        "lease, title, zoning and lending conclusions from the controlling evidence",
        "measurement basis where area is decision-relevant",
    ),
)


def resolve_jurisdiction_pack(country_code: str | None) -> JurisdictionPack:
    code = str(country_code or "").strip().upper()
    return _ZA if code == "ZA" else _GLOBAL


__all__ = ["JurisdictionPack", "resolve_jurisdiction_pack"]
