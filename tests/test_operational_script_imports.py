"""Operational commands must not drift away from the live application API."""

import importlib

import pytest

OPERATIONAL_MODULES = (
    "scripts.audit_agent_differentiation",
    "scripts.auth0.bootstrap_workforce",
    "scripts.auth0.verify_environment",
    "scripts.backfill_document_entities",
    "scripts.check_no_dormant_flags",
    "scripts.cre_acquisition_walk",
    "scripts.export_openapi",
    "scripts.migrate",
    "scripts.migrate_weaviate_native_tenants",
    "scripts.onboard_design_partner",
    "scripts.postgres.bootstrap_roles",
    "scripts.postgres.seed_development_identity",
    "scripts.preflight_providers",
    "scripts.run_ci",
    "scripts.run_cre_document_quality",
    "scripts.run_local",
    "scripts.scaffolding_sunset",
    "scripts.seed_dev_fe",
    "scripts.slice2_cre_walk",
    "scripts.verify_bedrock_synthesis",
    "scripts.verify_firm_compounding",
    "scripts.verify_memory_live",
    "scripts.verify_tooluse_stream",
)


@pytest.mark.parametrize("module_name", OPERATIONAL_MODULES)
def test_operational_script_imports_current_runtime(module_name: str) -> None:
    assert importlib.import_module(module_name) is not None
