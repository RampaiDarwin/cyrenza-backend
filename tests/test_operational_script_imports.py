"""Operational commands must not drift away from the live application API."""

import importlib
from pathlib import Path

import pytest

OPERATIONAL_MODULES = (
    "scripts.auth0.bootstrap_workforce",
    "scripts.auth0.verify_environment",
    "scripts.backfill_document_entities",
    "scripts.check_no_dormant_flags",
    "scripts.development_doctor",
    "scripts.export_openapi",
    "scripts.evaluate_lender_assignment",
    "scripts.migrate",
    "scripts.migrate_weaviate_native_tenants",
    "scripts.onboard_design_partner",
    "scripts.postgres.bootstrap_roles",
    "scripts.postgres.rebuild_local_development",
    "scripts.postgres.seed_development_identity",
    "scripts.postgres.verify_backup_restore",
    "scripts.preflight_providers",
    "scripts.reconcile_provider_usage",
    "scripts.run_ci",
    "scripts.run_cre_document_quality",
    "scripts.run_local",
    "scripts.scaffolding_sunset",
    "scripts.seed_dev_fe",
    "scripts.slice2_cre_walk",
    "scripts.sync_frontend_contract",
    "scripts.verify_bedrock_synthesis",
    "scripts.verify_customer_data_release",
    "scripts.verify_firm_compounding",
    "scripts.verify_local_assistant_stream",
    "scripts.verify_model_release",
    "scripts.verify_memory_live",
    "scripts.verify_tooluse_stream",
)


@pytest.mark.parametrize("module_name", OPERATIONAL_MODULES)
def test_operational_script_imports_current_runtime(module_name: str) -> None:
    assert importlib.import_module(module_name) is not None


def test_retired_shared_space_walkthroughs_cannot_recreate_the_removed_product() -> None:
    root = Path(__file__).resolve().parents[1]
    for path in ("scripts/cre_acquisition_walk.py", "scripts/seed_product_workspace.py", "scripts/seed_workspace_ui_acceptance.py"):
        assert not (root / path).exists()


def test_operational_scripts_never_force_internal_cre_capability_ids() -> None:
    scripts_root = Path(__file__).resolve().parents[1] / "scripts"
    retired_ids = {
        "cre-credit-memo",
        "cre-investment-memo",
        "cre-rent-roll",
    }
    violations: dict[str, list[str]] = {}
    for path in scripts_root.rglob("*.py"):
        text = path.read_text()
        found = sorted(value for value in retired_ids if value in text)
        if found:
            violations[str(path.relative_to(scripts_root))] = found
    assert not violations, (
        "Operational scripts must call the public Cyrenza Assistant and let "
        f"the backend compose capabilities: {violations}"
    )
