#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-batch-model-options-release-20261214
cd /root/luotu/ltdata
read_meta(){ python3 -c "import json;print(json.load(open('$release/release-meta.json'))['$1'])"; }
revision=$(read_meta revision)
base=$(read_meta base_revision)
old_web=$(read_meta base_frontend)
short=${revision:0:7}
test "$(git rev-parse HEAD)" = "$base"
test -z "$(git diff HEAD --name-only)"
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = "$old_web"
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = "$(read_meta base_backend)"
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = "$(read_meta base_worker)"
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
git merge --ff-only "$revision"
test "$(git rev-parse HEAD)" = "$revision"
git worktree add --detach "$release/source" "$revision"
source="$release/source"
python3 - "$release" <<'PY'
import hashlib,json,sys
from pathlib import Path
p=Path(sys.argv[1])
for name,expected in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256((p/'source'/name).read_bytes()).hexdigest()==expected,name
print('Committed sources match tested worktree')
PY
python3 - "$release" <<'PYGATE'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);t=json.loads((p/'test-comparison.json').read_text());assert not t['new_failures'] and not t['changed_reasons']
assert not any(r['exit'] for r in json.loads((p/'frontend-candidate.json').read_text()))
PYGATE
docker compose -f docker-compose.rds.yml config --quiet
docker inspect ltdata-backend-1 ltdata-clean-worker-1 --format '{{.Id}} {{.Image}} {{.RestartCount}}' > "$release/backend-before.txt"
docker tag "$old_web" ltdata-frontend:before-batch-model-options-release-20261214
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE_IMAGE=ltdata-frontend:before-batch-model-options-release-20261214 -f "$source/docs/batch-model-options-release-20261214/Dockerfile.frontend" -t "ltdata-frontend:batch-model-options-$short" "$release/frontend-build"
docker image inspect "ltdata-frontend:batch-model-options-$short" --format '{{.Id}}' > "$release/new-image.txt"
docker run --rm --network none --entrypoint sh "ltdata-frontend:batch-model-options-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-assets.txt"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);assets={}
for line in (p/'image-assets.txt').read_text().splitlines():
 sha,name=line.split(None,1);assets[name.removeprefix('./')]=sha
assert assets==json.loads((p/'frontend-manifest.json').read_text())
(p/'candidate-images.json').write_text(json.dumps({'frontend':(p/'new-image.txt').read_text().strip()}))
print('Image assets match tested build')
PY
docker exec -i ltdata-backend-1 python - < "$source/docs/batch-model-options-release-20261214/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);s=json.loads((p/'data-before-switch.json').read_text());assert s['runtime_hashes']==json.loads((p/'runtime-baseline-manifest.json').read_text())
PY
switched=0
on_error(){ status=$?; if [ "$switched" -eq 1 ]; then bash "$source/docs/batch-model-options-release-20261214/rollback.sh"; fi; exit "$status"; }
trap on_error ERR
docker tag "ltdata-frontend:batch-model-options-$short" ltdata-frontend:latest
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-backend-1 ltdata-clean-worker-1 --format '{{.Id}} {{.Image}} {{.RestartCount}}' > "$release/backend-after.txt"
cmp "$release/backend-before.txt" "$release/backend-after.txt"
test "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy
docker exec -i ltdata-backend-1 python - < "$source/docs/batch-model-options-release-20261214/production-state.py" > "$release/data-after-switch.json"
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Id}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"

if [ "${QA_HOLD_LOCK:-0}" = 1 ]; then
  echo RELEASE_LOCK_HELD_AWAITING_VERIFICATION
  read -r verification
  test "$verification" = VERIFIED
fi
