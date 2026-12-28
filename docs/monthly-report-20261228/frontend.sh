#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
out="$PWD/outputs/monthly-report-20261228"
mkdir -p "$out"
node frontend/scripts/sync-manual.mjs --check > "$out/manual.log"
cd frontend
npx tsc --noEmit > "$out/typecheck.log" 2>&1
node node_modules/vite/bin/vite.js build --outDir "$out/frontend-dist" > "$out/build.log" 2>&1
failed=0
for f in $(find src -name '*.test.cjs' | sort); do
  if node "$f"; then echo "PASS_FILE $f"; else echo "FAIL_FILE $f"; failed=1; fi
done > "$out/frontend.log" 2>&1
exit $failed
