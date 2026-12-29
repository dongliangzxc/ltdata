#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
out="${QA_OUTPUT_DIR:-$PWD/outputs/history-placeholder-20261229}"
mkdir -p "$out"
suite=(tests/test_{historical_import,historical_matcher,legacy_historical_metadata,repair_power_bank,fix_power_bank_cross_category,mapping_previous_month,matcher,matcher_url_batches,url_matching,match_transfer,match_api,clean_api,models_api_category}.py)
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py backend "$out/$1.xml" "${suite[@]}" > "$out/$1.log" 2>&1
