#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-spec-order-release-20261213
revision=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-spec-order-release-20261213/release-meta.json"))["revision"])')
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = a191519352faf9d3d2607144c5256e1de31e0d05
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = sha256:808f1b3e4e8e6c1094e9f41cd1d7e32a1db22478ab20075ea0bc001e534357e5
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = sha256:7d941432e3c973d3b1bbbea76049a00fba7d7ce887ef1efaf2abd0a69acb23cc
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
python3 - "$release" <<'PY'
import json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1])
for name,expected in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==expected,name
print('Committed code and unchanged tested build match')
PY
python3 docs/spec-order-release-20261213/verify-config.py "$release"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-before-resume.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-before-resume.json').read_text())
assert b['revision']=='p88a1b2c3d4e5'
for field in ['tables','active_ids','metadata_content_hash','required_specs','target_statuses','staged_statuses']:assert a[field]==b[field],field
assert all(order==0 for _,order in b['sort_values'])
assert b['runtime_hashes']==json.loads((p/'runtime-baseline-manifest.json').read_text())
print('Rollback retained all data and p88; no new in-flight jobs')
PY
switched=0
on_error(){ status=$?; if [ "$switched" -eq 1 ]; then bash "$release/rollback.sh"; fi; exit "$status"; }
trap on_error ERR
docker tag ltdata-backend:spec-order-a191519 ltdata-backend:latest
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 60); do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then healthy=1; break; fi; sleep 2; done
test "$healthy" -eq 1
docker tag ltdata-frontend:spec-order-a191519 ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
python3 docs/spec-order-release-20261213/verify-config.py "$release"
docker inspect ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/worker-after.txt"
cmp "$release/worker-before.txt" "$release/worker-after.txt"
cp "$release/data-after-switch.json" "$release/data-first-switch.json"
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-switch.json').read_text());b=json.loads((p/'data-after-switch.json').read_text())
assert b['runtime_hashes']==json.loads((p/'runtime-candidate-manifest.json').read_text())
for field in ['tables','active_ids','metadata_content_hash','required_specs','target_statuses','staged_statuses']:assert a[field]==b[field],field
print('Tested runtime, worker and all declared data checks match')
PY
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"
