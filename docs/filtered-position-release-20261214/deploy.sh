#!/bin/bash
set -euo pipefail
exec 9>/tmp/luotu-production-release.lock
flock -n 9
release=/tmp/luotu-filtered-position-release-20261214
revision=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-filtered-position-release-20261214/release-meta.json"))["revision"])')
short=${revision:0:7}
cd /root/luotu/ltdata
base_field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
test "$(git rev-parse HEAD)" = "$(base_field base_revision)"
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = "$(base_field base_frontend_image)"
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = "$(base_field base_backend_image)"
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = "$(base_field base_worker_image)"
docker compose -f docker-compose.rds.yml config --quiet
docker inspect ltdata-backend-1 ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/backend-containers-before.txt"
python3 - "$release" <<'PY'
import json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1])
for name,expected in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==expected,name
print('Committed frontend sources match tested release worktree')
PY
mkdir -p "$release/build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/build"
cp "$release/Dockerfile.frontend" "$release/build/Dockerfile"
docker tag "$(base_field base_frontend_image)" ltdata-frontend:before-filtered-position-20261214
docker build -t "ltdata-frontend:filtered-position-$short" "$release/build"
docker image inspect "ltdata-frontend:filtered-position-$short" --format '{{.Id}}' > "$release/new-image.txt"
docker run --rm --network none --entrypoint sh "ltdata-frontend:filtered-position-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-asset-hashes.txt"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);actual={}
for line in (p/'image-asset-hashes.txt').read_text().splitlines():
 sha,name=line.split(None,1);actual[name.removeprefix('./')]=sha
assert actual==json.loads((p/'frontend-manifest.json').read_text())
print('Candidate image assets match tested build')
PY
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-before-switch.json"
switched=0
on_error(){ status=$?; if [ "$switched" -eq 1 ]; then bash "$release/rollback.sh"; fi; exit "$status"; }
trap on_error ERR
docker tag "ltdata-frontend:filtered-position-$short" ltdata-frontend:latest
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-backend-1 ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/backend-containers-after.txt"
cmp "$release/backend-containers-before.txt" "$release/backend-containers-after.txt"
test "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy
docker exec -i ltdata-backend-1 python - < "$release/production-state.py" > "$release/data-after-switch.json"
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Image}} {{.State.Status}} {{.RestartCount}}' > "$release/after-containers.txt"
cat "$release/after-containers.txt"

echo RELEASE_SWITCHED_AWAITING_READONLY_VERIFICATION
read -r verification
test "$verification" = VERIFIED
