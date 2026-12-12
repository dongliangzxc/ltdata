#!/bin/bash
set -euo pipefail
image=$1
release=/tmp/luotu-dispute-review-release-20261213
network=dispute-review-qa-20261213
cleanup(){ docker rm -f dispute-review-mysql >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name dispute-review-mysql --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD=TemporaryDisputeAuditOnly -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=dispute_review mysql:8.0.36 --performance-schema=OFF >/dev/null
ready=0
for i in $(seq 1 60); do if docker exec dispute-review-mysql mysql -pTemporaryDisputeAuditOnly -Nse 'SELECT 1' >/dev/null 2>&1; then ready=1; break; fi; sleep 1; done
test "$ready" -eq 1
docker run --rm -i --network "$network" --memory 1g -e DATABASE_URL='mysql+pymysql://root:TemporaryDisputeAuditOnly@dispute-review-mysql/dispute_review' -e ANALYTICS_DATABASE_URL='mysql+pymysql://root:TemporaryDisputeAuditOnly@dispute-review-mysql/dispute_review' -e CLEAN_BACKGROUND_ENABLED=false -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false "$image" python - < "$release/mysql-check.py"
