#!/bin/bash
set -euo pipefail
api=$1
worker=$2
old_api=$3
old_worker=$4
release=/tmp/luotu-mapping-month-release-20261213
network=mapping-month-qa-20261213
password=TemporaryMappingMonthAuditOnly
cleanup(){ docker logs mapping-month-worker > "$release/mysql-worker.log" 2>&1 || true; docker rm -f mapping-month-worker mapping-month-mysql >/dev/null 2>&1 || true;docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name mapping-month-mysql --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD="$password" -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=mapping_qa mysql:8.0.36 --performance-schema=OFF --sql-mode=STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION >/dev/null
ready=0
for i in $(seq 1 60);do if docker exec mapping-month-mysql mysql -p"$password" -Nse 'SELECT 1' >/dev/null 2>&1;then ready=1;break;fi;sleep 1;done
test "$ready" -eq 1
docker exec mapping-month-mysql mysql -p"$password" -e 'CREATE DATABASE mapping_analytics' >/dev/null 2>&1
common=(--rm --network "$network" --memory 768m -e "DATABASE_URL=mysql+pymysql://root:$password@mapping-month-mysql/mapping_qa" -e "ANALYTICS_DATABASE_URL=mysql+pymysql://root:$password@mapping-month-mysql/mapping_analytics" -e PYTHONPATH=/app -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false -e CLEAN_BACKGROUND_ENABLED=false -v "$release:/qa")
code="$release/checkout/docs/mapping-previous-month-release-20261213"
docker run -i "${common[@]}" "$old_api" python - < "$code/mysql-baseline.py" > "$release/mysql-baseline.json"
docker run "${common[@]}" "$api" python /app/mapping-month-migrate.py
docker run -i "${common[@]}" "$api" python - policy < "$code/mysql-check.py"
docker run -d --name mapping-month-worker --network "$network" --memory 768m -e "DATABASE_URL=mysql+pymysql://root:$password@mapping-month-mysql/mapping_qa" -e "ANALYTICS_DATABASE_URL=mysql+pymysql://root:$password@mapping-month-mysql/mapping_analytics" -e PYTHONPATH=/app -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false -e CLEAN_BACKGROUND_ENABLED=true -v "$release:/qa:ro" "$worker" python /qa/checkout/docs/mapping-previous-month-release-20261213/mysql-worker.py >/dev/null
docker run -i "${common[@]}" "$api" python - worker < "$code/mysql-check.py"
docker stop -t 20 mapping-month-worker >/dev/null
docker logs mapping-month-worker > "$release/mysql-worker.log" 2>&1
# Reuse the original formal schema and matcher on p91 without dropping saved mode values.
for image in "$old_api" "$old_worker";do docker run "${common[@]}" "$image" python -c 'from app.models.database import SessionLocal;from app.models.schemas import ItemUrlMapping;db=SessionLocal();assert db.query(ItemUrlMapping).count()==6;print("PASS old formal image can read all mappings after p91")';done
docker run -i "${common[@]}" "$api" python - reupgrade < "$code/mysql-check.py"
