#!/bin/bash
# Only overlay this feature onto the starting sources so concurrent edits don't affect the comparison.
set -eu
out=${QA_OUTPUT_DIR:?}
mkdir -p "$out/candidate"
cp -R "$out/baseline/source" "$out/candidate/"
export QA_OUTPUT_DIR="$out/candidate"
for f in backend/app/api/models_api.py backend/app/services/spec_suggestions.py backend/tests/test_creation_spec_suggestions.py; do
  cp "$f" "$QA_OUTPUT_DIR/source/$f"
done
cd "$QA_OUTPUT_DIR/source"
backend/.venv/bin/python docs/review-sales-20261220/run-tests.py --full > "$QA_OUTPUT_DIR/full.log" 2>&1
