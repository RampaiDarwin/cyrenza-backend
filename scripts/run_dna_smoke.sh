#!/usr/bin/env bash
# Run the DNA A/B smoke against a local Ollama model, from anywhere.
# Sets the repo dir + the local-inference env vars so you don't have to.
#
#   bash /Users/tumelorampai/Cyrenza-Backend-v4/scripts/run_dna_smoke.sh
#   SMOKE_TYPE=form_10k bash .../scripts/run_dna_smoke.sh
#
# Override the model/endpoint by exporting them before the call, e.g.
#   LOCAL_MODEL=qwen2.5:14b bash .../scripts/run_dna_smoke.sh
set -euo pipefail
cd "$(dirname "$0")/.."  # repo root, regardless of where you invoke from
export OPENAI_BASE_URL="${OPENAI_BASE_URL:-http://localhost:11434/v1}"
export LOCAL_MODEL="${LOCAL_MODEL:-qwen2.5}"
echo "repo:        $(pwd)"
echo "OPENAI_BASE_URL=$OPENAI_BASE_URL  LOCAL_MODEL=$LOCAL_MODEL"
exec .venv/bin/python scripts/dna_smoke.py "$@"
