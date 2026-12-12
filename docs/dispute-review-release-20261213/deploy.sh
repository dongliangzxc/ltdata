#!/bin/bash
set -euo pipefail
if [ "${QA_RELEASE_LOCK_HELD:-0}" != 1 ]; then exec 9>/tmp/luotu-production-release.lock; fi
flock -n 9
release=/tmp/luotu-dispute-review-release-20261213
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
revision=$(field revision)
base=$(field base_revision)
old_api=$(field base_backend)
old_web=$(field base_frontend)
old_worker=$(field base_worker)
short=${revision:0:7}
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = "$base"
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = "$old_api"
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = "$old_web"
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = "$old_worker"
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
cmp "$release/deploy.sh" "$PWD/docs/dispute-review-release-20261213/deploy.sh"
docker compose -f docker-compose.rds.yml config --quiet
python3 - "$release" <<'PY'
import json,hashlib,sys,shutil
from pathlib import Path
p=Path(sys.argv[1]);context=p/'backend-build'
for name,expected in json.loads((p/'source-manifest.json').read_text()).items():
 assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==expected,name
 if name=='backend/app/api/match_api.py':
  dst=context/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(name,dst)
for name in ['mysql-check.sh','mysql-check.py','production-state.py','rollback.sh']:
 shutil.copy2(Path('docs/dispute-review-release-20261213')/name,p/name)
print('Committed sources match tested candidate')
PY
docker tag "$old_api" ltdata-backend:before-dispute-review-20261213
docker tag "$old_web" ltdata-frontend:before-dispute-review-20261213
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-before.txt"
docker build --build-arg "BASE_IMAGE=$old_api" -f "$PWD/docs/dispute-review-release-20261213/Dockerfile.backend" -t "ltdata-backend:dispute-review-$short" "$release/backend-build"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
cp docs/dispute-review-release-20261213/Dockerfile.frontend "$release/frontend-build/Dockerfile"
docker build --build-arg "BASE_IMAGE=$old_web" -t "ltdata-frontend:dispute-review-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:dispute-review-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-asset-hashes.txt"
docker run --rm --network none --entrypoint python "ltdata-backend:dispute-review-$short" -c 'import json,hashlib;from pathlib import Path;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))' > "$release/image-python-hashes.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);actual={}
for line in (p/'image-asset-hashes.txt').read_text().splitlines():
 sha,name=line.split(None,1);actual[name.removeprefix('./')]=sha
assert actual==json.loads((p/'frontend-manifest.json').read_text())
assert json.loads((p/'image-python-hashes.json').read_text())==json.loads((p/'runtime-candidate-manifest.json').read_text())
print('Candidate images match tested frontend and all candidate backend modules')
PY
bash "$release/mysql-check.sh" "ltdata-backend:dispute-review-$short" > "$release/mysql-check.log" 2>&1
cat "$release/mysql-check.log"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys,subprocess,hashlib
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert b['revision']=='p89a1b2c3d4e5'
assert b['runtime_hashes']==json.loads((p/'runtime-baseline-manifest.json').read_text())
assert a['active_ids']==b['active_ids'],'In-flight task IDs changed; recheck before switching'
for name in ['UploadDownloadJob','UploadConfirmJob','WorkbenchExportJob','HistoricalImportJob','HistoricalExportJob','ExportJob','PublishJob','CleanTaskRun','Cleaning']:
 assert b['active'][name]==0,f'{name} active; do not restart API'
c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
config={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
assert config==json.loads((p/'base-meta.json').read_text())['config']
(p/'config-before.json').write_text(json.dumps(config,indent=2))
print('Current runtime, schema, in-flight tasks and configuration verified')
PY
switched=0
on_error(){ status=$?; if [ "$switched" -eq 1 ]; then bash "$release/rollback.sh"; fi; exit "$status"; }
trap on_error ERR
docker tag "ltdata-backend:dispute-review-$short" ltdata-backend:latest
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 60); do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then healthy=1; break; fi; sleep 2; done
test "$healthy" -eq 1
docker tag "ltdata-frontend:dispute-review-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-after.txt"
cmp "$release/worker-before.txt" "$release/worker-after.txt"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys,subprocess,hashlib
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-switch.json').read_text());c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
config={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
assert config==json.loads((p/'config-before.json').read_text())
assert b['runtime_hashes']==json.loads((p/'runtime-candidate-manifest.json').read_text())
for key in ['revision','tables','active_ids','countries_hash','legacy_fx_hash','metadata_content_hash','sort_values','target_statuses','staged_statuses','monthly_fx_rows','disputed_count']:
 assert a[key]==b[key],key
(p/'switch-verification.json').write_text(json.dumps({'status':'passed','no_migration':True,'config_preserved':True,'worker_unchanged':True,'data_sample_preserved':True},indent=2))
print('Production state and configuration preserved; no migration or worker update')
PY
docker inspect ltdata-backend-1 ltdata-frontend-1 ltdata-clean-worker-1 --format '{{.Name}} {{.Id}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"
