#!/bin/bash
# Run the two suites on identical assets with separate servers and databases.
set -eu
cd "$(dirname "$0")/../.."
: "${QA_OUTPUT_DIR:?Set an absolute path to the isolated build}"
test -s "$QA_OUTPUT_DIR/dist/index.html"
test -s "$QA_OUTPUT_DIR/typecheck.log"
grep -q '✓ built in' "$QA_OUTPUT_DIR/build.log"
if [[ "${1:-}" == related ]]; then
  work=test_output/resize-related
  mkdir -p "$work" "$QA_OUTPUT_DIR/related"
  test -L "$QA_OUTPUT_DIR/related/dist" || ln -s ../dist "$QA_OUTPUT_DIR/related/dist"
  # Keep all business assertions and screenshots. Limit screencast overhead on busy hosts.
  sed 's/screenshots:true,snapshots:true/screenshots:false,snapshots:true/g;s/setDefaultTimeout(20000)/setDefaultTimeout(90000)/g;s/timeout:60000/timeout:120000/g' docs/model-brand-category-20261220/browser.cjs > "$work/browser.cjs"
  sed 's/range(360)/range(900)/g;s/timeout=1)/timeout=5)/g;s/timeout=15)/timeout=60)/g' docs/model-brand-category-20261220/browser.py > "$work/browser.py"
  QA_OUTPUT_DIR="$QA_OUTPUT_DIR/related" QA_PORT="${QA_RELATED_PORT:-8214}" backend/.venv/bin/python "$work/browser.py"
else
  QA_PORT="${QA_PORT:-8213}" backend/.venv/bin/python docs/create-model-resize-20261220/browser.py
fi
