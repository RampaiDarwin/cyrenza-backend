#!/usr/bin/env python3
"""Verify the non-secret Auth0 environment contract without changing Auth0."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

import httpx

from cyrenza.auth.auth0_management import REQUIRED_MANAGEMENT_SCOPES
from cyrenza.config import get_settings

_CONNECTION_ID = re.compile(r"^con_[A-Za-z0-9]+$")
_CONTRACT_PATH = Path(__file__).with_name("development_contract.json")


def _development_contract() -> dict:
    return json.loads(_CONTRACT_PATH.read_text())


def _configuration_errors() -> list[str]:
    settings = get_settings()
    contract = _development_contract()
    required = {
        "AUTH0_DOMAIN": settings.auth0_domain,
        "AUTH0_AUDIENCE": settings.auth0_audience,
        "AUTH0_MANAGEMENT_CLIENT_ID": settings.auth0_management_client_id,
        "AUTH0_MANAGEMENT_CLIENT_SECRET": settings.auth0_management_client_secret,
        "AUTH0_APPLICATION_CLIENT_ID": settings.auth0_application_client_id,
        "AUTH0_PLATFORM_APPLICATION_CLIENT_ID":
            settings.auth0_platform_application_client_id,
        "AUTH0_PLATFORM_ORG_ID": settings.auth0_platform_org_id,
        "AUTH0_ORGANIZATION_CONNECTION_IDS":
            settings.auth0_organization_connection_ids,
    }
    errors = [
        f"{name} is not configured"
        for name, value in required.items()
        if not value.strip()
    ]
    connection_ids = [
        value.strip()
        for value in settings.auth0_organization_connection_ids.split(",")
        if value.strip()
    ]
    if len(connection_ids) != len(set(connection_ids)):
        errors.append("AUTH0_ORGANIZATION_CONNECTION_IDS contains duplicates")
    if any(not _CONNECTION_ID.fullmatch(value) for value in connection_ids):
        errors.append("AUTH0_ORGANIZATION_CONNECTION_IDS contains an invalid ID")
    if settings.auth_provider != "auth0":
        errors.append("AUTH_PROVIDER must be auth0")
    expected = {
        "AUTH0_DOMAIN": contract["auth0_tenant_domain"],
        "AUTH0_AUDIENCE": contract["api_audience"],
        "AUTH0_MANAGEMENT_CLIENT_ID": contract[
            "management_application_client_id"
        ],
        "AUTH0_APPLICATION_CLIENT_ID": contract[
            "workspace_application_client_id"
        ],
        "AUTH0_PLATFORM_APPLICATION_CLIENT_ID": contract[
            "workforce_application_client_id"
        ],
    }
    configured = {
        "AUTH0_DOMAIN": settings.auth0_domain,
        "AUTH0_AUDIENCE": settings.auth0_audience,
        "AUTH0_MANAGEMENT_CLIENT_ID": settings.auth0_management_client_id,
        "AUTH0_APPLICATION_CLIENT_ID": settings.auth0_application_client_id,
        "AUTH0_PLATFORM_APPLICATION_CLIENT_ID":
            settings.auth0_platform_application_client_id,
    }
    if settings.environment == "development":
        for name, value in expected.items():
            if configured[name].strip() and configured[name].strip() != value:
                errors.append(f"{name} does not match development_contract.json")
        expected_connections = {
            item["id"] for item in contract["connections"]
        }
        if set(connection_ids) != expected_connections:
            errors.append(
                "AUTH0_ORGANIZATION_CONNECTION_IDS does not match "
                "development_contract.json"
            )
        expected_platform_org = str(
            contract.get("workforce", {}).get("organization_id") or ""
        )
        if settings.auth0_platform_org_id != expected_platform_org:
            errors.append(
                "AUTH0_PLATFORM_ORG_ID does not match development_contract.json"
            )
        expected_platform_client = str(
            contract.get("workforce", {}).get("application_client_id") or ""
        )
        if expected_platform_client != contract["workforce_application_client_id"]:
            errors.append(
                "workforce application client IDs disagree in "
                "development_contract.json"
            )
        if (
            settings.auth0_platform_application_client_id
            == settings.auth0_application_client_id
        ):
            errors.append(
                "workspace and workforce Auth0 applications must be separate"
            )
    return errors


async def _verify_live() -> dict:
    settings = get_settings()
    origin = f"https://{settings.auth0_domain.strip().removeprefix('https://').rstrip('/')}"
    async with httpx.AsyncClient(timeout=10.0) as client:
        jwks_response = await client.get(f"{origin}/.well-known/jwks.json")
        jwks_response.raise_for_status()
        token_response = await client.post(
            f"{origin}/oauth/token",
            json={
                "client_id": settings.auth0_management_client_id,
                "client_secret": settings.auth0_management_client_secret,
                "audience": f"{origin}/api/v2/",
                "grant_type": "client_credentials",
            },
        )
        token_response.raise_for_status()

    payload = token_response.json()
    granted = frozenset(str(payload.get("scope") or "").split())
    missing = sorted(REQUIRED_MANAGEMENT_SCOPES - granted)
    excess = sorted(granted - REQUIRED_MANAGEMENT_SCOPES)
    keys = jwks_response.json().get("keys") or []
    return {
        "jwks_signing_keys": len(keys),
        "management_scope_count": len(granted),
        "missing_management_scopes": missing,
        "excess_management_scopes": excess,
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Validate configuration only; do not contact Auth0.",
    )
    args = parser.parse_args()

    errors = _configuration_errors()
    result: dict = {
        "configuration": "ok" if not errors else "invalid",
        "errors": errors,
    }
    if not errors and not args.offline:
        try:
            live = await _verify_live()
            result["live"] = live
            if (
                live["jwks_signing_keys"] < 1
                or live["missing_management_scopes"]
                or live["excess_management_scopes"]
            ):
                errors.append("Live Auth0 contract does not match Cyrenza")
        except (httpx.HTTPError, ValueError) as exc:
            errors.append(f"Live Auth0 verification failed: {type(exc).__name__}")

    result["status"] = "ok" if not errors else "failed"
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
