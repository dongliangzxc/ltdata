#!/bin/bash
set -eu
failed=0
for name in baseline candidate; do
  dir="$QA_OUTPUT_DIR/$name"
  mkdir -p "$dir/source/sql"
  cp sql/init.sql "$dir/source/sql/"
  backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py "$dir/source/backend" "$dir/recheck.xml" \
    tests/test_brands_api.py::test_brand_backfills_use_trimmed_brand_code \
    tests/test_brands_api.py::test_brand_backfills_exclude_all_hyphen_placeholder_codes \
    tests/test_clean_supplement.py::test_file_and_scope_survive_api_close_and_independent_worker_process \
    tests/test_incremental_clean_task.py::test_killed_append_rolls_back_and_real_worker_retries_persisted_scope \
    > "$dir/recheck.log" 2>&1 || { tail -12 "$dir/recheck.log"; failed=1; }
done
exit "$failed"
