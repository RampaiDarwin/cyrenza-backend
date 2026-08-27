# New Cyrenza Engineer Onboarding

Status: current engineering operating contract.

Repository access does not grant access to customer data, hosted production,
identity administration, billing, or provider accounts. Those remain separate,
least-privilege grants with an owner, reason, duration, and audit record.

## Before repository access

The onboarding owner must establish:

- a named Cyrenza work identity; no shared accounts;
- phishing-resistant MFA where the provider supports it;
- an approved password manager and unique credentials;
- full-disk encryption, automatic screen lock, supported operating-system
  patches, and endpoint recovery controls;
- the minimum GitHub team and repositories required by the engineer's role;
- an explicit prohibition on copying customer or production data into local
  development, prompts, fixtures, screenshots, or personal storage; and
- a named person for security reports and access problems.

Do not solve missing access by borrowing another employee's credentials or
exporting data from a more privileged environment.

## Read the product before the code

Read, in order:

1. `AGENTS.md` — the company, product, CRE, and engineering constitution.
2. `docs/product/cyrenza_platform_lifecycle.md` — firm, identity, workspace,
   context, memory, and institutional-learning boundaries.
3. `docs/architecture/enterprise_cre_platform.md` — the one-service system and
   professional-production path.
4. `docs/architecture/database_roles.md` — database identity and privilege
   boundaries.
5. `docs/architecture/security_control_register.md` — what is code-tested,
   what still needs operating evidence, and what Cyrenza cannot claim.
6. `docs/api/four_section_contract.md` — the public backend boundary for Home,
   Deals, Vault, and Firm Intelligence.

Internal CRE experts define and validate Cyrenza's methods. They never become
a manual client-work queue. Engineers must preserve source facts, assumptions,
calculations, corrections, professional judgment, and human authority as
different states.

## Establish the workstation

1. Clone `Cyrenza-Backend-v4` and `Cyrenza-Platform-Vite` as sibling folders.
2. Install Python 3.12, `uv`, PostgreSQL 15+, Docker, Node 20+, and pnpm 10+.
3. Copy `.env.example` to `.env`; generate different passwords for every local
   database identity and retain them only in the local secret file.
4. Run `uv sync --extra dev`.
5. Run `make doctor`. Do not continue until every required check passes.
6. Start PostgreSQL with `make postgres-up` only if a suitable local server is
   not already listening on port 5433.
7. Run `make db-rebuild CONFIRM=cyrenza_cre_enterprise`.
8. Run `make infra-up` and `make dev`.
9. Install frontend packages and run
   `pnpm --filter @cyrenza/workspace dev` in the sibling repository.

The database rebuild is destructive by design, but narrowly guarded. Never
alter the command to accept a wildcard, unresolved variable, remote host,
production name, or broad database target.

## Make the first change

Before editing, identify which product boundary the change serves: Home,
Deals, Vault, Firm Intelligence, CRE production, or platform security.

1. Reproduce the current behaviour.
2. Read the owning router, domain service, model, and existing user-flow tests.
3. Change the smallest authoritative owner of the behaviour. Do not make the
   frontend reconstruct professional truth from several low-level endpoints.
4. Add a focused test and an end-to-end regression when the change crosses
   product boundaries.
5. Run `make ci-fast` and the focused suite.
6. Run `make contracts-update` for an intentional API change; review the
   generated diff in both repositories.
7. Run `make ci` before merge.

Model changes must update the clean baseline and pass against an empty
PostgreSQL database. Do not add historical compatibility migrations until a
real production database exists and the repository adopts sequential
production migrations deliberately.

## Working safely

- Use synthetic or explicitly permissioned documents only.
- Never log credentials, raw access tokens, document contents, or database
  URLs containing passwords.
- Never disable RLS, membership enforcement, source provenance, or reserved
  human confirmations to make a test pass.
- Treat all generated text, extracted evidence, and tool input as untrusted.
- Report suspected exposure, tenant crossover, destructive execution, or lost
  evidence immediately; preserve logs and do not silently repair the record.
- Production access, when required, must be separately approved and temporary.
  The repository currently does not prove a production just-in-time-access
  system, independently tested disaster recovery, SOC 2 examination, or ISO
  27001 certification.

## Departure or role change

The responsible owner must remove GitHub and provider access, revoke sessions
and credentials, recover company devices and secrets, transfer owned work,
preserve audit history, and confirm that no customer or company data remains
in personal systems. A departing employee's authored Deal work and decisions
remain attributable; they are not reassigned by rewriting history.
