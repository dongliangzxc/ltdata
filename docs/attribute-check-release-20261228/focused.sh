#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
: "${O:?release evidence folder required}"
backend/.venv/bin/python docs/attribute-check-20261228/run-tests.py --disable-warnings \
  tests/test_{attribute_checks,dispute_review,match_api,match_search_counts,match_transfer,matcher,matcher_url_batches,historical_matcher,mapping_month_versions,mapping_previous_month,url_mapping_enablement,batch_review_confirm,publisher_batches,published_rerun,clean_detail_reasons,exporter,model_review,ignore,auth_api}.py \
  tests/test_clean_task_queue.py::test_strict_audit_failure_keeps_snapshot_and_can_retry_automatic_attributes \
  tests/test_incremental_clean_task.py::test_failure_rolls_back_all_new_outputs_and_retry_keeps_original_scope \
  tests/test_clean_supplement.py::test_price_failure_is_visible_atomic_and_retry_preserves_old_manual_and_published_data \
  tests/test_clean_supplement.py::test_synchronous_price_failure_does_not_report_success_or_commit_upload \
  tests/test_url_matching.py::test_s0_url_match --junitxml="$O/focused.xml" > "$O/focused.log" 2>&1
