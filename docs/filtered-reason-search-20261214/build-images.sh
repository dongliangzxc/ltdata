#!/bin/bash
set -euo pipefail
release=/tmp/luotu-filtered-reason-search-20261214
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
revision=$(field revision);short=${revision:0:7}
cd /root/luotu/ltdata
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
git worktree add --detach "$release/source" "$revision"
source="$release/source"
python3 "$source/docs/filtered-reason-search-20261214/verify-package.py" "$release"
docker build --build-arg BASE_IMAGE="$(field base_api)" -f "$source/docs/filtered-reason-search-20261214/Dockerfile.api" -t "ltdata-api:filtered-reason-search-$short" "$source"
docker run --rm --network none --entrypoint python "ltdata-api:filtered-reason-search-$short" -c 'import pathlib,hashlib,json;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path("/app/app").rglob("*.py")}))' > "$release/api-image-manifest.json"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE_IMAGE="$(field base_frontend)" -f "$source/docs/filtered-reason-search-20261214/Dockerfile.frontend" -t "ltdata-frontend:filtered-reason-search-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:filtered-reason-search-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/frontend-image-manifest.txt"
python3 - "$release" <<'PY'
import json,sys,subprocess
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text());short=m['revision'][:7]
assert json.loads((p/'api-image-manifest.json').read_text())==json.loads((p/'api-candidate-manifest.json').read_text())
a={}
for line in (p/'frontend-image-manifest.txt').read_text().splitlines():
 sha,name=line.split(None,1);a[name.removeprefix('./')]=sha
assert a==json.loads((p/'frontend-manifest.json').read_text())
images={s:subprocess.check_output(['docker','image','inspect',f'ltdata-{s}:filtered-reason-search-{short}','--format','{{.Id}}'],text=True).strip() for s in ['api','frontend']}
(p/'candidate-images.json').write_text(json.dumps(images,indent=2));print(json.dumps(images))
PY
