#!/bin/bash
set -euo pipefail
if [ "${LUOTU_RELEASE_LOCK_HELD:-0}" = 1 ]; then
  test "$(readlink /proc/$$/fd/9)" = /tmp/luotu-production-release.lock
else
  exec 9>/tmp/luotu-production-release.lock
fi
flock -n 9
release=/tmp/luotu-overseas-country-name-release-20261213
cd /root/luotu/ltdata
revision=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-overseas-country-name-release-20261213/release-meta.json"))["revision"])')
branch=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-overseas-country-name-release-20261213/release-meta.json"))["branch"])')
short=${revision:0:7}
test "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" = sha256:3d9353ac2071cafbaef455950eeac15963de5397b5d5d20de77c9dcc32ddf72d
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = sha256:059a7d6fb4a6c9cd62d282bdeb787e3a9b851c8cdec6eee5b50b417e570c7bcd
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = sha256:76274db2dd6a10fdf5cd466ec17f03910dd2a1c6054053f1f931854d537be8c1
git pull --ff-only origin main
test "$(git rev-parse HEAD)" = "$revision"
git fetch origin "$branch"
test "$(git rev-parse FETCH_HEAD)" = "$revision"
git worktree add --detach "$release/source" "$revision"
python3 - "$release" <<'PY'
import json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1]);source=p/'source'
for name,h in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==h,name
print('Fetched committed release sources match tested candidate')
PY
docker compose -f docker-compose.rds.yml config --quiet
docker inspect ltdata-backend-1 ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/backend-containers-before.txt"
docker tag sha256:3d9353ac2071cafbaef455950eeac15963de5397b5d5d20de77c9dcc32ddf72d ltdata-frontend:before-overseas-country-name-20261213
mkdir -p "$release/build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/build"
cp "$release/source/docs/overseas-country-name-release-20261213/Dockerfile.frontend" "$release/build/Dockerfile"
docker build -t "ltdata-frontend:overseas-country-name-$short" "$release/build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:overseas-country-name-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image-asset-hashes.txt"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);actual={}
for line in (p/'image-asset-hashes.txt').read_text().splitlines():
 sha,name=line.split(None,1);actual[name.removeprefix('./')]=sha
assert actual==json.loads((p/'frontend-manifest.json').read_text())
PY
docker exec -i ltdata-backend-1 python - < "$release/source/docs/overseas-country-name-release-20261213/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);a=json.loads((p/'data-before-prepare.json').read_text());b=json.loads((p/'data-before-switch.json').read_text())
assert a['revision']==b['revision']
assert a['runtime_hashes']==b['runtime_hashes']
print('Database revision and all running Python modules unchanged')
PY
switched=0
on_error(){ status=$?;if [ "$switched" -eq 1 ];then bash "$release/source/docs/overseas-country-name-release-20261213/rollback.sh";fi;exit "$status"; }
trap on_error ERR
docker tag "ltdata-frontend:overseas-country-name-$short" ltdata-frontend:latest
switched=1
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
docker inspect ltdata-backend-1 ltdata-clean-worker-1 --format '{{.Id}} {{.Image}}' > "$release/backend-containers-after.txt"
cmp "$release/backend-containers-before.txt" "$release/backend-containers-after.txt"
test "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy
docker exec -i ltdata-backend-1 python - < "$release/source/docs/overseas-country-name-release-20261213/production-state.py" > "$release/data-after-switch.json"
docker inspect ltdata-frontend-1 --format '{{.Image}}' > "$release/new-image.txt"
docker inspect ltdata-backend-1 ltdata-clean-worker-1 ltdata-frontend-1 --format '{{.Name}} {{.Image}} {{.State.Status}} {{.RestartCount}}'
