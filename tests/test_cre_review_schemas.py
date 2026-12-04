"""Static integrity checks for CRE Deal Room schemas."""
from __future__ import annotations

import pytest

from cyrenza.cre.native_review_tables import native_table_definition
from cyrenza.cre.review_schemas import review_schema
from cyrenza.models import (
    LeaseRecordRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
)


@pytest.mark.parametrize(
    "asset_class",
    [
        "office", "retail", "industrial", "logistics", "multifamily",
        "hospitality", "self_storage", "data_center", "mixed_use", "land",
        "other",
    ],
)
def test_every_asset_class_review_column_maps_to_persisted_cre_data(asset_class) -> None:
    models = {
        "rent-roll": RentRollEntryRow,
        "operating-statement": OperatingStatementLineRow,
        "leases": LeaseRecordRow,
    }
    schema = review_schema(asset_class, "acquisition")
    assert schema["asset_class"] == asset_class
    assert schema["review_focus"]
    for view in schema["views"]:
        if view["kind"] != "table":
            continue
        if view["id"] in models:
            model_columns = {
                column.name for column in models[view["id"]].__table__.columns
            }
            assert {column["key"] for column in view["columns"]} <= model_columns
        else:
            definition = native_table_definition(view["id"])
            assert {
                column["key"] for column in view["columns"]
                if column["key"] != "review_status"
            } == {column["key"] for column in definition["columns"]}


def test_review_schema_is_copied_before_returning() -> None:
    first = review_schema("office", "acquisition")
    first["views"][0]["label"] = "Changed"
    second = review_schema("office", "acquisition")
    assert second["views"][0]["label"] == "Sources"


def test_development_review_uses_native_project_tables() -> None:
    schema = review_schema("office", "development")
    assert [view["id"] for view in schema["views"]] == [
        "documents", "development-budget", "development-programme",
        "draw-schedule", "development-absorption", "reconciliation", "diligence",
    ]
    assert schema["required_evidence"] == ["construction_budget"]
    assert "cost to complete" in schema["review_focus"]


def test_land_acquisition_requires_physical_and_legal_evidence() -> None:
    schema = review_schema("land", "acquisition")
    assert schema["required_evidence"] == [
        "title", "survey", "environmental", "appraisal",
    ]
