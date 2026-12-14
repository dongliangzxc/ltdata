#!/bin/bash
set -euo pipefail
release=/tmp/luotu-filtered-recovery-release-20261214
cd /root/luotu/ltdata
read_meta(){ python3 -c "import json;print(json.load(open('$release/release-meta.json'))['$1'])"; }
revision=$(read_meta revision)
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
git worktree add --detach "$release/source" "$revision"
source="$release/source"
python3 "$source/docs/filtered-recovery-release-20261214/verify-package.py" "$release"
short=${revision:0:7}
for service in api worker; do
 old=$(read_meta "base_$service")
 docker build --build-arg BASE_IMAGE="$old" -f "$source/docs/filtered-recovery-release-20261214/Dockerfile.$service" -t "ltdata-$service:filtered-recovery-$short" "$source"
 docker run --rm --network none --entrypoint python "ltdata-$service:filtered-recovery-$short" -c 'import pathlib,hashlib,json;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path("/app/app").rglob("*.py")}))' > "$release/$service-image-manifest.json"
done
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE_IMAGE="$(read_meta base_frontend)" -f "$source/docs/filtered-recovery-release-20261214/Dockerfile.frontend" -t "ltdata-frontend:filtered-recovery-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:filtered-recovery-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/frontend-image-manifest.txt"
python3 - "$release" <<'PY'
import json,sys,subprocess
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text());short=m['revision'][:7];images={}
for service in ['api','worker']:
 assert json.loads((p/f'{service}-image-manifest.json').read_text())==json.loads((p/f'{service}-candidate-manifest.json').read_text()),service
 images[service]=subprocess.check_output(['docker','image','inspect',f'ltdata-{service}:filtered-recovery-{short}','--format','{{.Id}}'],text=True).strip()
a={}
for line in (p/'frontend-image-manifest.txt').read_text().splitlines():
 sha,name=line.split(None,1);a[name.removeprefix('./')]=sha
assert a==json.loads((p/'frontend-manifest.json').read_text())
images['frontend']=subprocess.check_output(['docker','image','inspect',f'ltdata-frontend:filtered-recovery-{short}','--format','{{.Id}}'],text=True).strip()
(p/'candidate-images.json').write_text(json.dumps(images,indent=2));print(json.dumps(images))
PY
