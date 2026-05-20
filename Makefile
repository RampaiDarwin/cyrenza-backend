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
        catalog-rename-dry catalog-rename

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
