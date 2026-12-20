#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
out="${QA_OUTPUT_DIR:-$PWD/outputs/model-brand-category-20261220}"
mkdir -p "$out"
export QA_OUTPUT_DIR="$out" QA_NODE="$(command -v node)"
if [[ ${1:-} == frontend ]]; then
  node frontend/scripts/sync-manual.mjs --check > "$out/manual.log"
  backend/.venv/bin/python docs/review-sales-20261220/run-tests.py --frontend
  exit
fi
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py backend "$out/${1:-backend}.xml" \
  tests/test_{brands_api,brands_api_permissions,models_api_category,models_api_permissions,models_status_operator,model_review,metadata_api,metadata_sort_order,match_api,match_series_filter,batch_review_confirm,match_bulk_correction,match_search_counts,review_sales}.py > "$out/${1:-backend}.log" 2>&1
