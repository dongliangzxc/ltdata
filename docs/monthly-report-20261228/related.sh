#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
out="$PWD/outputs/monthly-report-20261228"
cd backend
tmp=$(mktemp -d)
export DATABASE_URL="sqlite:///$tmp/main.db" ANALYTICS_DATABASE_URL="sqlite:///$tmp/a.db" UPLOAD_DIR="$tmp/uploads" EXPORT_DIR="$tmp/exports" LLM_ENABLED=false TRANSLATION_ENABLED=false OPENCODE_API_KEY=""
.venv/bin/python -m pytest tests/test_monthly_reports.py -q --tb=short > "$out/unit.log" 2>&1
.venv/bin/python -m pytest tests/test_{analytics_api,workbench_api,publish_permissions,published_rerun,publisher,publisher_batches,permissions,exporter_spec_aliases,export_api,export_history,weekly_periods}.py -q --tb=short > "$out/related.log" 2>&1
