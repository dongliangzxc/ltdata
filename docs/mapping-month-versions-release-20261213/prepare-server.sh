#!/bin/bash
set -euo pipefail
release=/tmp/luotu-mapping-versions-release-20261213
cd /root/luotu/ltdata
revision=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-mapping-versions-release-20261213/release-meta.json"))["revision"])')
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
if [ ! -e "$release/checkout/.git" ];then git worktree add --detach "$release/checkout" "$revision";fi
test "$(git -C "$release/checkout" rev-parse HEAD)" = "$revision"
cd "$release/checkout"
python3 - "$release" <<'PYCHECK'
import json,hashlib,sys,shutil
from pathlib import Path
p=Path(sys.argv[1]);meta=json.loads((p/'release-meta.json').read_text())
for name,sha in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==sha,name
context=p/'backend-build'
for name in json.loads((p/'source-manifest.json').read_text()):
 if name.startswith('backend/app/') or name.startswith('backend/alembic/') or name.startswith('docs/mapping-month-versions-release-20261213/'):
  dst=context/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(name,dst)
shutil.copy2(p/'worker-candidate-manifest.json',context/'worker-candidate-manifest.json')
print('Git sources and exact tested inputs verified')
PYCHECK
read -r old_api old_worker old_front < <(python3 -c 'import json;m=json.load(open("/tmp/luotu-mapping-versions-release-20261213/release-meta.json"));print(m["base_images"]["backend"],m["base_images"]["worker"],m["base_images"]["frontend"])')
if [ "$(docker image inspect "$old_worker" --format '{{len .RootFS.Layers}}')" -lt 100 ];then
 docker tag "$old_worker" ltdata-worker:mapping-versions-flat-base-20261213
 printf '{"used_original_immutable_base":true}\n' > "$release/worker-flatten.json"
else
 python3 docs/mapping-month-versions-release-20261213/flatten-base.py "$old_worker" ltdata-worker:mapping-versions-flat-base-20261213 "$release/worker-baseline-manifest.json" > "$release/worker-flatten.json"
fi
short=${revision:0:7}
docker build --build-arg BASE="$old_api" -f docs/mapping-month-versions-release-20261213/Dockerfile.backend -t "ltdata-backend:mapping-versions-$short" "$release/backend-build"
docker build --build-arg BASE=ltdata-worker:mapping-versions-flat-base-20261213 -f docs/mapping-month-versions-release-20261213/Dockerfile.worker -t "ltdata-worker:mapping-versions-$short" "$release/backend-build"
docker build --build-arg BASE="$old_api" -f docs/mapping-month-versions-release-20261213/Dockerfile.rollback -t ltdata-backend:rollback-mapping-versions-20261213 "$release/backend-build"
docker build --build-arg BASE=ltdata-worker:mapping-versions-flat-base-20261213 -f docs/mapping-month-versions-release-20261213/Dockerfile.rollback -t ltdata-worker:rollback-mapping-versions-20261213 "$release/backend-build"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE="$old_front" -f "$PWD/docs/mapping-month-versions-release-20261213/Dockerfile.frontend" -t "ltdata-frontend:mapping-versions-$short" "$release/frontend-build"
python3 docs/mapping-month-versions-release-20261213/verify-images.py "$release"
bash docs/mapping-month-versions-release-20261213/mysql-check.sh "ltdata-backend:mapping-versions-$short" "ltdata-worker:mapping-versions-$short" "$old_api" > "$release/mysql-check.log" 2>&1
cat "$release/mysql-check.log"
