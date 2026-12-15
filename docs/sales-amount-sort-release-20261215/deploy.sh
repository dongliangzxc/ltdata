#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-sales-amount-sort-release-20261215
source="$release/source"
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
revision=$(field revision);short=${revision:0:7}
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = "$(field base_revision)"
test -z "$(git diff HEAD --name-only)"
for pair in 'api ltdata-backend-1' 'worker ltdata-clean-worker-1' 'frontend ltdata-frontend-1';do
 read -r service container <<< "$pair"
 test "$(docker inspect "$container" --format '{{.Image}}')" = "$(field base_$service)"
done
python3 "$source/docs/sales-amount-sort-release-20261215/verify-package.py" "$release"
python3 "$source/docs/sales-amount-sort-release-20261215/verify-config.py" > "$release/config-before-switch.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/sales-amount-sort-release-20261215/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);s=json.loads((p/'data-before-switch.json').read_text());assert s['revision']=='p92a1b2c3d4e5';assert s['runtime_hashes']==json.loads((p/'api-baseline-manifest.json').read_text())
for name,ids in s['active_ids'].items():
 allowed={'DispatchRedispatchJob':[40],'DispatchBatch':[688,708,741]}.get(name,[])
 assert ids==allowed,(name,ids)
PY
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
git merge --ff-only "$revision"
for pair in 'api ltdata-backend' 'frontend ltdata-frontend';do read -r service tag <<< "$pair";docker tag "$(field base_$service)" "$tag:before-sales-amount-sort-20261215";done
switched=0;verified=0
cleanup(){ status=$?;trap - EXIT;if [ "$switched" -eq 1 ] && [ "$verified" -ne 1 ];then bash "$source/docs/sales-amount-sort-release-20261215/rollback.sh" || status=1;fi;exit "$status"; }
trap cleanup EXIT
switched=1
docker tag "ltdata-api:sales-amount-sort-$short" ltdata-backend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 45);do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ];then healthy=1;break;fi;sleep 2;done
test "$healthy" -eq 1
docker tag "ltdata-frontend:sales-amount-sort-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
python3 "$source/docs/sales-amount-sort-release-20261215/verify-config.py" > "$release/config-after-switch.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/sales-amount-sort-release-20261215/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);before=json.loads((p/'config-before-switch.json').read_text());after=json.loads((p/'config-after-switch.json').read_text());images=json.loads((p/'candidate-images.json').read_text())
for key,name in [('api','ltdata-backend-1'),('frontend','ltdata-frontend-1')]:
 assert after[name]['fingerprint']==before[name]['fingerprint']
 assert after[name]['image']==images[key] and after[name]['status']=='running' and after[name]['restarts']==0
assert before['ltdata-clean-worker-1']==after['ltdata-clean-worker-1']
s=json.loads((p/'data-after-switch.json').read_text());assert s['revision']=='p92a1b2c3d4e5';assert s['runtime_hashes']==json.loads((p/'api-candidate-manifest.json').read_text())
print('API/frontend image and configuration verified; worker unchanged; p92 retained')
PY
echo RELEASE_LOCK_HELD_AWAITING_VERIFICATION
read -r verification
test "$verification" = VERIFIED
verified=1
