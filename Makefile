# Cyrenza backend engineering entry points.

UV ?= uv
COMPOSE ?= docker compose
FRONTEND ?= ../Cyrenza-Platform-Vite
CONFIRM ?=

.PHONY: help doctor doctor-backend infra-up infra-down infra-logs postgres-up postgres-down \
	db-rebuild migrate dev contracts-check contracts-update test ci ci-fast \
	ci-list ci-install-hooks

help: ## Show the supported local engineering commands
	@grep -E '^[a-zA-Z_-]+:.*?##' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'

doctor: ## Verify the local toolchain, database identities, baseline, and frontend contract
	$(UV) run python -m scripts.development_doctor --frontend $(FRONTEND)

doctor-backend: ## Verify the backend workstation without the sibling frontend
	$(UV) run --locked python -m scripts.development_doctor --backend-only

infra-up: ## Start Redis, Weaviate, MinIO, and ClamAV (not PostgreSQL)
	$(COMPOSE) up -d redis weaviate minio clamav

infra-down: ## Stop the non-database local infrastructure without deleting volumes
	$(COMPOSE) stop redis weaviate minio clamav

infra-logs: ## Follow logs for the non-database local infrastructure
	$(COMPOSE) logs -f redis weaviate minio clamav

postgres-up: ## Start the optional containerized local PostgreSQL administrator on port 5433
	$(COMPOSE) up -d postgres

postgres-down: ## Stop optional containerized local PostgreSQL without deleting its volume
	$(COMPOSE) stop postgres

db-rebuild: ## Rebuild only cyrenza_cre_enterprise; requires CONFIRM=cyrenza_cre_enterprise
	$(UV) run python -m scripts.postgres.rebuild_local_development \
		--confirm "$(CONFIRM)" --seed-development-identity

migrate: ## Apply the clean Alembic baseline or subsequent migrations with the migration role
	$(UV) run python -m scripts.migrate

dev: ## Run the one local FastAPI process using the repository .env
	$(UV) run python -m scripts.run_local

contracts-check: ## Verify the reviewed backend contract and synchronized workspace types
	$(UV) run python -m scripts.sync_frontend_contract --frontend $(FRONTEND)

contracts-update: ## Review, lock, copy, regenerate, and validate the backend/frontend API contract
	$(UV) run python -m scripts.sync_frontend_contract --frontend $(FRONTEND) --update

test: ## Run the isolated backend unit suite; real infrastructure requires explicit CI gates
	$(UV) run --locked --extra dev pytest tests/ -m "not integration and not chaos and not real_db and not real_redis and not real_weaviate and not vault_infra and not e2e"

ci: ## Run all local PR-tier gates
	$(UV) run python scripts/run_ci.py --full

ci-fast: ## Run the fast pre-push gates
	$(UV) run python scripts/run_ci.py --fast

ci-list: ## List every local CI gate and its infrastructure requirements
	$(UV) run python scripts/run_ci.py --list

ci-install-hooks: ## Install the repository pre-push hook
	git config core.hooksPath scripts/githooks
	@echo "pre-push hook installed (core.hooksPath = scripts/githooks)"
