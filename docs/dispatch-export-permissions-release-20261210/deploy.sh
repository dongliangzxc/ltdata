#!/bin/bash
set -euo pipefail
release=/tmp/luotu-dispatch-grants-release-20261210
cd /root/luotu/ltdata
revision=$(python3 -c 'import json; print(json.load(open("/tmp/luotu-dispatch-grants-release-20261210/release-meta.json"))["revision"])')
short=${revision:0:7}
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
docker compose -f docker-compose.rds.yml config --quiet
python3 - "$release" <<'PY'
import json,hashlib,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text())
for container,key in [('ltdata-backend-1','oldBackend'),('ltdata-clean-worker-1','oldWorker'),('ltdata-frontend-1','oldFrontend')]:
 assert subprocess.check_output(['docker','inspect',container,'--format','{{.Image}}'],text=True).strip()==m[key],container
for name,sha in json.loads((p/'source-manifest.json').read_text()).items():
 assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==sha,name
print('Committed release sources and production images match the verified candidate')
PY
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert a['revision']==b['revision']=='p86a1b2c3d4e5'
assert a['runtime_hashes']==b['runtime_hashes']
assert a['active_ids']==b['active_ids'],'New active work; postpone API switch'
assert 'dispatch_export_categories' not in b['user_columns']
print('p86 schema and active-work snapshot unchanged')
PY
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}} {{.RestartCount}}' > "$release/worker-before.txt"
docker tag "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" ltdata-backend:before-dispatch-grants-20261210
docker tag "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" ltdata-frontend:before-dispatch-grants-20261210
mkdir -p "$release/build/backend"
python3 - "$release" <<'PY'
from pathlib import Path
import json,shutil,sys
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text())
for name in m['backendFiles']:
 dest=p/'build'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(name,dest)
PY
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/build"
cp docs/dispatch-export-permissions-release-20261210/Dockerfile.backend "$release/build/Dockerfile.backend"
cp docs/dispatch-export-permissions-release-20261210/Dockerfile.frontend "$release/build/Dockerfile.frontend"
docker build -f "$release/build/Dockerfile.backend" -t "ltdata-backend:dispatch-grants-$short" "$release/build"
docker build -f "$release/build/Dockerfile.frontend" -t "ltdata-frontend:dispatch-grants-$short" "$release/build"
docker run --rm --network none --entrypoint python "ltdata-backend:dispatch-grants-$short" -c 'from pathlib import Path;import json,hashlib;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))' > "$release/image-backend-hashes.json"
docker run --rm --network none --entrypoint sh "ltdata-frontend:dispatch-grants-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-asset-hashes.txt"
python3 - "$release" <<'PY'
from pathlib import Path
import json,sys
p=Path(sys.argv[1]);assert json.loads((p/'image-backend-hashes.json').read_text())==json.loads((p/'backend-runtime-manifest.json').read_text())
a={}
for line in (p/'image-asset-hashes.txt').read_text().splitlines():
 sha,name=line.split(None,1);a[name.removeprefix('./')]=sha
assert a==json.loads((p/'frontend-manifest.json').read_text())
print('Candidate backend and frontend images match the tested release')
PY
switched=0
on_error(){ code=$?; if [ "$switched" -eq 1 ]; then bash docs/dispatch-export-permissions-release-20261210/rollback.sh; else docker tag ltdata-backend:before-dispatch-grants-20261210 ltdata-backend:latest; docker tag ltdata-frontend:before-dispatch-grants-20261210 ltdata-frontend:latest; fi; exit "$code"; }
trap on_error ERR
docker tag "ltdata-backend:dispatch-grants-$short" ltdata-backend:latest
docker tag "ltdata-frontend:dispatch-grants-$short" ltdata-frontend:latest
# Only the committed additive users column is migrated. The API is still on the old image.
timeout 90 docker compose -f docker-compose.rds.yml run --rm --no-deps backend alembic upgrade head
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-migration.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-migration.json').read_text())
assert b['revision']=='p87a1b2c3d4e5'
assert b['nonempty_download_grants']==0
assert a['users_existing_fields_sha256']==b['users_existing_fields_sha256']
assert a['users']==b['users'] and a['admins']==b['admins']
assert a['active_ids']==b['active_ids']
print('p87 additive migration preserved users, grants default-deny, no new active work')
PY
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for attempt in $(seq 1 45); do
 if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then healthy=1; break; fi
 sleep 2
done
test "$healthy" -eq 1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}} {{.RestartCount}}' > "$release/worker-after.txt"
cmp "$release/worker-before.txt" "$release/worker-after.txt"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-switch.json"
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Id}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"
