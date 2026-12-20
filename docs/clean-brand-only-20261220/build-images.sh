#!/bin/bash
set -euo pipefail
umask 022
release=/tmp/luotu-clean-brand-only-20261220
cd /root/luotu/ltdata
read_meta(){ python3 -c "import json;print(json.load(open('$release/release-meta.json'))['$1'])"; }
revision=$(read_meta revision)
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
mkdir "$release/source"
git archive "$revision" | tar -x -C "$release/source"
source="$release/source"
python3 "$source/docs/clean-brand-only-20261220/verify-package.py" "$release"
short=${revision:0:7}
docker build --build-arg BASE_IMAGE="$(read_meta base_api)" -f "$source/docs/clean-brand-only-20261220/Dockerfile.api" -t "ltdata-api:clean-brand-only-$short" "$source"
docker run --rm --network none --entrypoint python "ltdata-api:clean-brand-only-$short" -c 'import pathlib,hashlib,json;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path("/app/app").rglob("*.py")}))' > "$release/api-image-manifest.json"
docker run --rm --network none --entrypoint python "ltdata-api:clean-brand-only-$short" -c 'from app.api.models_api import create_model,update_model; import inspect; assert inspect.signature(create_model).parameters["clean_job_id"].default is None; assert "clean_job_id" not in inspect.signature(update_model).parameters; print("Model creation route verified")'
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE_IMAGE="$(read_meta base_frontend)" -f "$source/docs/clean-brand-only-20261220/Dockerfile.frontend" -t "ltdata-frontend:clean-brand-only-$short" "$release/frontend-build"
docker run --rm --network none --user nginx --entrypoint sh "ltdata-frontend:clean-brand-only-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/frontend-image-manifest.txt"
python3 - "$release" <<'PY'
import json,sys,subprocess
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text());short=m['revision'][:7]
assert json.loads((p/'api-image-manifest.json').read_text())==json.loads((p/'api-candidate-manifest.json').read_text())
f={}
for line in (p/'frontend-image-manifest.txt').read_text().splitlines():
 sha,name=line.split(None,1);f[name.removeprefix('./')]=sha
assert f==json.loads((p/'frontend-manifest.json').read_text())
images={k:subprocess.check_output(['docker','image','inspect',f'ltdata-{n}:clean-brand-only-{short}','--format','{{.Id}}'],text=True).strip() for k,n in [('api','api'),('frontend','frontend')]}
images['worker']=m['base_worker'];(p/'candidate-images.json').write_text(json.dumps(images,indent=2));print(images)
PY
