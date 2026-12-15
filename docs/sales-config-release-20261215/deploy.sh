#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-sales-config-release-20261215
source="$release/source"
cd /root/luotu/ltdata
read_meta(){ python3 -c "import json;print(json.load(open('$release/release-meta.json'))['$1'])"; }
revision=$(read_meta revision)
test "$(git rev-parse HEAD)" = "$(read_meta base_revision)"
test -z "$(git diff HEAD --name-only)"
for pair in 'api ltdata-backend-1' 'worker ltdata-clean-worker-1' 'frontend ltdata-frontend-1'; do
 read -r service container <<< "$pair"
 test "$(docker inspect "$container" --format '{{.Image}}')" = "$(read_meta base_$service)"
done
python3 "$source/docs/sales-config-release-20261215/verify-package.py" "$release"
python3 "$source/docs/sales-config-release-20261215/verify-config.py" > "$release/config-before.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/sales-config-release-20261215/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);s=json.loads((p/'data-before-switch.json').read_text());assert s['revision']==json.loads((p/'release-meta.json').read_text())['database_revision'];assert s['runtime_hashes']==json.loads((p/'api-baseline-manifest.json').read_text())
for name,ids in s['active_ids'].items():
 # Legacy flags predate the current containers by weeks, not live worker jobs.
 allowed={'DispatchRedispatchJob':[40],'DispatchBatch':[688,708,741]}.get(name,[])
 assert ids==allowed,(name,ids)
PY
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
git merge --ff-only "$revision"
short=${revision:0:7}
docker tag "$(read_meta base_api)" ltdata-backend:before-sales-config-20261215
docker tag "$(read_meta base_worker)" ltdata-worker:before-sales-config-20261215
docker tag "$(read_meta base_frontend)" ltdata-frontend:before-sales-config-20261215
switched=0;verified=0
cleanup(){ status=$?;trap - EXIT;if [ "$switched" -eq 1 ] && [ "$verified" -ne 1 ];then bash "$source/docs/sales-config-release-20261215/rollback.sh" || status=1;fi;exit "$status"; }
trap cleanup EXIT
docker tag "ltdata-api:sales-config-$short" ltdata-backend:latest
docker tag "ltdata-frontend:sales-config-$short" ltdata-frontend:latest
export SALES_CONFIG_WORKER_IMAGE="ltdata-worker:sales-config-$short"
docker compose -f docker-compose.rds.yml -f "$source/docs/sales-config-release-20261215/worker-override.yml" config --quiet
switched=1
docker compose -f docker-compose.rds.yml -f "$source/docs/sales-config-release-20261215/worker-override.yml" up -d --no-build --no-deps backend clean-worker
healthy=0
for i in $(seq 1 45); do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then healthy=1; break; fi; sleep 2; done
test "$healthy" -eq 1
docker compose -f docker-compose.rds.yml -f "$source/docs/sales-config-release-20261215/worker-override.yml" up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
python3 "$source/docs/sales-config-release-20261215/verify-config.py" > "$release/config-after.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/sales-config-release-20261215/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);b=json.loads((p/'config-before.json').read_text());a=json.loads((p/'config-after.json').read_text());images=json.loads((p/'candidate-images.json').read_text())
for key,name in [('api','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]:
 assert a[name]['fingerprint']==b[name]['fingerprint'],name
 assert a[name]['image']==images[key] and a[name]['status']=='running' and a[name]['restarts']==0,name
s=json.loads((p/'data-after-switch.json').read_text());assert s['revision']==json.loads((p/'release-meta.json').read_text())['database_revision'];assert s['runtime_hashes']==json.loads((p/'api-candidate-manifest.json').read_text())
print('Images, service configuration, runtime source and p92 verified')
PY
echo RELEASE_LOCK_HELD_AWAITING_VERIFICATION
read -r verification
test "$verification" = VERIFIED
verified=1
