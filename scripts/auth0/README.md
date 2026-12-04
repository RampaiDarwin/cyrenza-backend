# Cyrenza Auth0 Environment Contract

Cyrenza uses the native Auth0 tenant domain. A custom authentication domain is
not required.

Each environment has its own Auth0 tenant:

- development
- staging
- production

No user, Organization, application credential, connection, or invitation is
shared across environments.

## Development Identity

`development_contract.json` is the non-secret source of truth for the current
development tenant.

- `Cyrenza Development Firm` represents Cyrenza as a firm using its own
  platform for validation.
- `darwin@cyrenza.com` is Darwin's personal Cyrenza work identity and the
  human owner used for the complete login test.
- `mail@cyrenza.com` is Cyrenza's general administrative contact. It is not an
  application user, firm member, or platform operator merely because it
  administers the external Auth0 account.

Auth0 Organizations are invisible identity boundaries for firms using
Cyrenza. They are not additional Cyrenza products, workspaces, or UI sections.

## Required Auth0 Objects

Each tenant contains:

1. The Cyrenza API with Organization-aware access tokens.
2. One regular web application for the Cyrenza workspace.
3. One native application for Cyrenza workforce operators. It is restricted to
   Organization members, uses the approved workforce identity connection, and
   may request only `cyrenza:platform:operate` from the Cyrenza API.
4. One machine-to-machine application for firm identity lifecycle operations.
5. The Post Login Actions in `post_login_mfa_policy.js` and
   `post_login_identity_claims.js`.
6. Approved social or enterprise identity connections.
7. One Auth0 Organization for each Cyrenza customer firm.
8. Before cross-firm operations are enabled outside local development, a
   separate Cyrenza workforce Organization for platform operators.

## Authentication And MFA Ownership

Cyrenza uses one authentication authority per Organization. Enterprise
connections such as Google Workspace, Microsoft Entra ID, Okta, SAML, and OIDC
own primary authentication and MFA for their users. Auth0 brokers that verified
identity into Cyrenza and must not add a duplicate OTP challenge.

The Auth0 tenant-wide MFA policy is `Never`. The Post Login Action in
`post_login_mfa_policy.js` enforces the Organization metadata written during
provisioning:

- `mfa_owner=identity_provider`: do not add an Auth0 MFA challenge.
- `mfa_owner=auth0`: require an enrolled Auth0 factor and allow remembered
  browsers.
- missing or unknown metadata: deny login instead of silently weakening MFA.

The Cyrenza workforce Organization uses `mfa_owner=auth0`. Customer firms using
federated enterprise identity use `mfa_owner=identity_provider`. A firm using an
Auth0-managed database or passwordless connection must use `mfa_owner=auth0`.
OTP is a recovery-compatible factor, not the default experience; WebAuthn or a
platform authenticator is preferred for Auth0-managed MFA.

The development workforce boundary is bootstrapped once with:

```bash
.venv/bin/python scripts/auth0/bootstrap_workforce.py --confirm
```

The command is intentionally restricted to the clean development database and
Darwin's work identity. After it succeeds, set the returned Organization ID as
`AUTH0_PLATFORM_ORG_ID`, grant Darwin the API permission
`cyrenza:platform:operate` in Auth0, and accept the Organization invitation.
Set the workforce native application's client ID as
`AUTH0_PLATFORM_APPLICATION_CLIENT_ID`. It must never equal the customer
workspace application's `AUTH0_APPLICATION_CLIENT_ID`.

The machine-to-machine application has exactly:

- `create:organizations`
- `create:organization_connections`
- `create:organization_discovery_domains`
- `delete:organizations`
- `create:organization_invitations`
- `delete:organization_invitations`
- `delete:organization_members`

It must not have user-read, user-delete, connection-read, log-read, tenant,
branding, role, or token-management permissions.

## Firm Provisioning

`POST /v1/platform/tenants` is reserved for an authenticated Cyrenza platform
operator. It performs one governed transaction:

1. Validate the firm name, unique slug, owner work email, discovery domains,
   plan, logo, and approved Auth0 connection IDs.
2. Create the Auth0 Organization with automatic membership and public signup
   disabled, including its explicit MFA owner.
3. Register each discovery domain as pending and return its Auth0 DNS TXT
   verification instructions. A domain cannot route login until Auth0 verifies
   the DNS record.
4. Create the Cyrenza tenant.
5. Create a pending owner identity.
6. Create the system-managed firm workspace boundary.
7. Send the first owner invitation through Auth0.
8. Persist the corresponding Cyrenza invitation.
9. Append `firm.provisioned` to the security audit ledger.

If invitation or database persistence fails, Cyrenza cancels the provider
invitation and deletes the newly created Auth0 Organization. A compensation
failure is a critical operational alert.

## Member Invitations

An active firm owner or administrator uses:

```text
POST /v1/org/invitations
```

Cyrenza verifies the caller belongs to the firm, rejects existing members and
duplicate active invitations, creates an Auth0 Organization invitation, then
persists the local invitation. The invitation email is sent by Auth0.

The link returns to the workspace application's login route with Auth0's
`invitation` and `organization` values. The application forwards both to
Auth0's authorization endpoint. Cyrenza activates the user only when:

- the Auth0 token belongs to the expected Organization;
- the authenticated email is verified;
- the email exactly matches a live Cyrenza invitation; and
- the Cyrenza firm and identity are active.

Auth0 proves identity and Organization membership. Cyrenza remains
authoritative for owner, administrator, member, Deal, Vault, and workspace
authorization.

## Deprovisioning

`PATCH /v1/org/users/{user_id}/status` suspends or reactivates firm access
without changing the user's Auth0 Organization membership. Suspension is
immediate because every API request resolves the authoritative Cyrenza user
status.

`DELETE /v1/org/users/{user_id}` immediately deactivates the Cyrenza identity
and removes its workspace memberships before contacting Auth0. It then removes
the subject from the customer Organization without deleting the global Auth0
identity.

If Auth0 is unavailable, access remains revoked in Cyrenza and the identity is
marked `provider_removal_pending`. The bounded worker drainer retries the
Organization membership removal and appends an audited completion event.

## Local Authentication

Password login, signup, refresh tokens, invitation acceptance, and development
tokens are hidden whenever Auth0 is active or the environment is not explicitly
local. The passwordless development token additionally requires
`ALLOW_DEV_AUTH=true`. Deployed environments fail startup unless
`AUTH_PROVIDER=auth0`.

## Enterprise SSO

Google, Microsoft Entra ID, Okta, SAML, and OIDC are connections, not separate
Cyrenza authentication systems. A customer connection is configured only after
the customer supplies its verified domains and provider metadata. Its Auth0
connection ID is then included when the firm is provisioned.

Automatic Organization membership remains disabled unless a customer-specific
security review explicitly approves it. Invitations are the default.

## Verification

Configuration-only:

```bash
.venv/bin/python scripts/auth0/verify_environment.py --offline
```

Live read-only verification:

```bash
.venv/bin/python scripts/auth0/verify_environment.py
```

The script never prints credentials or tokens. It verifies JWKS availability
and requires the exact machine-to-machine scope set above.
