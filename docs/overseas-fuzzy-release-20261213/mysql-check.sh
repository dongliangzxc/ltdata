#!/bin/bash
set -euo pipefail
image=$1
scripts=$2
network=overseas-fuzzy-qa-20261213
cleanup(){ docker rm -f overseas-fuzzy-mysql >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name overseas-fuzzy-mysql --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD=TemporaryFuzzyAuditOnly -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=fuzzy mysql:8.0.36 --performance-schema=OFF >/dev/null
ready=0
for i in $(seq 1 60); do if docker exec overseas-fuzzy-mysql mysql -pTemporaryFuzzyAuditOnly -Nse 'SELECT 1' >/dev/null 2>&1; then ready=1; break; fi; sleep 1; done
test "$ready" -eq 1
docker exec overseas-fuzzy-mysql mysql -pTemporaryFuzzyAuditOnly -e 'CREATE DATABASE fuzzy_analytics CHARACTER SET utf8mb4;'
docker run --rm -i --network "$network" --memory 1g -e DATABASE_URL='mysql+pymysql://root:TemporaryFuzzyAuditOnly@overseas-fuzzy-mysql/fuzzy' -e ANALYTICS_DATABASE_URL='mysql+pymysql://root:TemporaryFuzzyAuditOnly@overseas-fuzzy-mysql/fuzzy_analytics' -e UPLOAD_DIR=/tmp/overseas-fuzzy-uploads -e EXPORT_DIR=/tmp/overseas-fuzzy-exports -e SECRET_KEY=local-fuzzy-audit-only -e CLEAN_BACKGROUND_ENABLED=false -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false "$image" python - < "$scripts/mysql-check.py"
