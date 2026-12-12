#!/bin/bash
set -euo pipefail
if [ "${QA_RELEASE_LOCK_HELD:-0}" = 1 ]; then
  test "$(readlink /proc/$$/fd/9)" = /tmp/luotu-production-release.lock
  flock -n 9
else
  exec 9>/tmp/luotu-production-release.lock
  flock -n 9
fi
release=/tmp/luotu-clean-multi-search-release-20261213
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
revision=$(field revision)
short=${revision:0:7}
old_api=$(field base_backend)
old_web=$(field base_frontend)
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = "$(field base_revision)"
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = "$old_api"
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = "$old_web"
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = "$(field base_worker)"
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
docker compose -f docker-compose.rds.yml config --quiet
python3 - "$release" <<'PY'
import json,hashlib,sys,shutil
from pathlib import Path
p=Path(sys.argv[1]);context=p/'backend-build'
for name,expected in json.loads((p/'source-manifest.json').read_text()).items():
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==expected,name
for name in ['app/api/match_api.py','app/api/rules_api.py','app/services/review_search.py']:
    src=Path('backend')/name;dst=context/src;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
for name in ['production-state.py','rollback.sh','mysql-check.py','mysql-check.sh']:
    shutil.copy2(Path('docs/clean-multi-search-release-20261213')/name,p/name)
print('Committed inputs match the tested release worktree')
PY
docker tag "$old_api" ltdata-backend:before-clean-multi-search-20261213
docker tag "$old_web" ltdata-frontend:before-clean-multi-search-20261213
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-before.txt"
docker build --build-arg "BASE_IMAGE=ltdata-backend:before-clean-multi-search-20261213" -f "$PWD/docs/clean-multi-search-release-20261213/Dockerfile.backend" -t "ltdata-backend:clean-multi-search-$short" "$release/backend-build"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg "BASE_IMAGE=ltdata-frontend:before-clean-multi-search-20261213" -f "$PWD/docs/clean-multi-search-release-20261213/Dockerfile.frontend" -t "ltdata-frontend:clean-multi-search-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:clean-multi-search-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-asset-hashes.txt"
docker run --rm --network none --entrypoint python "ltdata-backend:clean-multi-search-$short" -c "import hashlib,json;from pathlib import Path;print(json.dumps({str(p.relative_to('/app')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}))" > "$release/candidate-image-modules.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);actual={}
for line in (p/'image-asset-hashes.txt').read_text().splitlines():
    sha,name=line.split(None,1);actual[name.removeprefix('./')]=sha
assert actual==json.loads((p/'frontend-manifest.json').read_text())
assert json.loads((p/'candidate-image-modules.json').read_text())==json.loads((p/'runtime-candidate-manifest.json').read_text())
print('Frontend assets and all candidate Python modules match the tested inputs')
PY
bash "$release/mysql-check.sh" "ltdata-backend:clean-multi-search-$short" > "$release/mysql-check.log" 2>&1
cat "$release/mysql-check.log"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys,subprocess,hashlib
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert b['revision']=='p89a1b2c3d4e5'
assert b['runtime_hashes']==json.loads((p/'runtime-baseline-manifest.json').read_text())
assert a['active_ids']==b['active_ids'],'In-flight task set changed; recheck before switching'
for name in ['UploadDownloadJob','UploadConfirmJob','WorkbenchExportJob','HistoricalImportJob','HistoricalExportJob','ExportJob','PublishJob','CleanTaskRun','Cleaning']:
    assert b['active'][name]==0,f'{name} still active'
c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
config={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
(p/'config-before.json').write_text(json.dumps(config,indent=2))
print('p89, runtime baseline, in-flight tasks and application configuration verified')
PY
switched=0
on_error(){ status=$?; if [ "$switched" -eq 1 ]; then bash "$release/rollback.sh"; fi; exit "$status"; }
trap on_error ERR
docker tag "ltdata-backend:clean-multi-search-$short" ltdata-backend:latest
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 60); do
  if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then healthy=1; break; fi
  sleep 2
done
test "$healthy" -eq 1
docker tag "ltdata-frontend:clean-multi-search-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-after.txt"
cmp "$release/worker-before.txt" "$release/worker-after.txt"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys,subprocess,hashlib
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'config-before.json').read_text());c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
b={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
assert a==b,'API environment/mounts/start command changed'
before=json.loads((p/'data-before-switch.json').read_text());after=json.loads((p/'data-after-switch.json').read_text())
assert after['runtime_hashes']==json.loads((p/'runtime-candidate-manifest.json').read_text())
for key in ['revision','tables','active_ids','legacy_fx_hash','countries_hash','metadata_content_hash','sort_values','target_statuses','staged_statuses','monthly_fx_rows']:
    assert before[key]==after[key],key
print('Exact candidate modules, unchanged worker/configuration and declared data inventory verified; no migration')
PY
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Id}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"
