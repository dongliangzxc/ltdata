#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-spec-order-release-20261213
revision=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-spec-order-release-20261213/release-meta.json"))["revision"])')
short=${revision:0:7}
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = 467cdadb5abb87ec9f083c783a35c058f21c98c0
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = sha256:2ca704ebedcf927b05248d72f7297007282c0399b61d8003d29ed6321f359c69
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = sha256:76274db2dd6a10fdf5cd466ec17f03910dd2a1c6054053f1f931854d537be8c1
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = sha256:7d941432e3c973d3b1bbbea76049a00fba7d7ce887ef1efaf2abd0a69acb23cc
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
docker compose -f docker-compose.rds.yml config --quiet
python3 - "$release" <<'PY'
import json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1])
for name,expected in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==expected,name
print('Committed sources match the tested isolated release')
PY
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-before.txt"
docker tag sha256:2ca704ebedcf927b05248d72f7297007282c0399b61d8003d29ed6321f359c69 ltdata-backend:before-spec-order-20261213
docker tag sha256:7d941432e3c973d3b1bbbea76049a00fba7d7ce887ef1efaf2abd0a69acb23cc ltdata-frontend:before-spec-order-20261213
python3 - "$release" <<'PYCODE'
import json,sys,shutil
from pathlib import Path
p=Path(sys.argv[1]);context=p/'backend-build'
for name in json.loads((p/'source-manifest.json').read_text()):
 if name.startswith('backend/'):
  dst=context/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(name,dst)
PYCODE
docker build -f "$PWD/docs/spec-order-release-20261213/Dockerfile.backend" -t "ltdata-backend:spec-order-$short" "$release/backend-build"
docker build -f "$PWD/docs/spec-order-release-20261213/Dockerfile.rollback" -t ltdata-backend:rollback-spec-order-20261213 "$release/backend-build"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
cp docs/spec-order-release-20261213/Dockerfile.frontend "$release/frontend-build/Dockerfile"
docker build -t "ltdata-frontend:spec-order-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:spec-order-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-asset-hashes.txt"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);actual={}
for line in (p/'image-asset-hashes.txt').read_text().splitlines():
 sha,name=line.split(None,1);actual[name.removeprefix('./')]=sha
assert actual==json.loads((p/'frontend-manifest.json').read_text())
print('Candidate frontend image matches the tested build')
PY
bash "$release/mysql-check.sh" "ltdata-backend:spec-order-$short" > "$release/mysql-check.log" 2>&1
cat "$release/mysql-check.log"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert b['revision']=='p87a1b2c3d4e5'
assert a['runtime_hashes']==b['runtime_hashes']
assert b['runtime_hashes']==json.loads((p/'runtime-baseline-manifest.json').read_text())
assert a['active_ids']==b['active_ids'], 'New in-flight jobs appeared; recheck before switching'
print('Runtime base, p87 and in-flight tasks unchanged')
PY
python3 - "$release/config-before.json" <<'PY'
import subprocess,json,hashlib,sys
c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
r={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
json.dump(r,open(sys.argv[1],'w'))
PY
switched=0
on_error(){ status=$?; if [ "$switched" -eq 1 ]; then bash "$release/rollback.sh"; fi; exit "$status"; }
trap on_error ERR
docker tag "ltdata-backend:spec-order-$short" ltdata-backend:latest
switched=1
docker compose -f docker-compose.rds.yml run --rm --no-deps backend alembic upgrade p88a1b2c3d4e5
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-migration.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-migration.json').read_text())
assert b['revision']=='p88a1b2c3d4e5'
assert a['metadata_content_hash']==b['metadata_content_hash']
assert all(order==0 for _,order in b['sort_values'])
assert a['tables']==b['tables']
print('Migration preserved existing rows and initialized sorting to zero')
PY
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 60); do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then healthy=1; break; fi; sleep 2; done
test "$healthy" -eq 1
docker tag "ltdata-frontend:spec-order-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-after.txt"
cmp "$release/worker-before.txt" "$release/worker-after.txt"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import subprocess,json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'config-before.json').read_text());c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
b={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
assert a==b, 'Backend configuration changed'
state=json.loads((p/'data-after-switch.json').read_text());before=json.loads((p/'data-before-switch.json').read_text())
assert state['runtime_hashes']==json.loads((p/'runtime-candidate-manifest.json').read_text())
for field in ['tables','active_ids','metadata_content_hash','required_specs','target_statuses','staged_statuses']:assert state[field]==before[field],field
print('All runtime modules match; environment, worker and declared data inventory preserved')
PY
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"
