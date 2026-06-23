"""Demo-matter facts — the single source of truth across all documents.

Aurora Holdings, Inc. is the demo client. Every matter ties to Aurora; party
names, dates, dollar amounts, defined terms, and legal-style cross references
all flow from this module so each document in a matter is internally
consistent (the LOI's purchase price equals the Acquisition Agreement's,
which equals the working-capital exhibit's base, which equals the financials).

Edit a value here; every document regenerates accordingly.
"""

from __future__ import annotations

from datetime import date


def usd(amount: int | float, *, no_cents: bool = True) -> str:
    """Format a dollar figure (defined here for use in class fields if needed)."""
    if no_cents:
        return f"${amount:,.0f}"
    return f"${amount:,.2f}"


def zar(amount: int | float) -> str:
    """Format a Rand figure for SA matter."""
    return f"R{amount:,.0f}"


# ---------------------------------------------------------------------------
# The demo firm
# ---------------------------------------------------------------------------

class Aurora:
    """The single demo client — a diversified holding company."""
    legal_name = "Aurora Holdings, Inc."
    short_name = "Aurora"
    formation_state = "Delaware"
    hq_address = "1209 Orange Street, Wilmington, Delaware 19801"
    ein = "47-3829104"
    website = "auroraholdings.com"
    fiscal_year_end = "December 31"
    ticker = None  # private holding company

    # Officers — referenced consistently across docs in every matter
    ceo_name = "Margaret R. Whitfield"
    cfo_name = "David A. Reyes"
    gc_name = "Helen K. Rasmussen"
    coo_name = "Jonathan T. Marsh"
    treasurer_name = "Priya N. Iyer"
    chief_audit_executive = "Eleanor S. Kovacs"


# ---------------------------------------------------------------------------
# Outside counsel (used across legal matters)
# ---------------------------------------------------------------------------

class SterlingCrest:
    legal_name = "Sterling Crest LLP"
    address = "885 Third Avenue, 28th Floor, New York, New York 10022"
    phone = "+1 (212) 555-0149"
    lead_partner_name = "Robert J. Halverson"
    associate_name = "Yui Tanaka"


# ---------------------------------------------------------------------------
# Auditor (used in audit matter + financial statements)
# ---------------------------------------------------------------------------

class Auditor:
    legal_name = "Brennan Voss & Co., LLP"
    address = "1450 Brickell Avenue, Suite 2100, Miami, Florida 33131"
    engagement_partner = "Thomas D. Sutherland, CPA"
    audit_year = 2025


# ---------------------------------------------------------------------------
# Matter 1 — Project Triton (Aurora acquiring Polaris Materials, Inc.)
# ---------------------------------------------------------------------------

class ProjectTriton:
    code_name = "Project Triton"
    deal_type = "100% acquisition (cash, stock-purchase)"
    effective_loi_date = date(2026, 4, 28)
    effective_nda_date = date(2026, 4, 14)
    target_signing_date = date(2026, 5, 22)
    target_closing_date = date(2026, 8, 14)

    # The target
    target_legal_name = "Polaris Materials, Inc."
    target_short_name = "Polaris"
    target_formation_state = "Texas"
    target_hq_address = "5500 Memorial Drive, Suite 600, Houston, Texas 77007"
    target_industry = "specialty chemicals manufacturing (industrial coatings + adhesives)"
    target_ceo_name = "Andre L. Petrov"
    target_cfo_name = "Catherine M. Yoon"
    target_general_counsel = "Owen J. Bradley"
    target_employees_us = 412
    target_employees_intl = 87  # Mexico (Monterrey plant)
    target_facilities = (
        "two manufacturing facilities (Houston, Texas; Monterrey, "
        "Mexico) and three distribution centers (Edison, New Jersey; "
        "Riverside, California; Atlanta, Georgia)"
    )

    # Financial parameters (FY 2025 audited)
    target_revenue_fy2025 = 283_400_000  # $283.4M
    target_ebitda_fy2025 = 52_100_000    # $52.1M (18.4% margin)
    target_ebitda_margin = 18.4
    target_net_debt = 45_300_000         # $45.3M

    # Deal economics
    enterprise_value = 487_000_000       # $487M
    equity_value = 441_700_000           # EV - net debt
    ebitda_multiple = 9.35               # 487 / 52.1
    base_cash_consideration = 475_000_000
    working_capital_target = 38_000_000  # $38M rolling 12-mo average
    working_capital_collar = 2_500_000   # ±$2.5M
    escrow_pct = 0.05
    escrow_amount = 24_350_000           # 5% of equity value
    escrow_release_months = 18
    fundamental_rep_survival_years = 5
    general_rep_survival_months = 18
    termination_fee_pct = 3.0
    termination_fee = 13_251_000         # 3.0% of equity value
    reverse_termination_fee = 22_085_000  # 5.0% of equity value
    match_rights_business_days = 4

    # Counterparty advisors
    target_counsel = "Whitman Carrera & Bains LLP"
    target_counsel_lead = "Veronica J. Ortiz"
    buyer_financial_advisor = "Ridgepoint Capital Partners"
    target_financial_advisor = "Halberd Securities, LLC"

    # Bidder context (per CEO clarification in the demo conversation)
    rumored_competing_bidder = "an unnamed strategic acquirer in adjacent specialty-chemicals segment"


# ---------------------------------------------------------------------------
# Matter 2 — Sea Point Apartment (Aurora's SA subsidiary executive housing)
# ---------------------------------------------------------------------------

class SeaPoint:
    """Aurora Holdings Africa (Pty) Ltd's purchase of a Cape Town apartment
    as corporate housing for its newly relocated Regional Head, Africa."""
    matter_name = "Sea Point Apartment Acquisition"
    aurora_sa_legal_name = "Aurora Holdings Africa (Pty) Ltd"
    aurora_sa_registration = "2019/284716/07"
    relocating_executive = "Nomvula T. Mahlangu"
    executive_role = "Regional Head, Africa"

    # The property
    property_address = "Apartment 802, The Crescent, 123 Beach Road, Sea Point, Cape Town 8005"
    property_size_sqm = 95
    property_bedrooms = 3
    property_bathrooms = 2
    property_parking_bays = 1
    property_floor = 8
    property_built_year = 2012
    property_levies_zar_per_month = 4_200
    property_view = "partial sea view (north-west)"

    # Pricing
    list_price_zar = 8_950_000
    offer_price_zar = 8_400_000
    final_price_zar = 8_550_000  # negotiated
    transfer_duties_zar = 854_500
    legal_fees_zar = 67_500
    total_purchase_costs_zar = 9_472_000

    # Parties
    seller_name = "Estate of the Late Reginald F. van der Merwe"
    seller_executor = "Hendrik J. van Schalkwyk"
    seller_attorney = "STBB Smith Tabata Buchanan Boyes Inc."
    buyer_attorney = "ENS Africa (Cape Town)"
    buyer_attorney_lead = "Anika R. Botha"
    listing_agent = "Pam Golding Properties — Sea Point"
    listing_agent_individual = "Theresa M. Lategan"
    body_corporate_managing_agent = "Trafalgar Property Management"

    # Dates
    offer_date = date(2026, 4, 18)
    acceptance_date = date(2026, 4, 22)
    target_transfer_date = date(2026, 6, 30)
    inspection_date = date(2026, 4, 26)


# ---------------------------------------------------------------------------
# Matter 3 — Lakeside Industrial (Aurora CRE Development)
# ---------------------------------------------------------------------------

class Lakeside:
    matter_name = "Lakeside Industrial Park — Phase II Development"
    project_code = "Project Lakeside"
    site_address = "12000 Lakeside Industrial Boulevard, Hayward, California 94545"
    site_acres = 28.6
    site_zoning = "M-2 (General Industrial)"
    site_apn = "455-0089-014-00"

    # Aurora ownership entity
    sponsor_legal_name = "Aurora Industrial Properties II, LLC"
    sponsor_formation_state = "Delaware"
    sponsor_managing_member = Aurora.legal_name

    # Development program
    program_total_sf = 480_000
    program_buildings = 4  # 120K each
    program_clear_height_ft = 36
    program_loading_doors = 96
    program_parking_stalls = 412

    # Financials
    land_cost_usd = 27_500_000
    hard_costs_usd = 76_800_000
    soft_costs_usd = 14_200_000
    total_development_cost = 118_500_000
    construction_loan_usd = 82_950_000  # 70% LTC
    construction_loan_rate = 6.85       # SOFR + 175bp
    permanent_takeout_loan_usd = 91_000_000
    untrended_yield_on_cost = 7.85      # %
    stabilized_cap_rate = 5.75          # %
    construction_lender = "Bank of the West Commercial Real Estate"
    permanent_lender_indicative = "MetLife Investment Management"

    # Schedule
    closing_date = date(2025, 11, 14)  # land closed already
    construction_start = date(2026, 5, 15)
    substantial_completion = date(2027, 8, 30)
    stabilization_target = date(2028, 6, 30)


# ---------------------------------------------------------------------------
# Matter 4 — Aurora Q3 SOX Audit
# ---------------------------------------------------------------------------

class SoxAudit:
    matter_name = "FY2026 Q3 SOX 404 Audit Cycle"
    audit_period = "Quarter ended September 30, 2026"
    fiscal_year = 2026
    walkthrough_date_range = "August 15 – September 12, 2026"

    # Engagement
    auditor_firm = Auditor.legal_name
    auditor_partner = Auditor.engagement_partner
    auditor_senior_manager = "Lina V. Calderón, CPA"
    auditor_in_charge = "Marcus T. Bennett, CPA"

    # Internal client
    aurora_chief_audit_executive = Aurora.chief_audit_executive
    aurora_internal_audit_director = "Mateo R. Vélez, CIA, CISA"
    aurora_sox_pmo = "Sasha L. Greenberg, CPA"

    # Process scope (Q3 deep-dive)
    primary_process = "Revenue Recognition (ASC 606)"
    secondary_processes = (
        "Order-to-Cash, IT General Controls (Oracle Fusion ERP), "
        "Period-End Financial Reporting Close"
    )

    # Findings (preliminary — feed into the memo)
    deficiencies_count = 3
    deficiency_severities = ("Significant Deficiency", "Control Deficiency", "Control Deficiency")


# ---------------------------------------------------------------------------
# Matter 5 — Aurora D&O Renewal
# ---------------------------------------------------------------------------

class DoRenewal:
    matter_name = "FY2027 Directors & Officers Liability Renewal"
    expiring_policy_period = "May 1, 2025 — April 30, 2026"
    renewal_period = "May 1, 2026 — April 30, 2027"

    # Coverage tower
    primary_carrier = "Chubb (Federal Insurance Co.)"
    primary_limit_usd = 25_000_000
    primary_premium_expiring = 487_500
    primary_premium_renewal_quoted = 502_125  # +3.0% RoR change
    primary_retention_each_loss = 2_500_000

    excess_layer_1_carrier = "AIG (National Union Fire Ins. Co.)"
    excess_layer_1_attachment = 25_000_000
    excess_layer_1_limit = 25_000_000
    excess_layer_1_premium = 218_500

    excess_layer_2_carrier = "Berkshire Hathaway Specialty Insurance"
    excess_layer_2_attachment = 50_000_000
    excess_layer_2_limit = 25_000_000
    excess_layer_2_premium = 142_750

    side_a_carrier = "Marsh-managed Side A DIC tower (Sompo, Hartford, AXA XL)"
    side_a_limit = 50_000_000
    side_a_premium = 287_400

    total_tower_limit = 125_000_000
    total_premium = 1_150_775

    # Broker
    broker_firm = "Marsh USA, Inc."
    broker_lead = "Kenneth A. Pellegrino"
    broker_account_manager = "Yui M. Nakamura"

    # Risk profile
    market_cap_estimate = "Aurora is privately held; pro-forma equity value approximately $4.8B based on most recent third-party valuation"
    employee_count = 11_400
    pending_securities_litigation = "None"

    expiring_loss_runs_pending = 2  # both immaterial / withdrawn


# ---------------------------------------------------------------------------
# Matter 6 — Aurora Market Entry Strategy (Aurora as consulting client)
# ---------------------------------------------------------------------------

class MarketEntry:
    matter_name = "Southeast Asia Market Entry Strategic Review"
    project_code = "Project Asteria"
    target_geography = "Southeast Asia (Indonesia, Vietnam, Philippines as primary candidates)"
    target_segment = "Industrial coatings + building-products distribution"

    # Engagement
    consulting_firm = "Bridgewater Strategy Partners"
    consulting_partner = "Hiroshi T. Yamamoto, Senior Partner"
    consulting_principal = "Aaliyah J. Edwards, Principal"
    engagement_fee_usd = 1_850_000
    engagement_term_weeks = 14

    # Aurora client team
    sponsor_executive = Aurora.coo_name
    project_lead = "Daniel K. Ortega, VP Strategic Development"

    # Deliverables
    deliverable_count = 4  # market diagnostic, entry-mode comparison, financial case, roadmap

    # Key facts to drive consistency
    indonesia_market_size_usd = 4_200_000_000
    vietnam_market_size_usd = 1_950_000_000
    philippines_market_size_usd = 1_120_000_000


# ---------------------------------------------------------------------------
# Matter 7 — Aurora HR Transformation
# ---------------------------------------------------------------------------

class HRTransform:
    matter_name = "Aurora 2027 HR Transformation Program"
    program_code = "Project Compass"
    program_duration_months = 18

    aurora_chro = "Vincent O. Achebe"
    program_director = "Maya P. Westbrook, Senior Director, HR Transformation"
    transformation_partner = "Mercer (HR & Compensation)"
    technology_partner = "Workday (HRIS replatform)"

    # Workstream leads
    workstream_culture = "Adèle K. Müller (HR Business Partner Lead)"
    workstream_total_rewards = "Brian D. Kowalski (Total Rewards Lead)"
    workstream_talent = "Priya S. Iyengar (Talent Acquisition Lead)"
    workstream_hris = "Reginald M. Faulkner (HR Technology Lead)"

    # Quantitative anchors
    headcount_total = 11_400
    headcount_us = 7_850
    headcount_intl = 3_550
    pay_band_count = 21
    annual_total_rewards_spend_usd = 1_320_000_000

    # Engagement survey results (from baseline December 2025 administration)
    engagement_score = 71  # of 100
    engagement_score_target = 78
    voluntary_attrition_rate = 14.2  # %
    voluntary_attrition_target = 11.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Matter 8 — Polaris Litigation Defense (Cabrera FLSA collective action)
# ---------------------------------------------------------------------------

class CabreraLitigation:
    matter_name = "Cabrera v. Polaris Materials, Inc. — FLSA Defense"
    case_caption = "Cabrera, et al. v. Polaris Materials, Inc."
    case_number = "Cause No. 2025-CI-08147"
    court = "295th Judicial District Court of Harris County, Texas"
    filed_date = date(2025, 10, 14)
    defendant = "Polaris Materials, Inc. (now indirectly owned by Aurora)"
    defense_counsel = "Jackson Lewis P.C. (Houston office)"
    defense_lead = "Beatriz Y. Hernández, Partner"
    defense_associate = "Marcus K. Threlfall, Senior Associate"
    plaintiffs_counsel = "Tinsman & Sciano, P.C. (San Antonio)"
    plaintiffs_lead = "Edward J. Tinsman III"
    named_plaintiffs_count = 14
    putative_collective_size = 412  # all current/former Houston plant hourly employees
    alleged_unpaid_overtime_per_employee = 8_400  # $8,400 average
    estimated_collective_exposure_low = 1_400_000
    estimated_collective_exposure_high = 2_200_000
    settlement_authority_approved = 750_000

    deposition_witness_name = "Tomás A. Cabrera"
    deposition_witness_role = "Lead-named plaintiff; senior production operator"
    deposition_date = date(2026, 4, 22)
    deposition_court_reporter = "Sandra E. Whitlock, CSR/RPR (Esquire Deposition Solutions)"


# ---------------------------------------------------------------------------
# Matter 9 — Aurora Employment Investigation (independent HR investigation)
# ---------------------------------------------------------------------------

class EmploymentInvestigation:
    matter_name = "Aurora HR Investigation — Project Cardinal"
    investigation_code = "Project Cardinal"
    subject_employee_name = "[Senior Manager — Mid-Atlantic Sales]"  # anonymized
    complaint_date = date(2026, 3, 14)
    investigation_start = date(2026, 3, 17)
    investigation_complete = date(2026, 4, 28)
    investigator_firm = "Littler Mendelson P.C. (DC)"
    investigator_lead = "Camille R. Vasquez, Special Counsel"
    complainant_count = 3
    witness_count = 11
    findings_summary = "Substantiated — pattern of conduct violating Aurora Code of Conduct"
    recommended_action = "Termination of employment; for-cause"


# ---------------------------------------------------------------------------
# Matter 10 — Aurora Specialty Insurance Portfolio (P&C lines)
# ---------------------------------------------------------------------------

class SpecialtyInsurance:
    matter_name = "Aurora FY2027 Specialty Insurance Portfolio Renewal"
    aurora_total_insured_value = 3_840_000_000  # $3.84B TIV
    locations_count = 12
    primary_property_carrier = "FM Global"
    primary_casualty_carrier = "Liberty Mutual"
    workers_comp_carrier = "Travelers"
    cyber_carrier = "Chubb (Federal Insurance Co.)"
    epli_carrier = "Hartford"

    expiring_property_premium = 4_812_000
    renewal_property_premium_quoted = 5_205_500  # +8.2% reflecting cat losses
    expiring_casualty_premium = 1_847_000
    renewal_casualty_premium_quoted = 1_965_000  # +6.4%

    aggregated_claims_5yr = 47
    aggregated_claim_paid_5yr = 8_920_000


# ---------------------------------------------------------------------------
# Matter 11 — Aurora Treasury & Cash Forecast Pack
# ---------------------------------------------------------------------------

class Treasury:
    matter_name = "Aurora Q4 2026 Treasury & 13-Week Cash Forecast Pack"
    forecast_horizon_weeks = 13
    forecast_start = date(2026, 10, 7)
    forecast_end = date(2027, 1, 6)
    starting_cash_balance = 287_400_000
    revolver_facility_size = 600_000_000
    revolver_outstanding = 145_000_000
    revolver_availability = 455_000_000
    senior_notes_outstanding = 1_200_000_000
    senior_notes_coupon = 4.875
    next_debt_payment_date = date(2026, 11, 15)
    next_debt_payment_amount = 29_250_000  # semi-annual interest

    treasury_team_lead = Aurora.treasurer_name
    treasury_analyst = "Dominic J. Calloway"


# ---------------------------------------------------------------------------
# Matter 12 — Equity Research (Aurora's research on a peer)
# ---------------------------------------------------------------------------

class EquityResearch:
    matter_name = "Sector Coverage — RPM International (NYSE: RPM)"
    target_company = "RPM International Inc."
    target_ticker = "NYSE: RPM"
    target_market_cap = 14_700_000_000
    target_fiscal_year_end = "May 31"
    target_recent_revenue = 7_360_000_000
    target_recent_ebitda_margin = 13.4
    research_analyst = "Iris H. Nakamoto, CFA — Aurora Capital Strategy"
    research_associate = "Levi M. Donovan"
    coverage_initiation_date = date(2026, 4, 22)
    rating = "BUY"
    target_price = 142.00
    current_price = 121.50


# ---------------------------------------------------------------------------
# Matter 13 — Aurora CRE Asset Management Portfolio (Phase I, completed 2024)
# ---------------------------------------------------------------------------

class AssetManagement:
    matter_name = "Aurora Industrial Properties I — Quarterly Asset Management Pack"
    portfolio_name = "Lakeside Industrial Park — Phase I (4 stabilized buildings, 432K SF)"
    portfolio_acquired_or_built = date(2022, 6, 30)  # delivered 2024, stabilized 2024
    portfolio_in_service_date = date(2024, 1, 31)
    current_occupancy = 96.4  # %
    annualized_noi = 8_240_000
    valuation_q3_2026 = 162_300_000
    cap_rate_implied = 5.08

    tenant_count = 7
    largest_tenant_name = "NorCal Logistics Group"
    largest_tenant_sf = 145_000
    largest_tenant_lease_expiration = date(2034, 12, 31)


# ---------------------------------------------------------------------------
# Matter 14 — Aurora Brand & Marketing Pack
# ---------------------------------------------------------------------------

class Marketing:
    matter_name = "Aurora 2026 Brand Refresh & Campaign Activation"
    campaign_name = "Aurora Built — H2 2026 Industrial Brand Campaign"
    campaign_budget = 14_800_000
    cmo = "Stephanie L. Aldrin"
    brand_director = "Renaud Q. Vallieres"
    creative_agency = "Wieden+Kennedy New York"
    media_agency = "Mindshare North America"
    pr_agency = "Edelman"
    target_segments = "Specialty industrial buyers + commercial-development decision makers"
    nps_baseline = 41
    nps_target = 52
    aided_brand_awareness_baseline = 28
    aided_brand_awareness_target = 42


# ---------------------------------------------------------------------------
# Matter 15 — Aurora Compliance & Vendor Risk Library
# ---------------------------------------------------------------------------

class Compliance:
    matter_name = "Aurora Compliance Program — 2026 Refresh"
    chief_compliance_officer = "Aurelia D. Jansen, JD"
    deputy_compliance_officer = "Renzo K. Marquez"
    program_areas = (
        "Anti-Bribery (FCPA + UK Bribery Act); Trade Sanctions (OFAC); "
        "Antitrust; Data Privacy (GDPR + CCPA); Anti-Money Laundering"
    )
    vendor_count_total = 1_847
    vendor_high_risk_count = 142
    vendor_critical_count = 38
    sample_vendor_name = "Vértice Logística S.A. de C.V. (Monterrey supply chain provider)"
    sample_vendor_country = "Mexico"
    sample_vendor_annual_spend = 4_280_000


# ---------------------------------------------------------------------------
# Matter 16 — Consulting Research Pack (industry intelligence)
# ---------------------------------------------------------------------------

class ConsultingResearch:
    matter_name = "Specialty Industrial Coatings — Industry Intelligence Q2 2026"
    industry_market_size_global = 142_000_000_000
    industry_growth_cagr = 5.4
    competitors_profiled = ["PPG Industries", "Sherwin-Williams", "Akzo Nobel", "Nippon Paint", "Axalta", "RPM International"]
    research_lead = "Tomás R. Salgado, Industry Expert"
    customer_survey_n = 412
    customer_nps = 47


# ---------------------------------------------------------------------------
# Matter 17 — Aurora Residential Buyer-Side Pack
# ---------------------------------------------------------------------------

class ResidentialBuyer:
    matter_name = "Senior Executive Relocation — Westchester Property Search"
    relocating_executive = "Robert E. Kingston, Lead Independent Director"
    target_locations = "Bedford / Pound Ridge / Chappaqua, Westchester County, New York"
    budget_range_low = 3_400_000
    budget_range_high = 4_600_000
    target_size_sf = "5,000-7,500"
    target_acreage = "2-5 acres"
    buyer_advisor_firm = "Houlihan Lawrence (Bedford Office)"
    buyer_advisor_lead = "Cynthia B. Holmgren-Reed"
    candidate_property_address = "47 Banksville Road, Bedford, NY 10506"
    candidate_property_list_price = 4_295_000
    candidate_property_size_sf = 6_840
    candidate_property_acres = 3.4
    candidate_property_year_built = 1998
    candidate_property_bedrooms = 5
    candidate_property_bathrooms = 5.5


def usd_in_millions(amount: int | float) -> str:
    """Format as e.g. '$487.0 million' for narrative prose."""
    return f"${amount / 1_000_000:.1f} million"


def zar_in_millions(amount: int | float) -> str:
    """Format as e.g. 'R8.55 million'."""
    return f"R{amount / 1_000_000:.2f} million"


def date_long(d: date) -> str:
    """Format date as e.g. 'May 22, 2026' for legal-document register."""
    return d.strftime("%B %-d, %Y")


def date_long_sa(d: date) -> str:
    """Format date in South African register: '22 May 2026'."""
    return d.strftime("%-d %B %Y")
