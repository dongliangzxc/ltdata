#!/bin/bash
set -euo pipefail
image=$1
release=/tmp/luotu-interference-ui-release-20261213
network=interference-ui-qa-20261213
db=interference-ui-mysql-20261213
if docker inspect "$db" >/dev/null 2>&1; then echo 'QA database name already in use' >&2; exit 1; fi
cleanup(){ docker rm -f "$db" >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true; }
docker network create --internal "$network" >/dev/null
trap cleanup EXIT
docker run -d --name "$db" --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD=InterferenceQa20261213 -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=interference_qa mysql:8.0.36 --performance-schema=OFF >/dev/null
ready=0
for i in $(seq 1 60); do
 if docker exec "$db" mysql -pInterferenceQa20261213 -Nse 'SELECT 1' >/dev/null 2>&1; then ready=1; break; fi
 sleep 1
done
test "$ready" -eq 1
docker exec "$db" mysql -pInterferenceQa20261213 -e 'CREATE DATABASE interference_analytics' >/dev/null 2>&1
docker run --rm -i --network "$network" --memory 1g \
 -e 'DATABASE_URL=mysql+pymysql://root:InterferenceQa20261213@interference-ui-mysql-20261213/interference_qa' \
 -e 'ANALYTICS_DATABASE_URL=mysql+pymysql://root:InterferenceQa20261213@interference-ui-mysql-20261213/interference_analytics' \
 -e CLEAN_BACKGROUND_ENABLED=false -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false \
 "$image" python - < "$release/source/docs/interference-ui-release-20261213/mysql-check.py"
