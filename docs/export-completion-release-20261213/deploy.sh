#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-export-completion-release-20261213
cd /root/luotu/ltdata
python3 - "$release" <<'PY'
import json,sys,subprocess
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text());head=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
assert head in [m['base_revision'],m['revision']],'Production Git baseline advanced'
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],text=True).strip(),'Unexpected tracked server changes'
for role,name in [('backend','ltdata-backend-1'),('frontend','ltdata-frontend-1'),('worker','ltdata-clean-worker-1')]:assert subprocess.check_output(['docker','inspect',name,'--format','{{.Image}}'],text=True).strip()==m['base_images'][role],role+' baseline advanced'
comparison=json.loads((p/'test-comparison.json').read_text())
assert comparison['new_failures']==[] and comparison['changed_reasons']==[]
print('Production baseline and complete regression comparison verified')
PY
revision=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-export-completion-release-20261213/release-meta.json"))["revision"])')
short=${revision:0:7}
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
if [ ! -d "$release/checkout" ];then git worktree add --detach "$release/checkout" "$revision";fi
test "$(git -C "$release/checkout" rev-parse HEAD)" = "$revision"
code="$release/checkout/docs/export-completion-release-20261213"
python3 - "$release" <<'PY'
import json,hashlib,sys,shutil
from pathlib import Path
p=Path(sys.argv[1]);source=p/'checkout'
for name,sha in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==sha,name
for name in ['api/export.py','api/match_api.py','services/exporter.py','services/export_completion.py']:
 src=source/'backend/app'/name;dst=p/'backend-build/backend/app'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
print('Committed sources match tested inputs')
PY
old_api=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-export-completion-release-20261213/release-meta.json"))["base_images"]["backend"])')
old_web=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-export-completion-release-20261213/release-meta.json"))["base_images"]["frontend"])')
docker tag "$old_api" ltdata-backend:before-export-completion-20261213
docker tag "$old_web" ltdata-frontend:before-export-completion-20261213
docker build --build-arg BASE_IMAGE=ltdata-backend:before-export-completion-20261213 -f "$code/Dockerfile.backend" -t "ltdata-backend:export-completion-$short" "$release/backend-build"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE_IMAGE=ltdata-frontend:before-export-completion-20261213 -f "$code/Dockerfile.frontend" -t "ltdata-frontend:export-completion-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint python "ltdata-backend:export-completion-$short" -c 'import pathlib,hashlib,json;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path("/app/app").rglob("*.py")}))' > "$release/image-runtime.json"
docker run --rm --network none --entrypoint sh "ltdata-frontend:export-completion-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-assets.txt"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);assert json.loads((p/'image-runtime.json').read_text())==json.loads((p/'runtime-candidate-manifest.json').read_text())
assets={}
for line in (p/'image-assets.txt').read_text().splitlines():
 sha,name=line.split(None,1);assets[name.removeprefix('./')]=sha
assert assets==json.loads((p/'frontend-manifest.json').read_text())
print('All 99 runtime modules and production assets match')
PY
bash "$code/mysql-check.sh" "ltdata-backend:export-completion-$short" > "$release/mysql-check.log" 2>&1
cat "$release/mysql-check.log"
docker exec -i ltdata-backend-1 python - < "$code/production-state.py" > "$release/data-before-switch.json"
python3 "$code/verify-config.py" "$release" before
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert b['revision']=='p92a1b2c3d4e5'
assert b['runtime_hashes']==json.loads((p/'runtime-baseline-manifest.json').read_text())
assert not any(b['other_active'].values()) and not b['active_ids'] and not b['active_runs'],'Jobs in flight; defer rollout'
for key in ['mapping_inventory','mapping_status','mapping_sample_hashes','mapping_periods','job_states','match_sample_hash','table_sequences','automatic_status','export_jobs','export_job_sample_hash']:assert a[key]==b[key],key+' changed while preparing'
print('p92, idle tasks and unchanged declared data verified; no migration')
PY
switched=0
on_error(){ status=$?;if [ "$switched" = 1 ];then bash "$code/rollback.sh";fi;exit "$status"; }
trap on_error ERR
docker tag "ltdata-backend:export-completion-$short" ltdata-backend:latest
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 60);do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ];then healthy=1;break;fi;sleep 2;done
test "$healthy" = 1
docker tag "ltdata-frontend:export-completion-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
python3 "$code/verify-config.py" "$release" after
docker exec -i ltdata-backend-1 python - < "$code/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-switch.json').read_text())
assert b['runtime_hashes']==json.loads((p/'runtime-candidate-manifest.json').read_text())
for key in ['revision','mapping_inventory','mapping_status','mapping_sample_hashes','mapping_periods','job_states','match_sample_hash','table_sequences','automatic_status','export_jobs','export_job_sample_hash']:assert a[key]==b[key],key
print('Exact candidate live, p92 and declared production data unchanged')
PY
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Id}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"
