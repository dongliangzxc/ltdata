#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
out="$PWD/outputs/dispatch-links-20261228"
mkdir -p "$out"
tmp=$(mktemp -d)
(
  cd backend
  export DATABASE_URL="sqlite:///$tmp/test.db" ANALYTICS_DATABASE_URL="sqlite:///$tmp/analytics.db" UPLOAD_DIR="$tmp/uploads" EXPORT_DIR="$tmp/exports"
  .venv/bin/python -m pytest -q tests/test_{dispatch*,overseas_dispatch,permissions,rawdata_search_export,weekly_periods,weekly_upload_selection,jan1_year_weeks}.py
) > "$out/backend.log" 2>&1 &
back=$!
(
  cd frontend
  for file in $(find src -name '*.test.cjs' | sort); do
    echo "$file"
    node "$file" || exit 1
  done
) > "$out/frontend.log" 2>&1 &
front=$!
(cd frontend && npx tsc --noEmit && echo "TypeScript OK") > "$out/typecheck.log" 2>&1 &
types=$!
node frontend/scripts/sync-manual.mjs --check > "$out/manual.log"
cp docs/使用手册.md "$out/"
(cd frontend && node node_modules/vite/bin/vite.js build --outDir "$out/frontend-dist") > "$out/build.log" 2>&1
wait "$back"
wait "$front"
wait "$types"
