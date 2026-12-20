#!/bin/bash
# Run from the fetched commit with a private, digest-verified artifact directory.
set -euo pipefail
revision=$1
release=$2
base=bf8c1186cc6e37ae0c3086ad34922d9619c6e7dd
previous=sha256:95ceab47a06bf80c0bd5b033b0bb5933f0f4b1cc66c9016e5898f19fdb37d143
image="ltdata-frontend:model-brand-${revision:0:12}"
frontend=ltdata-frontend-1
cd /root/luotu/ltdata
exec 9>/tmp/luotu-production-release.lock
flock -n 9
test "$(git rev-parse HEAD)" = "$base"
test "$(git rev-parse "$revision^")" = "$base"
test -z "$(git diff HEAD --name-only)"
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
test "$(docker inspect "$frontend" --format '{{.Image}}')" = "$previous"
test "$(docker image inspect ltdata-frontend:latest --format '{{.Id}}')" = "$previous"
test "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy
test "$(docker inspect ltdata-clean-worker-1 --format '{{.State.Status}}')" = running
test "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" = sha256:f5aba07ebaec6cb43e433d89a5e7d212c4658f6963d39fb949bf0188c6cd8441
test "$(docker inspect ltdata-clean-worker-1 --format '{{.Image}}')" = sha256:5f1b153fefbe8726610c15264b0f203674eb5357afc311bc3ad41086f46b14dd
shared=docs/review-sales-20261220
python3 "$shared/verify-config.py" > "$release/before.json"
tar -xzf "$release/frontend.tar.gz" -C "$release"
docker build --build-arg BASE_IMAGE="$previous" -f "$shared/Dockerfile.frontend" -t "$image" "$release/dist" </dev/null
candidate=$(docker image inspect "$image" --format '{{.Id}}')
docker run --rm --network none --entrypoint sh "$image" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/image.txt"
python3 - "$release" <<'PY'
from pathlib import Path
import sys,json
p=Path(sys.argv[1])
hashes={name.removeprefix('./'):sha for sha,name in (row.split(None,1) for row in (p/'image.txt').read_text().splitlines())}
assert hashes==json.loads((p/'frontend-manifest.json').read_text())
print('All built image files match',len(hashes))
PY
git merge --ff-only "$revision"
test "$(git rev-parse HEAD)" = "$revision"
docker tag "$previous" ltdata-frontend:before-model-brand-20261220
verified=0
cleanup(){
  status=$?
  trap - EXIT
  if [ "$verified" -ne 1 ]; then
    echo "Public or service verification incomplete. Restoring prior frontend."
    current=$(docker inspect "$frontend" --format '{{.Image}}' 2>/dev/null || true)
    test -z "$current" || test "$current" = "$candidate" || test "$current" = "$previous" || exit 1
    test "$(docker image inspect ltdata-frontend:latest --format '{{.Id}}')" = "$candidate" || exit 1
    docker tag "$previous" ltdata-frontend:latest
    docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend </dev/null
    docker exec "$frontend" nginx -t
    exit 1
  fi
  exit "$status"
}
trap cleanup EXIT
docker tag "$candidate" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend </dev/null
docker exec "$frontend" nginx -t
docker exec -i ltdata-backend-1 python - < docs/model-brand-category-20261220/verify-brands.py
python3 "$shared/verify-config.py" > "$release/after.json"
python3 - "$release" "$candidate" <<'PY'
from pathlib import Path
import sys,json,subprocess,hashlib
p=Path(sys.argv[1])
for name,digest in json.loads((p/'frontend-manifest.json').read_text()).items():
    response=subprocess.check_output(['docker','exec','ltdata-frontend-1','wget','-q','-O','-','http://127.0.0.1/'+name])
    assert hashlib.sha256(response).hexdigest()==digest,name
before,after=[json.loads((p/n).read_text()) for n in ['before.json','after.json']]
for name in ['ltdata-backend-1','ltdata-clean-worker-1']:
    assert before[name]==after[name],name
f='ltdata-frontend-1'
assert before[f]['fingerprint']==after[f]['fingerprint']
assert after[f]['image']==sys.argv[2] and after[f]['status']=='running' and after[f]['restarts']==0
print('Nginx assets match. API and worker unchanged. Frontend',after[f]['image'])
PY
echo AWAIT_PUBLIC_CHECK
read -r -t 300 reply
test "$reply" = VERIFIED
verified=1
echo "VERIFIED $revision"
