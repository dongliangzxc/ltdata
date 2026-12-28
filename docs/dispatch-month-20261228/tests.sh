#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
out="$PWD/outputs/dispatch-month-20261228"
mkdir -p "$out"
node frontend/scripts/sync-manual.mjs --check > "$out/manual.log"
(
  cd frontend
  for file in src/pages/{Dispatch,DataList,Manual}/*.test.cjs; do
    echo "$file"
    node "$file"
  done
) > "$out/frontend.log" 2>&1
(
  cd frontend
  npx tsc --noEmit > "$out/typecheck.log" 2>&1
)
bash docs/dispatch-month-20261228/build.sh
(
  cd backend
  tmp=$(mktemp -d)
  export DATABASE_URL="sqlite:///$tmp/test.db" ANALYTICS_DATABASE_URL="sqlite:///$tmp/analytics.db"
  .venv/bin/python -m pytest -q tests/test_{dispatch_api,dispatch_coverage_comparison,dispatch_export_api,dispatch_export_permissions,overseas_dispatch,permissions,rawdata_search_export,weekly_periods,jan1_year_weeks}.py > "$out/backend.log" 2>&1
)
