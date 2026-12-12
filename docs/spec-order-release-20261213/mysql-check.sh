#!/bin/bash
set -euo pipefail
image=$1
release=/tmp/luotu-spec-order-release-20261213
network=spec-order-qa-20261213
cleanup(){ docker rm -f spec-order-mysql >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name spec-order-mysql --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD=TemporarySpecOrderAuditOnly -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=spec_order mysql:8.0.36 --performance-schema=OFF >/dev/null
ready=0
for i in $(seq 1 60); do if docker exec spec-order-mysql mysql -pTemporarySpecOrderAuditOnly -Nse "SELECT 1" >/dev/null 2>&1; then ready=1; break; fi; sleep 1; done
test "$ready" -eq 1
docker run --rm -i --network "$network" --memory 1g -e DATABASE_URL='mysql+pymysql://root:TemporarySpecOrderAuditOnly@spec-order-mysql/spec_order' -e ANALYTICS_DATABASE_URL='mysql+pymysql://root:TemporarySpecOrderAuditOnly@spec-order-mysql/spec_order' -e CLEAN_BACKGROUND_ENABLED=false -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false "$image" python - < "$release/mysql-check.py"
