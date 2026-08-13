"""Deterministic Deal Room contracts for CRE asset classes.

The frontend uses this registry to render only review tables that make sense for
the property.  Every field maps to a persisted, reviewable CRE table column;
the schema does not advertise work that the backend cannot store or correct.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from cyrenza.cre.native_review_tables import native_table_view


def _column(
    key: str,
    label: str,
    *,
    editable: bool = False,
    kind: str = "text",
) -> dict[str, Any]:
    return {"key": key, "label": label, "editable": editable, "kind": kind}


_REVIEW: dict[str, dict[str, Any]] = {
    "documents": {"id": "documents", "label": "Sources", "kind": "system"},
    "reconciliation": {
        "id": "reconciliation", "label": "Reconciliation", "kind": "system",
    },
    "diligence": {"id": "diligence", "label": "Diligence", "kind": "system"},
}

_OPERATING_STATEMENT: dict[str, Any] = {
    "id": "operating-statement",
    "label": "Operating statement",
    "kind": "table",
    "columns": [
        _column("line_item", "Line item", editable=True),
        _column("normalized_category", "CRE category", editable=True),
        _column("amount", "Reported", editable=True, kind="money"),
        _column("normalized_amount", "Normalised", editable=True, kind="money"),
        _column("statement_basis", "Basis"),
        _column("review_status", "Review"),
    ],
}

_COMMERCIAL_RENT_ROLL: dict[str, Any] = {
    "id": "rent-roll",
    "label": "Rent roll",
    "kind": "table",
    "columns": [
        _column("suite", "Suite", editable=True),
        _column("tenant_name", "Tenant", editable=True),
        _column("occupancy_status", "Occupancy", editable=True),
        _column("rentable_area", "Area", editable=True, kind="area"),
        _column("base_rent_monthly", "Monthly base rent", editable=True, kind="money"),
        _column("lease_expiration_date", "Lease expiry", editable=True, kind="date"),
        _column("review_status", "Review"),
    ],
}

_COMMERCIAL_LEASES: dict[str, Any] = {
    "id": "leases",
    "label": "Leases",
    "kind": "table",
    "columns": [
        _column("suite", "Suite", editable=True),
        _column("tenant_name", "Tenant", editable=True),
        _column("record_type", "Lease record"),
        _column("expiration_date", "Expiry", editable=True, kind="date"),
        _column("recovery_structure", "Recovery", editable=True),
        _column("review_status", "Review"),
    ],
}

_SCHEMAS: dict[str, dict[str, Any]] = {
    "office": {
        "primary_measure": "area",
        "views": [_REVIEW["documents"], _COMMERCIAL_RENT_ROLL, _OPERATING_STATEMENT, _COMMERCIAL_LEASES, _REVIEW["reconciliation"], _REVIEW["diligence"]],
        "review_focus": ["lease rollover", "tenant concentration", "recoveries", "vacancy and downtime", "tenant improvements and commissions"],
    },
    "retail": {
        "primary_measure": "area",
        "views": [
            _REVIEW["documents"],
            {**_COMMERCIAL_RENT_ROLL, "columns": [
                _column("suite", "Unit", editable=True),
                _column("tenant_name", "Tenant", editable=True),
                _column("rentable_area", "Area", editable=True, kind="area"),
                _column("base_rent_monthly", "Base rent", editable=True, kind="money"),
                _column("recovery_structure", "Recovery", editable=True),
                _column("lease_expiration_date", "Lease expiry", editable=True, kind="date"),
                _column("review_status", "Review"),
            ]},
            _OPERATING_STATEMENT,
            _COMMERCIAL_LEASES,
            _REVIEW["reconciliation"], _REVIEW["diligence"],
        ],
        "review_focus": ["anchor concentration", "co-tenancy and exclusivity", "recoveries", "sales-linked rent", "lease rollover"],
    },
    "industrial": {
        "primary_measure": "area",
        "views": [_REVIEW["documents"], _COMMERCIAL_RENT_ROLL, _OPERATING_STATEMENT, _COMMERCIAL_LEASES, _REVIEW["reconciliation"], _REVIEW["diligence"]],
        "review_focus": ["lease rollover", "clear height and loading", "tenant credit", "escalations", "restoration obligations"],
    },
    "logistics": {
        "primary_measure": "area",
        "views": [_REVIEW["documents"], _COMMERCIAL_RENT_ROLL, _OPERATING_STATEMENT, _COMMERCIAL_LEASES, _REVIEW["reconciliation"], _REVIEW["diligence"]],
        "review_focus": ["lease rollover", "tenant concentration", "throughput suitability", "escalations", "replacement rent"],
    },
    "multifamily": {
        "primary_measure": "units",
        "views": [
            _REVIEW["documents"],
            {**_COMMERCIAL_RENT_ROLL, "label": "Unit rent roll", "columns": [
                _column("suite", "Unit", editable=True),
                _column("occupancy_status", "Occupancy", editable=True),
                _column("base_rent_monthly", "In-place rent", editable=True, kind="money"),
                _column("market_rent_monthly", "Market rent", editable=True, kind="money"),
                _column("concessions", "Concessions", editable=True, kind="money"),
                _column("arrears", "Arrears", editable=True, kind="money"),
                _column("lease_expiration_date", "Lease expiry", editable=True, kind="date"),
                _column("review_status", "Review"),
            ]},
            _OPERATING_STATEMENT,
            {**_COMMERCIAL_LEASES, "label": "Leases"},
            _REVIEW["reconciliation"], _REVIEW["diligence"],
        ],
        "review_focus": ["occupancy and collections", "in-place versus market rent", "concessions", "arrears", "unit turnover"],
    },
    "hospitality": {
        "primary_measure": "keys",
        "views": [_REVIEW["documents"], _OPERATING_STATEMENT, _REVIEW["reconciliation"], _REVIEW["diligence"]],
        "review_focus": ["occupancy", "ADR and RevPAR", "departmental margins", "management and franchise fees", "property improvement obligations"],
    },
    "self_storage": {
        "primary_measure": "units",
        "views": [
            _REVIEW["documents"],
            {**_COMMERCIAL_RENT_ROLL, "label": "Unit rent roll", "columns": [
                _column("suite", "Unit or type", editable=True),
                _column("occupancy_status", "Occupancy", editable=True),
                _column("rentable_area", "Area", editable=True, kind="area"),
                _column("base_rent_monthly", "In-place rent", editable=True, kind="money"),
                _column("market_rent_monthly", "Street rate", editable=True, kind="money"),
                _column("concessions", "Concessions", editable=True, kind="money"),
                _column("arrears", "Delinquency", editable=True, kind="money"),
                _column("review_status", "Review"),
            ]},
            _OPERATING_STATEMENT, _REVIEW["reconciliation"], _REVIEW["diligence"],
        ],
        "review_focus": ["physical and economic occupancy", "in-place versus street rates", "concessions", "delinquency", "unit mix"],
    },
    "data_center": {
        "primary_measure": "capacity",
        "views": [
            _REVIEW["documents"],
            {**_COMMERCIAL_RENT_ROLL, "label": "Customer contracts", "columns": [
                _column("suite", "Capacity block", editable=True),
                _column("tenant_name", "Customer", editable=True),
                _column("occupancy_status", "Contract status", editable=True),
                _column("base_rent_monthly", "Contract revenue", editable=True, kind="money"),
                _column("lease_expiration_date", "Contract expiry", editable=True, kind="date"),
                _column("review_status", "Review"),
            ]},
            _OPERATING_STATEMENT,
            {**_COMMERCIAL_LEASES, "label": "Contracts"},
            _REVIEW["reconciliation"], _REVIEW["diligence"],
        ],
        "review_focus": ["contracted and available capacity", "customer concentration", "power cost and availability", "contract rollover", "service-level obligations"],
    },
    "mixed_use": {
        "primary_measure": "area",
        "views": [_REVIEW["documents"], _COMMERCIAL_RENT_ROLL, _OPERATING_STATEMENT, _COMMERCIAL_LEASES, _REVIEW["reconciliation"], _REVIEW["diligence"]],
        "review_focus": ["income by use", "shared cost allocation", "lease rollover", "tenant concentration", "cross-use operating dependencies"],
    },
    "land": {
        "primary_measure": "land_area",
        "views": [_REVIEW["documents"], _REVIEW["reconciliation"], _REVIEW["diligence"]],
        "review_focus": ["zoning and entitlements", "site area", "development density", "servicing", "environmental and title constraints"],
    },
    "other": {
        "primary_measure": "area",
        "views": [_REVIEW["documents"], _COMMERCIAL_RENT_ROLL, _OPERATING_STATEMENT, _COMMERCIAL_LEASES, _REVIEW["reconciliation"], _REVIEW["diligence"]],
        "review_focus": ["income evidence", "occupancy", "contract rollover", "operating costs", "material diligence exceptions"],
    },
}


_REQUIRED_EVIDENCE = {
    "acquisition": ("rent_roll", "operating_statement"),
    "refinance": ("rent_roll", "operating_statement"),
    "debt_placement": ("rent_roll", "operating_statement"),
    "development": ("construction_budget",),
    "lease_transaction": ("lease_terms",),
    "disposition": ("rent_roll", "operating_statement"),
    "workout": ("loan_agreement", "operating_statement", "appraisal"),
    "asset_review": ("rent_roll", "operating_statement"),
}

_TRANSACTION_TABLES: dict[str, tuple[str, ...]] = {
    "refinance": ("debt-terms",),
    "debt_placement": ("debt-terms",),
    "development": (
        "development-budget", "development-programme", "draw-schedule",
        "development-absorption",
    ),
    "lease_transaction": ("lease-proposals",),
    "disposition": ("disposition-bids",),
    "workout": ("debt-terms", "workout-covenants", "workout-remedies"),
    "asset_review": ("asset-performance", "capital-plan"),
}

_ASSET_TABLES: dict[str, tuple[str, ...]] = {
    "multifamily": ("multifamily-unit-mix",),
    "hospitality": ("hospitality-performance",),
    "self_storage": ("storage-performance",),
    "data_center": ("data-centre-capacity",),
}

_REQUIRED_TABLES_FOR_ANALYSIS: dict[str, set[str]] = {
    "development": {"development-budget"},
    "lease_transaction": {"lease-proposals"},
    "workout": {"debt-terms"},
}


def review_schema(asset_class: str | None, deal_type: str) -> dict[str, Any]:
    normalized = asset_class if asset_class in _SCHEMAS else "other"
    schema = deepcopy(_SCHEMAS[normalized])
    if deal_type == "development":
        schema["views"] = [
            deepcopy(_REVIEW["documents"]),
            *(
                native_table_view(table_name)
                for table_name in _TRANSACTION_TABLES["development"]
            ),
            deepcopy(_REVIEW["reconciliation"]),
            deepcopy(_REVIEW["diligence"]),
        ]
        schema["review_focus"] = [
            "development programme", "construction budget", "cost to complete",
            "draw schedule", "zoning and approvals", "leasing or absorption",
        ]
    elif deal_type == "lease_transaction":
        schema["views"] = [
            deepcopy(_REVIEW["documents"]),
            native_table_view("lease-proposals"),
            deepcopy(_COMMERCIAL_LEASES),
            deepcopy(_REVIEW["reconciliation"]),
            deepcopy(_REVIEW["diligence"]),
        ]
        schema["review_focus"] = [
            "term and rent", "concessions", "recoveries", "landlord costs",
            "options and critical rights", "approval conditions",
        ]
    elif deal_type == "workout":
        schema["views"] = [
            deepcopy(_REVIEW["documents"]),
            native_table_view("debt-terms"),
            deepcopy(_OPERATING_STATEMENT),
            native_table_view("workout-covenants"),
            native_table_view("workout-remedies"),
            deepcopy(_REVIEW["reconciliation"]),
            deepcopy(_REVIEW["diligence"]),
        ]
        schema["review_focus"] = [
            "exposure and collateral", "payment and covenant default",
            "borrower capacity", "modification economics", "enforcement recovery",
            "execution and legal risk",
        ]
    else:
        native_views = [
            native_table_view(table_name)
            for table_name in _TRANSACTION_TABLES.get(deal_type, ())
        ]
        asset_views = [
            native_table_view(table_name)
            for table_name in _ASSET_TABLES.get(normalized, ())
        ]
        if native_views or asset_views:
            system_end = {
                "reconciliation", "diligence",
            }
            content = [
                view for view in schema["views"]
                if view["id"] not in system_end
            ]
            tail = [
                view for view in schema["views"]
                if view["id"] in system_end
            ]
            schema["views"] = [*content, *native_views, *asset_views, *tail]
    required_evidence = list(_REQUIRED_EVIDENCE.get(deal_type, ()))
    if normalized == "land" and deal_type != "development":
        required_evidence = ["title", "survey", "environmental", "appraisal"]
    available_tables = {
        view["id"] for view in schema["views"] if view["kind"] == "table"
    }
    evidence_tables = {
        "rent_roll": "rent-roll",
        "operating_statement": "operating-statement",
        "construction_budget": "development-budget",
    }
    required_evidence = [
        kind for kind in required_evidence
        if kind not in evidence_tables or evidence_tables[kind] in available_tables
    ]
    required_tables = _REQUIRED_TABLES_FOR_ANALYSIS.get(deal_type, set())
    for view in schema["views"]:
        if view["kind"] == "table":
            view["required_for_analysis"] = view["id"] in required_tables
    return {
        "asset_class": normalized,
        "deal_type": deal_type,
        "required_evidence": required_evidence,
        **schema,
    }


__all__ = ["review_schema"]
