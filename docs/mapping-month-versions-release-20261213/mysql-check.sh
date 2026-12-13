#!/bin/bash
set -euo pipefail
api=$1;worker=$2;old_api=$3
release=/tmp/luotu-mapping-versions-release-20261213
code="$release/checkout/docs/mapping-month-versions-release-20261213"
network=mapping-versions-qa-20261213
password=TemporaryMappingVersionAuditOnly
cleanup(){ docker logs mapping-versions-worker > "$release/mysql-worker.log" 2>&1 || true;docker rm -f mapping-versions-worker mapping-versions-mysql >/dev/null 2>&1 || true;docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name mapping-versions-mysql --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD="$password" -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=mapping_qa mysql:8.0.36 --performance-schema=OFF --sql-mode=STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION >/dev/null
ready=0
for i in $(seq 1 60);do if docker exec mapping-versions-mysql mysql -p"$password" -Nse 'SELECT 1' >/dev/null 2>&1;then ready=1;break;fi;sleep 1;done
test "$ready" -eq 1
docker exec mapping-versions-mysql mysql -p"$password" -e 'CREATE DATABASE mapping_analytics;CREATE DATABASE mapping_single' >/dev/null 2>&1
common=(--rm --network "$network" --memory 768m -e "DATABASE_URL=mysql+pymysql://root:$password@mapping-versions-mysql/mapping_qa" -e "ANALYTICS_DATABASE_URL=mysql+pymysql://root:$password@mapping-versions-mysql/mapping_analytics" -e PYTHONPATH=/app -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false -e CLEAN_BACKGROUND_ENABLED=false -v "$release:/qa")
docker run -i "${common[@]}" "$old_api" python - < "$code/mysql-baseline.py" > "$release/mysql-baseline.json"
docker run "${common[@]}" "$api" python /app/mapping-versions-migrate.py
docker run -i "${common[@]}" "$api" python - policy < "$code/mysql-check.py"
docker run -d --name mapping-versions-worker "${common[@]:1}" -e CLEAN_BACKGROUND_ENABLED=true "$worker" python /qa/checkout/docs/mapping-month-versions-release-20261213/mysql-worker.py >/dev/null
docker run -i "${common[@]}" "$api" python - worker < "$code/mysql-check.py"
docker stop -t 20 mapping-versions-worker >/dev/null
docker run -i "${common[@]}" -e "DATABASE_URL=mysql+pymysql://root:$password@mapping-versions-mysql/mapping_single" "$old_api" python - < "$code/mysql-baseline.py" > "$release/mysql-single-baseline.json"
docker run "${common[@]}" -e "DATABASE_URL=mysql+pymysql://root:$password@mapping-versions-mysql/mapping_single" "$api" python /app/mapping-versions-migrate.py
docker run -i "${common[@]}" -e "DATABASE_URL=mysql+pymysql://root:$password@mapping-versions-mysql/mapping_single" "$api" python - reupgrade < "$code/mysql-check.py"
