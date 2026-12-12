#!/bin/bash
set -euo pipefail
image=$1
old=$2
release=/tmp/luotu-exchange-rates-release-20261213
network=exchange-rate-qa-20261213
cleanup(){ docker rm -f exchange-rate-mysql >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name exchange-rate-mysql --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD=ExchangeQaOnly20261213 -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=exchange_rate mysql:8.0.36 --performance-schema=OFF >/dev/null
ready=0
for i in $(seq 1 60); do if docker exec exchange-rate-mysql mysql -pExchangeQaOnly20261213 -Nse 'SELECT 1' >/dev/null 2>&1; then ready=1; break; fi; sleep 1; done
test "$ready" -eq 1
export_image_env=(--network "$network" --memory 1g -e 'DATABASE_URL=mysql+pymysql://root:ExchangeQaOnly20261213@exchange-rate-mysql/exchange_rate' -e 'ANALYTICS_DATABASE_URL=mysql+pymysql://root:ExchangeQaOnly20261213@exchange-rate-mysql/exchange_rate' -e CLEAN_BACKGROUND_ENABLED=false -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false)
docker run --rm -i "${export_image_env[@]}" "$image" python - < "$release/mysql-check.py"
docker run --rm -i "${export_image_env[@]}" "$old" python - <<'PY'
from app.core.config import settings
from app.models.database import SessionLocal
from app.models.schemas import RawDataRecord,ExchangeRate,MetadataSpec
from app.services.currency_service import build_rate_map
assert '@exchange-rate-mysql/' in settings.DATABASE_URL
with SessionLocal() as db:
 raw=db.query(RawDataRecord).one();assert raw.price==10 and raw.sales_amount==100
 assert db.query(ExchangeRate).filter_by(country_code='DE').one().rate_to_cny==5
 assert build_rate_map(db)['DE']['rate_to_cny']==5
 assert db.query(MetadataSpec).count()==0
print('Previous production image reads original values with p89 present; rollback is additive-compatible')
PY
