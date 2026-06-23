# Cyrenza Backend — repo-level Makefile.
#
# Targets exposed here are the commands a contributor or CI runs to
# produce build artefacts that aren't directly tested by pytest. Each
# target is idempotent and self-contained.
#
# The website-docs target regenerates the three customer-facing
# strategy PDFs (How We Sell Cyrenza, Frontend Implementation Brief,
# Workforce Catalog) directly from the codebase. Run it after any
# change to:
#   - cyrenza/agents/definitions/*.yaml
#   - cyrenza/tools/artifact_synthesis/catalog/*.yaml
#   - cyrenza/tools/artifact_synthesis/template_specs/*.yaml
#
# Usage:
#   make website-docs           # regenerate all three PDFs
#   make website-strategy       # just the strategy doc
#   make website-brief          # just the frontend brief
#   make website-catalog        # just the workforce catalog
#   make agent-produces-derive  # dry-run the produces deriver
#   make agent-produces-write   # write derived produces back to YAMLs

PYTHON ?= python3
SCRIPTS = scripts/website

.PHONY: help website-docs website-strategy website-brief website-catalog \
        agent-produces-derive agent-produces-write \
        agent-produces-curate-dry agent-produces-curate \
        catalog-rename-dry catalog-rename \
        stack-up stack-down stack-logs migrate slice1-app walk \
        ci ci-fast ci-list ci-install-hooks

help:
	@grep -E '^[a-zA-Z_-]+:.*?##' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  %-30s %s\n", $$1, $$2}'

website-docs: website-strategy website-brief website-catalog ## Regenerate all three website strategy PDFs

website-strategy: ## Regenerate How_We_Sell_Cyrenza_Internal_Strategy_v1.1.pdf
	$(PYTHON) $(SCRIPTS)/build_strategy_pdf.py

website-brief: ## Regenerate Cyrenza_Frontend_Implementation_Brief_v1.1.pdf
	$(PYTHON) $(SCRIPTS)/build_frontend_brief.py

website-catalog: ## Regenerate Cyrenza_Workforce_Catalog_v1.1.pdf from agent + artifact YAMLs
	$(PYTHON) $(SCRIPTS)/build_workforce_catalog.py

agent-produces-derive: ## Dry-run the heuristic deriver (used to seed the curation)
	$(PYTHON) $(SCRIPTS)/inject_produces.py

agent-produces-write: ## Apply heuristic-derived produces back to YAMLs (legacy seed path)
	$(PYTHON) $(SCRIPTS)/inject_produces.py --write

agent-produces-curate-dry: ## Dry-run the curated produces map (canonical mapping)
	$(PYTHON) $(SCRIPTS)/curate_produces.py

agent-produces-curate: ## Apply the curated produces map (canonical mapping) to all 160 YAMLs
	$(PYTHON) $(SCRIPTS)/curate_produces.py --write

catalog-rename-dry: ## Dry-run vertical-prefix cleanup on cross-vertical artifact display names
	$(PYTHON) $(SCRIPTS)/rename_cross_vertical_artifacts.py

catalog-rename: ## Strip vertical-prefix display names from cross-vertical artifacts
	$(PYTHON) $(SCRIPTS)/rename_cross_vertical_artifacts.py --write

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

migrate: ## Apply Alembic migrations to DATABASE_URL (deploy-step / Cloud Run Job path)
	$(VENV_PY) -m scripts.migrate

slice1-app: ## Run the app for the Slice-1 walk (cheap boot: skips agent-embedding precompute)
	PRECOMPUTE_AGENT_EMBEDDINGS=false $(VENV_PY) -m uvicorn cyrenza.app:app --port 8000

walk: ## Walk Slice 1 end-to-end (signup->login->credit memo->persist->re-login) vs a running app
	$(VENV_PY) -m scripts.slice1_walk

# ---------------------------------------------------------------------------
# Local CI stopgap — mirrors the PR-tier jobs in .github/workflows/ci.yml.
#   GitHub Actions has never run on this repo (account-level block; the fix is
#   in GitHub billing/verification settings, not code). Until Actions works,
#   these targets enforce the same gates locally.
#   Runbook: docs/runbooks/local_ci.md
# ---------------------------------------------------------------------------
ci: ## Run all PR-tier CI gates locally (lint, unit, replay-smoke, bellwether, gates)
	$(PYTHON) scripts/run_ci.py --full

ci-fast: ## Run the sub-30s pre-push subset (lint + dormant-flag + agent-produces)
	$(PYTHON) scripts/run_ci.py --fast

ci-list: ## Print the local-CI gate table (what runs, what is skipped + why)
	$(PYTHON) scripts/run_ci.py --list

ci-install-hooks: ## Install the git pre-push hook that runs `make ci-fast`
	git config core.hooksPath scripts/githooks
	@echo "pre-push hook installed (core.hooksPath = scripts/githooks)"
