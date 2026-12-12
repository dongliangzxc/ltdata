#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-exchange-rates-release-20261213
revision=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-exchange-rates-release-20261213/release-meta.json"))["revision"])')
base=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-exchange-rates-release-20261213/release-meta.json"))["base_revision"])')
old_api=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-exchange-rates-release-20261213/release-meta.json"))["base_backend"])')
old_web=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-exchange-rates-release-20261213/release-meta.json"))["base_frontend"])')
old_worker=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-exchange-rates-release-20261213/release-meta.json"))["base_worker"])')
short=${revision:0:7}
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = "$base"
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = "$old_api"
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = "$old_web"
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = "$old_worker"
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
docker compose -f docker-compose.rds.yml config --quiet
python3 - "$release" <<'PY'
import json,hashlib,sys,shutil
from pathlib import Path
p=Path(sys.argv[1]);context=p/'backend-build'
for name,expected in json.loads((p/'source-manifest.json').read_text()).items():
 assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==expected,name
 if name.startswith('backend/'):
  dst=context/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(name,dst)
for name in ['mysql-check.sh','mysql-check.py','production-state.py','rollback.sh']:
 shutil.copy2(Path('docs/exchange-rates-release-20261213')/name,p/name)
print('Committed release sources match the tested checkout')
PY
docker tag "$old_api" ltdata-backend:before-exchange-rates-20261213
docker tag "$old_web" ltdata-frontend:before-exchange-rates-20261213
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-before.txt"
python3 docs/exchange-rates-release-20261213/flatten-base.py "$old_api" ltdata-backend:exchange-base-p88-20261213 "$release/runtime-baseline-manifest.json" > "$release/flatten-base.json"
cat "$release/flatten-base.json"
docker build -f "$PWD/docs/exchange-rates-release-20261213/Dockerfile.backend" -t "ltdata-backend:exchange-rates-$short" "$release/backend-build"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
cp docs/exchange-rates-release-20261213/Dockerfile.frontend "$release/frontend-build/Dockerfile"
docker build -t "ltdata-frontend:exchange-rates-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:exchange-rates-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-asset-hashes.txt"
python3 - "$release" <<'PY'
from pathlib import Path
import json,sys
p=Path(sys.argv[1]);actual={}
for line in (p/'image-asset-hashes.txt').read_text().splitlines():
 sha,name=line.split(None,1);actual[name.removeprefix('./')]=sha
assert actual==json.loads((p/'frontend-manifest.json').read_text())
print('Frontend image matches the tested build')
PY
bash "$release/mysql-check.sh" "ltdata-backend:exchange-rates-$short" "$old_api" > "$release/mysql-check.log" 2>&1
cat "$release/mysql-check.log"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
from pathlib import Path
import json,sys,subprocess,hashlib
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert b['revision']=='p88a1b2c3d4e5' and not b['monthly_fx_exists']
assert b['runtime_hashes']==json.loads((p/'runtime-baseline-manifest.json').read_text())
assert a['active_ids']==b['active_ids'],'New in-flight jobs appeared; do not switch'
for name in ['UploadDownloadJob','UploadConfirmJob','WorkbenchExportJob','HistoricalImportJob','HistoricalExportJob','ExportJob','PublishJob','CleanTaskRun','Cleaning']:
 assert b['active'][name]==0, f'{name} still active'
c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
config={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
(p/'config-before.json').write_text(json.dumps(config,indent=2))
print('Runtime base, p88, declared in-flight IDs and application configuration verified')
PY
switched=0
on_error(){ status=$?; if [ "$switched" -eq 1 ]; then bash "$release/rollback.sh"; fi; exit "$status"; }
trap on_error ERR
docker tag "ltdata-backend:exchange-rates-$short" ltdata-backend:latest
switched=1
docker compose -f docker-compose.rds.yml run --rm --no-deps backend alembic upgrade p89a1b2c3d4e5
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-migration.json"
python3 - "$release" <<'PY'
from pathlib import Path
import json,sys
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-migration.json').read_text())
assert b['revision']=='p89a1b2c3d4e5' and b['monthly_fx_exists'] and b['monthly_fx_rows']==0
for key in ['tables','active_ids','legacy_fx_hash','countries_hash','metadata_content_hash','sort_values','target_statuses','staged_statuses']:
 assert a[key]==b[key],key
print('p89 created only its empty table; legacy data and configured ordering preserved')
PY
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 60); do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then healthy=1; break; fi; sleep 2; done
test "$healthy" -eq 1
docker tag "ltdata-frontend:exchange-rates-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-after.txt"
cmp "$release/worker-before.txt" "$release/worker-after.txt"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
from pathlib import Path
import json,sys,subprocess,hashlib
p=Path(sys.argv[1]);a=json.loads((p/'config-before.json').read_text());c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
b={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
assert a==b,'Application configuration changed'
state=json.loads((p/'data-after-switch.json').read_text());before=json.loads((p/'data-before-switch.json').read_text())
assert state['runtime_hashes']==json.loads((p/'runtime-candidate-manifest.json').read_text())
for key in ['tables','active_ids','legacy_fx_hash','countries_hash','metadata_content_hash','sort_values','target_statuses','staged_statuses']:assert state[key]==before[key],key
assert state['monthly_fx_exists'] and state['monthly_fx_rows']==0
print('Exact candidate modules, unchanged worker, environment and sampled business state verified')
PY
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"
