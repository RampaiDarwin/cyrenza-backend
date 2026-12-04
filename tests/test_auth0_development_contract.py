"""The checked-in Auth0 development contract is non-secret and unambiguous."""

import json
from pathlib import Path

CONTRACT = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "auth0"
    / "development_contract.json"
)


def test_development_contract_separates_contact_and_human_identity() -> None:
    contract = json.loads(CONTRACT.read_text())
    identity = contract["identity_validation"]

    assert identity["human_owner_email"] == "darwin@cyrenza.com"
    assert identity["administrative_contact_email"] == "mail@cyrenza.com"
    assert identity["administrative_contact_is_application_user"] is False


def test_development_contract_contains_no_secret_material() -> None:
    content = CONTRACT.read_text().lower()
    for forbidden in ("client_secret", "access_token", "refresh_token", "password"):
        assert forbidden not in content


def test_development_management_scope_set_is_exact() -> None:
    from cyrenza.auth.auth0_management import REQUIRED_MANAGEMENT_SCOPES

    contract = json.loads(CONTRACT.read_text())
    assert set(contract["management_scopes"]) == REQUIRED_MANAGEMENT_SCOPES


def test_development_contract_separates_firm_and_workforce() -> None:
    contract = json.loads(CONTRACT.read_text())

    assert contract["firm"]["organization_id"] != (
        contract["workforce"]["organization_id"]
    )
    assert contract["workforce"]["operator_email"] == "darwin@cyrenza.com"
    assert contract["workforce"]["required_permission"] == (
        "cyrenza:platform:operate"
    )
    assert contract["workforce_application_client_id"] != (
        contract["workspace_application_client_id"]
    )
    assert contract["workforce"]["application_client_id"] == (
        contract["workforce_application_client_id"]
    )
    assert contract["workforce"]["identity_connection"] == "google-oauth2"
    assert contract["firm"]["mfa_owner"] == "identity_provider"
    assert contract["workforce"]["mfa_owner"] == "auth0"


def test_development_contract_does_not_force_duplicate_mfa() -> None:
    contract = json.loads(CONTRACT.read_text())
    mfa = contract["mfa"]

    assert mfa["tenant_policy"] == "never"
    assert mfa["organization_policy_action"] == "post_login_mfa_policy.js"
    assert "webauthn-platform" in mfa["auth0_managed_factors"]


def test_mfa_action_fails_closed_and_supports_both_owners() -> None:
    action = CONTRACT.with_name("post_login_mfa_policy.js").read_text()

    assert 'mfaOwner === "identity_provider"' in action
    assert 'api.multifactor.enable("none")' in action
    assert 'mfaOwner === "auth0"' in action
    assert 'api.multifactor.enable("any"' in action
    assert "api.access.deny" in action
