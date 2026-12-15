#!/bin/bash
set -euo pipefail
release=/tmp/luotu-jan1-week-release-20261215
exec > >(tee "$release/build-images.log") 2>&1
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
revision=$(field revision);short=${revision:0:7}
cd /root/luotu/ltdata
git fetch origin main
git merge-base --is-ancestor "$revision" origin/main
if [ -e "$release/source/.git" ];then test "$(git -C "$release/source" rev-parse HEAD)" = "$revision";else git worktree add --detach "$release/source" "$revision";fi
source="$release/source"
python3 "$source/docs/jan1-week-release-20261215/verify-package.py" "$release"
for service in api worker;do
 docker build --build-arg BASE_IMAGE="$(field base_$service)" -f "$source/docs/jan1-week-release-20261215/Dockerfile.$service" -t "ltdata-$service:jan1-week-$short" "$source"
 docker run --rm --network none --entrypoint python "ltdata-$service:jan1-week-$short" -c 'import pathlib,hashlib,json;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path("/app/app").rglob("*.py")}))' > "$release/$service-image-manifest.json"
done
for service in api worker;do
 docker run --rm --network none --entrypoint python "ltdata-$service:jan1-week-$short" -c 'import json;from app.services.data_period import normalize_week;assert normalize_week("2026/12/28")==202701;assert normalize_week("2027/1/4")==202702;assert normalize_week(2)==2;print(json.dumps({"calendar_import":"passed","examples":[202701,202702,2]}))' > "$release/$service-calendar-smoke.json"
done
docker run --rm --network none --entrypoint python "ltdata-api:jan1-week-$short" -c 'import hashlib,json;print(json.dumps({"migration_sha256":hashlib.sha256(open("/app/alembic/versions/p93a1b2c3d4e5_jan1_year_weeks.py","rb").read()).hexdigest()}))' > "$release/migration-image-hash.json"
mkdir -p "$release/frontend-build"
tar -xzf "$release/frontend-dist.tar.gz" -C "$release/frontend-build"
docker build --build-arg BASE_IMAGE="$(field base_frontend)" -f "$source/docs/jan1-week-release-20261215/Dockerfile.frontend" -t "ltdata-frontend:jan1-week-$short" "$release/frontend-build"
docker run --rm --network none --entrypoint sh "ltdata-frontend:jan1-week-$short" -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;' > "$release/frontend-image-manifest.txt"
python3 - "$release" <<'PY'
import json,sys,subprocess
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text());short=m['revision'][:7]
for service in ['api','worker']:assert json.loads((p/(service+'-image-manifest.json')).read_text())==json.loads((p/(service+'-candidate-manifest.json')).read_text())
a={}
for line in (p/'frontend-image-manifest.txt').read_text().splitlines():sha,name=line.split(None,1);a[name.removeprefix('./')]=sha
assert a==json.loads((p/'frontend-manifest.json').read_text())
assert json.loads((p/'migration-image-hash.json').read_text())['migration_sha256']==json.loads((p/'source-manifest.json').read_text())['backend/alembic/versions/p93a1b2c3d4e5_jan1_year_weeks.py']
images={s:subprocess.check_output(['docker','image','inspect',f'ltdata-{s}:jan1-week-{short}','--format','{{.Id}}'],text=True).strip() for s in ['api','worker','frontend']};(p/'candidate-images.json').write_text(json.dumps(images,indent=2));print(json.dumps(images))
PY
# Test the temporary write gate syntax before touching the live bind-mounted config.
python3 - "$source" "$release" <<'PY'
from pathlib import Path
import sys
s=Path(sys.argv[1]);p=Path(sys.argv[2]);text=(s/'nginx/default.conf').read_text().replace('server {\n','server {\n    if ($request_method !~ ^(GET|HEAD|OPTIONS)$) { return 503; }\n',1);(p/'maintenance-test.conf').write_text(text)
PY
docker run --rm --network ltdata_default -v "$release/maintenance-test.conf:/etc/nginx/conf.d/default.conf:ro" --entrypoint nginx "ltdata-frontend:jan1-week-$short" -t
