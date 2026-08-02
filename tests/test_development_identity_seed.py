"""Safety constraints for the local development identity seed."""

from pathlib import Path


SOURCE = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "postgres"
    / "seed_development_identity.py"
).read_text()


def test_seed_targets_only_the_clean_development_database() -> None:
    assert '_ALLOWED_DATABASE = "cyrenza_cre_enterprise"' in SOURCE
    assert "Refusing to seed any database except" in SOURCE


def test_seed_uses_darwin_contract_and_invitation_activation() -> None:
    assert 'human_owner_email' in SOURCE
    assert 'status="pending"' in SOURCE
    assert 'identity_provider="auth0"' in SOURCE
    assert 'role="owner"' in SOURCE
