# Cyrenza Backend — repo-level operational targets.

PYTHON ?= python3
.PHONY: help stack-up stack-down stack-logs vault-infra-up vault-infra-down \
        migrate slice1-app walk \
        ci ci-fast ci-list ci-install-hooks

help:
	@grep -E '^[a-zA-Z_-]+:.*?##' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  %-30s %s\n", $$1, $$2}'

# ---------------------------------------------------------------------------
# Phase 2 — Slice 1 (finance credit memo) on real infra
#   Runbook: docs/runbooks/slice1_credit_memo.md
#   1) put a Gemini key WITH quota in .env (GOOGLE_API_KEY=...)
#   2) make stack-up
#   3) make slice1-app        # in one terminal (runs migrations on boot)
#   4) make walk              # in another — walks signup->memo->re-login
# ---------------------------------------------------------------------------
COMPOSE ?= docker compose
VENV_PY ?= .venv/bin/python

stack-up: ## Bring up local infra (Postgres + Redis + Weaviate) in the background
	$(COMPOSE) up -d postgres redis weaviate

stack-down: ## Stop local infra (keeps data volumes)
	$(COMPOSE) stop postgres redis weaviate

stack-logs: ## Tail local infra logs
	$(COMPOSE) logs -f postgres redis weaviate

vault-infra-up: ## Bring up local S3-compatible storage and ClamAV for the secure Vault gate
	$(COMPOSE) up -d minio clamav

vault-infra-down: ## Stop local secure Vault test infrastructure (keeps test volumes)
	$(COMPOSE) stop minio clamav

migrate: ## Apply Alembic migrations to DATABASE_URL (deploy-step / Cloud Run Job path)
	$(VENV_PY) -m scripts.migrate

slice1-app: ## Run local Cyrenza with repository .env precedence
	$(VENV_PY) -m scripts.run_local

walk: ## Walk Slice 1 end-to-end (signup->login->credit memo->persist->re-login) vs a running app
	$(VENV_PY) -m scripts.slice1_walk

# ---------------------------------------------------------------------------
# Local CI stopgap — mirrors the PR-tier jobs in .github/workflows/ci.yml.
#   GitHub Actions has never run on this repo (account-level block; the fix is
#   in GitHub billing/verification settings, not code). Until Actions works,
#   these targets enforce the same gates locally.
#   Runbook: docs/runbooks/local_ci.md
# ---------------------------------------------------------------------------
ci: ## Run all PR-tier CI gates locally (lint, types, security, unit, CRE acceptance)
	$(PYTHON) scripts/run_ci.py --full

ci-fast: ## Run the fast pre-push subset (lint + types + security + contract gates)
	$(PYTHON) scripts/run_ci.py --fast

ci-list: ## Print the local-CI gate table (what runs, what is skipped + why)
	$(PYTHON) scripts/run_ci.py --list

ci-install-hooks: ## Install the git pre-push hook that runs `make ci-fast`
	git config core.hooksPath scripts/githooks
	@echo "pre-push hook installed (core.hooksPath = scripts/githooks)"
