#!/bin/bash
set -euo pipefail
image=$1
release=/tmp/luotu-clean-multi-search-release-20261213
network=multi-search-qa-20261213
cleanup(){ docker rm -f multi-search-mysql >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name multi-search-mysql --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD=MultiSearchQa20261213 -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=multi_search mysql:8.0.36 --performance-schema=OFF >/dev/null
ready=0
for i in $(seq 1 60); do
  if docker exec multi-search-mysql mysql -pMultiSearchQa20261213 -Nse 'SELECT 1' >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
test "$ready" -eq 1
docker exec multi-search-mysql mysql -pMultiSearchQa20261213 -e 'CREATE DATABASE multi_search_analytics' >/dev/null 2>&1
docker run --rm -i --network "$network" --memory 1g \
  -e 'DATABASE_URL=mysql+pymysql://root:MultiSearchQa20261213@multi-search-mysql/multi_search' \
  -e 'ANALYTICS_DATABASE_URL=mysql+pymysql://root:MultiSearchQa20261213@multi-search-mysql/multi_search_analytics' \
  -e CLEAN_BACKGROUND_ENABLED=false -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false \
  "$image" python - < "$release/mysql-check.py"
