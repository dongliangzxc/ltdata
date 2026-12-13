#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-overseas-fuzzy-release-20261213
cd /root/luotu/ltdata
read_meta(){ python3 -c "import json;print(json.load(open('$release/release-meta.json'))['$1'])"; }
revision=$(read_meta revision)
base=$(read_meta base_revision)
old_api=$(read_meta base_backend)
old_web=$(read_meta base_frontend)
old_worker=$(read_meta base_worker)
short=${revision:0:7}
test "$(git rev-parse HEAD)" = "$base"
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = "$old_api"
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = "$old_web"
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = "$old_worker"
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
git worktree add --detach "$release/source" "$revision"
source="$release/source"
python3 - "$release" <<'PY'
import hashlib,json,sys,shutil
from pathlib import Path
p=Path(sys.argv[1]);source=p/'source'
for name,expected in json.loads((p/'source-manifest.json').read_text()).items():
 assert hashlib.sha256((source/name).read_bytes()).hexdigest()==expected,name
 if name in ['backend/app/api/clean.py','backend/app/services/overseas_templates.py','backend/app/services/sales_workbook.py']:
  target=p/'backend-build'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/name,target)
print('Committed release matches tested sources')
PY
docker compose -f docker-compose.rds.yml config --quiet
docker tag "$old_api" ltdata-backend:before-overseas-fuzzy-20261213
docker tag "$old_web" ltdata-frontend:before-overseas-fuzzy-20261213
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-before.txt"
docker build --build-arg BASE_IMAGE=ltdata-backend:before-overseas-fuzzy-20261213 -f "$source/docs/overseas-fuzzy-release-20261213/Dockerfile.backend" -t "ltdata-backend:overseas-fuzzy-$short" "$release/backend-build"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE_IMAGE=ltdata-frontend:before-overseas-fuzzy-20261213 -f "$source/docs/overseas-fuzzy-release-20261213/Dockerfile.frontend" -t "ltdata-frontend:overseas-fuzzy-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint python "ltdata-backend:overseas-fuzzy-$short" -c 'import pathlib,hashlib,json;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path("/app/app").rglob("*.py")}))' > "$release/image-runtime.json"
docker run --rm --network none --entrypoint sh "ltdata-frontend:overseas-fuzzy-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-assets.txt"
python3 - "$release" <<'PY'
import json,sys,subprocess
from pathlib import Path
p=Path(sys.argv[1]);meta=json.loads((p/'release-meta.json').read_text());short=meta['revision'][:7]
assert json.loads((p/'image-runtime.json').read_text())==json.loads((p/'runtime-candidate-manifest.json').read_text())
assets={}
for line in (p/'image-assets.txt').read_text().splitlines():
 sha,name=line.split(None,1);assets[name.removeprefix('./')]=sha
assert assets==json.loads((p/'frontend-manifest.json').read_text())
images={role:subprocess.check_output(['docker','image','inspect','ltdata-'+role+':overseas-fuzzy-'+short,'--format','{{.Id}}'],text=True).strip() for role in ['backend','frontend']}
(p/'candidate-images.json').write_text(json.dumps(images,indent=2));print('Candidate modules and frontend assets match')
PY
docker run --rm -i --network none --entrypoint python "ltdata-backend:overseas-fuzzy-$short" - < "$source/docs/overseas-fuzzy-release-20261213/parser-smoke.py" > "$release/image-parser-smoke.json"
bash "$source/docs/overseas-fuzzy-release-20261213/mysql-check.sh" "ltdata-backend:overseas-fuzzy-$short" "$source/docs/overseas-fuzzy-release-20261213" > "$release/mysql-check.log" 2>&1
docker exec -i ltdata-backend-1 python - < "$source/docs/overseas-fuzzy-release-20261213/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys,subprocess,hashlib
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert b['revision']=='p91a1b2c3d4e5'
assert b['runtime_hashes']==json.loads((p/'runtime-baseline-manifest.json').read_text())
assert a['active_ids']==b['active_ids'],'Job state changed; recheck before switch'
for name in ['UploadDownloadJob','UploadConfirmJob','WorkbenchExportJob','HistoricalImportJob','HistoricalExportJob','ExportJob','PublishJob','CleanTaskRun','Cleaning']:
 assert not b['active_ids'][name],name
c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
config={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
(p/'config-before.json').write_text(json.dumps(config))
PY
switched=0
on_error(){ status=$?; if [ "$switched" -eq 1 ]; then bash "$source/docs/overseas-fuzzy-release-20261213/rollback.sh"; fi; exit "$status"; }
trap on_error ERR
docker tag "ltdata-backend:overseas-fuzzy-$short" ltdata-backend:latest
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 45); do
 if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then healthy=1; break; fi
 sleep 2
done
test "$healthy" -eq 1
docker tag "ltdata-frontend:overseas-fuzzy-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-after.txt"
cmp "$release/worker-before.txt" "$release/worker-after.txt"
docker exec -i ltdata-backend-1 python - < "$source/docs/overseas-fuzzy-release-20261213/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys,subprocess,hashlib
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-switch.json').read_text())
assert b['runtime_hashes']==json.loads((p/'runtime-candidate-manifest.json').read_text())
for field in ['revision','tables','active_ids','dispatch_rule_hash','raw_sample_hash','dispatch_sample_hash','mapping_sample_hash']:
 assert a[field]==b[field],field
c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
config={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
assert config==json.loads((p/'config-before.json').read_text())
print('Runtime, config, p91, unchanged worker and bounded data inventory verified')
PY
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Id}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
