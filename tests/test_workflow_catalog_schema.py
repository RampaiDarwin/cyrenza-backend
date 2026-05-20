"""Phase G1 — workflow catalog schema tests.

Two layers of coverage:

1. **Pydantic round-trip.** Every shipped catalog YAML under
   ``cyrenza/agents/catalog`` must parse through ``WorkflowSpec``
   with a valid ``CatalogBlock``. Catches accidental schema drift
   the moment a YAML is added/edited.

2. **Back-compat for existing user-saved workflows.** Specs that
   predate G1 (no ``procedure`` field, no ``catalog`` field) must
   still validate. Critical because the JSONB column holds rows
   written before this migration; defaulting both fields preserves
   round-trip on every existing row.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cyrenza.models import CatalogBlock, CatalogRequiredInput, WorkflowSpec
from cyrenza.workflows.catalog_loader import (
    CATALOG_ROOT,
    _iter_catalog_yamls,
    _load_yaml_into_spec,
    _spec_hash,
)


class TestCatalogBlockSchema:
    """Direct CatalogBlock validation — basics + the strict enums."""

    def test_minimal_valid_catalog_block(self):
        cb = CatalogBlock(
            vertical="legal",
            practice_area="capital_markets",
            deliverable_type="markup_document",
            description="Test description",
        )
        assert cb.vertical == "legal"
        assert cb.estimated_duration_seconds == 180  # default

    def test_invalid_vertical_rejected(self):
        with pytest.raises(Exception):
            CatalogBlock(
                vertical="not_a_real_vertical",
                practice_area="m_and_a",
                deliverable_type="memo",
                description="x",
            )

    def test_invalid_deliverable_type_rejected(self):
        with pytest.raises(Exception):
            CatalogBlock(
                vertical="legal",
                practice_area="m_and_a",
                deliverable_type="weird-format",
                description="x",
            )

    def test_practice_area_must_be_lower_snake(self):
        with pytest.raises(Exception):
            CatalogBlock(
                vertical="legal",
                practice_area="Capital Markets",  # space, capitals
                deliverable_type="memo",
                description="x",
            )

    def test_required_input_id_format_enforced(self):
        with pytest.raises(Exception):
            CatalogRequiredInput(
                id="123-bad",  # starts with digit
                label="x",
                type="vault_file",
            )

    def test_required_input_type_constrained(self):
        with pytest.raises(Exception):
            CatalogRequiredInput(
                id="x",
                label="x",
                type="not_a_supported_type",
            )


class TestWorkflowSpecBackCompat:
    """Catalog fields default to None / empty so user-saved specs
    written before G1 round-trip unchanged."""

    def test_legacy_user_spec_no_catalog_no_procedure(self):
        legacy_dict = {
            "intent": "review this contract",
            "agent_id": "contract-review",
            "house_rules": "be thorough",
        }
        spec = WorkflowSpec.model_validate(legacy_dict)
        assert spec.catalog is None
        assert spec.procedure == ""
        assert spec.agent_id == "contract-review"

    def test_legacy_spec_round_trips_to_dict_and_back(self):
        original = {
            "intent": "x",
            "agent_id": "y",
            "golden_examples": [{"input": "in", "output": "out"}],
        }
        spec = WorkflowSpec.model_validate(original)
        dumped = spec.model_dump(mode="json")
        rehydrated = WorkflowSpec.model_validate(dumped)
        assert rehydrated.golden_examples[0].input == "in"
        assert rehydrated.catalog is None


class TestShippedCatalogYAMLs:
    """Every YAML under cyrenza/agents/catalog must parse cleanly.
    This is the CI gate the roadmap calls out — failures here mean
    the FE catalog endpoint would either drop the workflow or
    return malformed data."""

    def test_catalog_root_exists(self):
        assert CATALOG_ROOT.exists(), (
            f"Catalog root missing: {CATALOG_ROOT}. Phase G workflows "
            "must live under cyrenza/agents/catalog/<vertical>/<practice_area>/"
        )

    def test_at_least_one_catalog_yaml_shipped(self):
        yamls = list(_iter_catalog_yamls())
        assert len(yamls) >= 1, (
            "Phase G1 requires at least one shipped catalog YAML so the "
            "loader path is exercised end-to-end on every CI run."
        )

    def test_every_catalog_yaml_loads_cleanly(self):
        yamls = list(_iter_catalog_yamls())
        for path in yamls:
            workflow_id, name, spec = _load_yaml_into_spec(path)
            assert workflow_id, f"{path}: missing workflow_id"
            assert name, f"{path}: missing name"
            assert spec.catalog is not None, (
                f"{path}: every catalog YAML must declare a catalog block"
            )
            assert spec.agent_id, f"{path}: spec must pin an agent_id"

    def test_workflow_ids_are_unique_across_catalog(self):
        ids: dict[str, Path] = {}
        for path in _iter_catalog_yamls():
            wid, _name, _spec = _load_yaml_into_spec(path)
            assert wid not in ids, (
                f"Duplicate workflow_id {wid!r}: "
                f"{ids.get(wid)} and {path}"
            )
            ids[wid] = path

    def test_catalog_yaml_filesystem_path_matches_metadata(self):
        """Every catalog YAML lives at ``catalog/<vertical>/<practice_area>/*.yaml``.
        The filesystem path must match the catalog block's vertical and
        practice_area so the directory layout stays browsable."""
        for path in _iter_catalog_yamls():
            _wid, _name, spec = _load_yaml_into_spec(path)
            relative = path.relative_to(CATALOG_ROOT)
            parts = relative.parts
            # Expect vertical/practice_area/<filename>.yaml
            assert len(parts) >= 3, (
                f"{path}: catalog YAMLs must live under "
                f"<vertical>/<practice_area>/<file>.yaml"
            )
            disk_vertical, disk_practice = parts[0], parts[1]
            assert spec.catalog.vertical == disk_vertical, (
                f"{path}: catalog.vertical={spec.catalog.vertical!r} "
                f"but lives under {disk_vertical!r}/"
            )
            assert spec.catalog.practice_area == disk_practice, (
                f"{path}: catalog.practice_area={spec.catalog.practice_area!r} "
                f"but lives under {disk_vertical}/{disk_practice}/"
            )


class TestSpecHash:
    """Spec hash is the upsert path's idempotency hinge — must be
    deterministic across processes and stable across logically-equal
    specs."""

    def test_identical_specs_hash_same(self):
        a = WorkflowSpec(intent="x", agent_id="y")
        b = WorkflowSpec(intent="x", agent_id="y")
        assert _spec_hash(a) == _spec_hash(b)

    def test_different_specs_hash_different(self):
        a = WorkflowSpec(intent="x", agent_id="y")
        b = WorkflowSpec(intent="x", agent_id="z")
        assert _spec_hash(a) != _spec_hash(b)

    def test_hash_stable_across_field_order(self):
        # Two equivalent dicts written in different field order must hash same
        a = WorkflowSpec.model_validate({"intent": "x", "agent_id": "y"})
        b = WorkflowSpec.model_validate({"agent_id": "y", "intent": "x"})
        assert _spec_hash(a) == _spec_hash(b)
