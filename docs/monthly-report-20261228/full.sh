#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
root="$PWD"
out="$root/outputs/monthly-report-20261228"
mode=${1:-current}
mkdir -p "$out/$mode"
work=$(mktemp -d)
export DATABASE_URL="sqlite:///$work/test.db" ANALYTICS_DATABASE_URL="sqlite:///$work/analytics.db" UPLOAD_DIR="$work/uploads" EXPORT_DIR="$work/exports" LLM_ENABLED=false TRANSLATION_ENABLED=false OPENCODE_API_KEY=""
cd backend
if [ "$mode" = baseline ]; then
  if [ ! -e "$out/$mode/backend/app" ]; then
  cp -R "$root/sample_data" "$out/$mode/"
  cp -R "$root/sql" "$out/$mode/"
  rsync -a --exclude=.venv --exclude=__pycache__ --exclude=outputs --exclude=uploads --exclude=exports --exclude=.env --exclude=.pytest_cache --exclude='*.db' ./ "$out/$mode/backend/"
  fi
  cd "$out/$mode/backend"
fi
"$root/backend/.venv/bin/python" -m pytest tests/ -q --tb=short > "$out/$mode/backend.log" 2>&1
