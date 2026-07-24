"""Consistent facts for the CRE development and asset-management demos."""

from __future__ import annotations

from datetime import date


def usd(amount: int | float, *, no_cents: bool = True) -> str:
    if no_cents:
        return f"${amount:,.0f}"
    return f"${amount:,.2f}"


def usd_in_millions(amount: int | float) -> str:
    return f"${amount / 1_000_000:.1f} million"


def date_long(value: date) -> str:
    return value.strftime("%B %-d, %Y")


class Aurora:
    legal_name = "Aurora Holdings, Inc."
    coo_name = "Jonathan T. Marsh"


class Lakeside:
    deal_name = "Lakeside Industrial Park - Phase II Development"
    project_code = "Project Lakeside"
    site_address = "12000 Lakeside Industrial Boulevard, Hayward, California 94545"
    site_acres = 28.6
    site_zoning = "M-2 (General Industrial)"
    site_apn = "455-0089-014-00"

    sponsor_legal_name = "Aurora Industrial Properties II, LLC"
    sponsor_formation_state = "Delaware"
    sponsor_managing_member = Aurora.legal_name

    program_total_sf = 480_000
    program_buildings = 4
    program_clear_height_ft = 36
    program_loading_doors = 96
    program_parking_stalls = 412

    land_cost_usd = 27_500_000
    hard_costs_usd = 76_800_000
    soft_costs_usd = 14_200_000
    total_development_cost = 118_500_000
    construction_loan_usd = 82_950_000
    construction_loan_rate = 6.85
    permanent_takeout_loan_usd = 91_000_000
    untrended_yield_on_cost = 7.85
    stabilized_cap_rate = 5.75
    construction_lender = "Bank of the West Commercial Real Estate"
    permanent_lender_indicative = "MetLife Investment Management"

    closing_date = date(2025, 11, 14)
    construction_start = date(2026, 5, 15)
    substantial_completion = date(2027, 8, 30)
    stabilization_target = date(2028, 6, 30)


class AssetManagement:
    deal_name = "Aurora Industrial Properties I - Quarterly Asset Management Pack"
    portfolio_name = "Lakeside Industrial Park - Phase I"
    portfolio_acquired_or_built = date(2022, 6, 30)
    portfolio_in_service_date = date(2024, 1, 31)
    current_occupancy = 96.4
    annualized_noi = 8_240_000
    valuation_q3_2026 = 162_300_000
    cap_rate_implied = 5.08
    tenant_count = 7
    largest_tenant_name = "NorCal Logistics Group"
    largest_tenant_sf = 145_000
    largest_tenant_lease_expiration = date(2034, 12, 31)
