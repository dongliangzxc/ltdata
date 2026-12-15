#!/bin/bash
set -euo pipefail
release=/tmp/luotu-create-model-layout-release-20261215
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
revision=$(field revision);short=${revision:0:7}
cd /root/luotu/ltdata
git fetch origin main
git merge-base --is-ancestor "$revision" origin/main
if [ -d "$release/source" ];then
 test "$(git -C "$release/source" rev-parse HEAD)" = "$revision"
else
 git worktree add --detach "$release/source" "$revision"
fi
source="$release/source"
python3 "$source/docs/create-model-layout-release-20261215/verify-package.py" "$release"
mkdir -p "$release/frontend-build"
find "$release/frontend-build" -mindepth 1 -delete
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE_IMAGE="$(field base_frontend)" -f "$source/docs/create-model-layout-release-20261215/Dockerfile.frontend" -t "ltdata-frontend:create-model-layout-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:create-model-layout-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/frontend-image-manifest.txt"
python3 - "$release" <<'PY'
import json,sys,subprocess
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text());actual={}
for line in (p/'frontend-image-manifest.txt').read_text().splitlines():
 sha,name=line.split(None,1);actual[name.removeprefix('./')]=sha
assert actual==json.loads((p/'frontend-manifest.json').read_text())
image=subprocess.check_output(['docker','image','inspect','ltdata-frontend:create-model-layout-'+m['revision'][:7],'--format','{{.Id}}'],text=True).strip()
(p/'candidate-images.json').write_text(json.dumps({'frontend':image},indent=2));print('All candidate image assets match the tested build:',image)
PY
