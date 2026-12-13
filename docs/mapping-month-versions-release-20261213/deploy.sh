#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-mapping-versions-release-20261213
code="$release/checkout/docs/mapping-month-versions-release-20261213"
cd /root/luotu/ltdata
python3 - "$release" <<'PYCHECK'
import subprocess,json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text())
assert subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()==m['base_revision'],'Git baseline advanced'
for role,name in [('backend','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]:assert subprocess.check_output(['docker','inspect',name,'--format','{{.Image}}'],text=True).strip()==m['base_images'][role],role+' image baseline advanced'
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],text=True).strip(),'Unexpected tracked server edits'
for file in ['mysql-policy-results.json','mysql-worker-results.json','mysql-reupgrade-results.json']:assert json.loads((p/file).read_text())['all_passed']
print('Version, images, preserved server changes and MySQL evidence verified')
PYCHECK
git fetch origin main
revision=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-mapping-versions-release-20261213/release-meta.json"))["revision"])')
test "$(git rev-parse origin/main)" = "$revision"
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
python3 - "$release" <<'PYCHECK'
import json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1])
for name,sha in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==sha,name
print('Pulled committed inputs match tested build')
PYCHECK
python3 "$code/verify-config.py" "$release" before
docker exec -i ltdata-backend-1 python - < "$code/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PYCHECK'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert b['revision']=='p91a1b2c3d4e5'
for key in ['runtime_hashes','mapping_inventory','mapping_status','mapping_sample_hashes','mapping_periods','job_states','match_sample_hash','table_sequences','automatic_status']:assert a[key]==b[key],key+' changed while preparing'
assert not any(b['other_active'].values()),'Other durable jobs still active'
assert b['clean_lock_free']==1 and not b['active_ids'] and not b['active_runs'],'Cleaning still active; wait and recheck'
print('No in-flight cleaning and all declared data checks stable')
PYCHECK
read -r old_api old_worker old_front < <(python3 -c 'import json;m=json.load(open("/tmp/luotu-mapping-versions-release-20261213/release-meta.json"));print(m["base_images"]["backend"],m["base_images"]["worker"],m["base_images"]["frontend"])')
docker tag "$old_api" ltdata-backend:before-mapping-versions-20261213
docker tag "$old_worker" ltdata-worker:before-mapping-versions-20261213
docker tag "$old_front" ltdata-frontend:before-mapping-versions-20261213
short=${revision:0:7}
printf 'services:\n  clean-worker:\n    image: ltdata-worker:mapping-versions-%s\n' "$short" > "$release/worker-image.yml"
switched=0
on_error(){ status=$?;if [ "$switched" -eq 1 ];then bash "$code/rollback.sh";fi;exit "$status"; }
trap on_error ERR
cleanup_lock(){ touch "$release/release-lock";docker stop -t 5 mapping-versions-maintenance >/dev/null 2>&1 || true; }
trap cleanup_lock EXIT
rm -f "$release/lock-ready.json" "$release/release-lock"
nonce=$(date +%s)
python3 "$code/start-maintenance.py" "$release" "$nonce"
ready=0
for i in $(seq 1 20);do if [ -f "$release/lock-ready.json" ];then ready=1;break;fi;sleep 1;done
test "$ready" -eq 1
python3 - "$release/lock-ready.json" "$nonce" <<'PYLOCK'
import json,sys
assert json.load(open(sys.argv[1]))['nonce']==sys.argv[2]
print('Clean execution is exclusively held for the rollout')
PYLOCK
switched=1
docker compose -f docker-compose.rds.yml stop -t 120 backend clean-worker
docker tag "ltdata-backend:mapping-versions-$short" ltdata-backend:latest
docker compose -f docker-compose.rds.yml -f "$release/worker-image.yml" run --rm -T --no-deps backend python - < "$code/production-state.py" > "$release/data-after-stop.json"
python3 - "$release" <<'PYIDLE'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-stop.json').read_text())
assert not any(b['other_active'].values()),'Other jobs appeared during rollout'
assert not b['active_ids'] and not b['active_runs'],'New tasks queued during rollout preparation; safely resume old services'
for key in ['mapping_inventory','mapping_status','mapping_sample_hashes','mapping_periods','job_states','match_sample_hash','table_sequences','automatic_status']:assert a[key]==b[key],key+' changed before migration'
print('No queued tasks or business changes appeared before migration')
PYIDLE
# An idle API/worker release removes long-running app metadata locks before DDL.
docker compose -f docker-compose.rds.yml -f "$release/worker-image.yml" run --rm --no-deps backend python /app/mapping-versions-migrate.py
docker compose -f docker-compose.rds.yml -f "$release/worker-image.yml" up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 60);do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ];then healthy=1;break;fi;sleep 2;done
test "$healthy" -eq 1
docker compose -f docker-compose.rds.yml -f "$release/worker-image.yml" up -d --no-build --no-deps clean-worker
docker tag "ltdata-frontend:mapping-versions-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml -f "$release/worker-image.yml" up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
python3 "$code/verify-config.py" "$release" after
docker exec -i ltdata-backend-1 python - < "$code/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PYCHECK'
import json,sys,subprocess
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-switch.json').read_text())
assert b['revision']=='p92a1b2c3d4e5'
for key in ['mapping_inventory','mapping_status','mapping_sample_hashes','mapping_periods','job_states','match_sample_hash','table_sequences','automatic_status']:assert a[key]==b[key],key
assert b['runtime_hashes']==json.loads((p/'runtime-candidate-manifest.json').read_text())
assert any(x['name']=='uq_platform_item_period' and x['column_names']==['platform','item_id','data_period'] for x in b['unique_constraints'])
assert all(x['name']!='uq_platform_item' for x in b['unique_constraints'])
code="import json,hashlib;from pathlib import Path;print(json.dumps({str(p.relative_to('/app')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}))"
worker=json.loads(subprocess.check_output(['docker','exec','ltdata-clean-worker-1','python','-c',code],text=True));assert worker==json.loads((p/'worker-candidate-manifest.json').read_text())
print('p92 monthly unique key ready; all original fields, modes/results/inventory preserved; API/worker match candidates')
PYCHECK
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"
