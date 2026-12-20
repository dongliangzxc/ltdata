#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-clean-brand-only-20261220
source="$release/source"
cd /root/luotu/ltdata
read_meta(){ python3 -c "import json;print(json.load(open('$release/release-meta.json'))['$1'])"; }
revision=$(read_meta revision)
test "$(git rev-parse HEAD)" = "$(read_meta base_revision)"
test -z "$(git diff HEAD --name-only)"
for pair in 'api ltdata-backend-1' 'worker ltdata-clean-worker-1' 'frontend ltdata-frontend-1';do
 read -r service container <<< "$pair"
 test "$(docker inspect "$container" --format '{{.Image}}')" = "$(read_meta base_$service)"
done
python3 "$source/docs/clean-brand-only-20261220/verify-package.py" "$release"
python3 "$source/docs/clean-brand-only-20261220/verify-config.py" > "$release/config-before.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/clean-brand-only-20261220/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);s=json.loads((p/'data-before-switch.json').read_text());assert [r[0] for r in s['tasks']]==[454,455];assert s['revision']==json.loads((p/'release-meta.json').read_text())['database_revision'];assert s['runtime_hashes']==json.loads((p/'api-baseline-manifest.json').read_text())
for name,ids in s['active_ids'].items():
 assert ids=={'DispatchRedispatchJob':[40],'DispatchBatch':[688,708,741]}.get(name,[]),(name,ids)
PY
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
git merge --ff-only "$revision"
test "$(git rev-parse HEAD)" = "$revision"
short=${revision:0:7}
docker tag "$(read_meta base_api)" ltdata-backend:before-clean-brand-only-20261220
docker tag "$(read_meta base_frontend)" ltdata-frontend:before-clean-brand-only-20261220
switched=0;verified=0
cleanup(){ status=$?;trap - EXIT;if [ "$switched" -eq 1 ] && [ "$verified" -ne 1 ];then bash "$source/docs/clean-brand-only-20261220/rollback.sh" || status=1;fi;exit "$status"; }
trap cleanup EXIT
switched=1
docker tag "ltdata-api:clean-brand-only-$short" ltdata-backend:latest
docker tag "ltdata-frontend:clean-brand-only-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 45);do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ];then healthy=1;break;fi;sleep 2;done
test "$healthy" -eq 1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
python3 - "$release" <<'PYTHON'
import hashlib, json, subprocess, sys
from pathlib import Path
for name, expected in json.loads((Path(sys.argv[1])/'frontend-manifest.json').read_text()).items():
    body = subprocess.check_output(['docker','exec','ltdata-frontend-1','wget','-q','-O','-','http://127.0.0.1/'+name])
    assert hashlib.sha256(body).hexdigest()==expected,name
print('Nginx served all expected assets')
PYTHON
python3 "$source/docs/clean-brand-only-20261220/verify-config.py" > "$release/config-after.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/clean-brand-only-20261220/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);b=json.loads((p/'config-before.json').read_text());a=json.loads((p/'config-after.json').read_text());images=json.loads((p/'candidate-images.json').read_text())
for key,name in [('api','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]:
 assert a[name]['fingerprint']==b[name]['fingerprint'],name
 assert a[name]['image']==images[key] and a[name]['status']=='running' and a[name]['restarts']==0,name
assert a['ltdata-clean-worker-1']['id']==b['ltdata-clean-worker-1']['id']
s=json.loads((p/'data-after-switch.json').read_text());assert s['revision']==json.loads((p/'release-meta.json').read_text())['database_revision'];assert s['runtime_hashes']==json.loads((p/'api-candidate-manifest.json').read_text())
before=json.loads((p/'data-before-switch.json').read_text())
for field in ['revision','tasks']:
 assert before[field]==s[field],field
print('API/frontend images, unchanged worker and service configuration, runtime hashes and database version verified')
PY
docker exec ltdata-backend-1 python -c 'from app.api.models_api import create_model, update_model; import inspect; assert inspect.signature(create_model).parameters["clean_job_id"].default is None; assert "clean_job_id" not in inspect.signature(update_model).parameters; print("Runtime model creation scope verified")'
echo RELEASE_LOCK_HELD_AWAITING_VERIFICATION
read -r -t 600 verification
test "$verification" = VERIFIED
verified=1
