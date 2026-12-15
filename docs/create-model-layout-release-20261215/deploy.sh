#!/bin/bash
set -euo pipefail
if [ "${CREATE_MODEL_LAYOUT_LOCK_HELD:-0}" != 1 ];then
 exec 9>/tmp/luotu-production-release.lock
 flock -n 9
fi
release=/tmp/luotu-create-model-layout-release-20261215
source="$release/source"
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
revision=$(field revision);short=${revision:0:7}
cd /root/luotu/ltdata
current_revision=$(git rev-parse HEAD)
test "$current_revision" = "$(field base_revision)" || test "$current_revision" = "$revision"
test -z "$(git diff HEAD --name-only)"
for pair in 'api ltdata-backend-1' 'worker ltdata-clean-worker-1' 'frontend ltdata-frontend-1';do
 read -r service container <<< "$pair"
 test "$(docker inspect "$container" --format '{{.Image}}')" = "$(field base_$service)"
done
python3 "$source/docs/create-model-layout-release-20261215/verify-package.py" "$release"
python3 "$source/docs/create-model-layout-release-20261215/verify-config.py" > "$release/config-before-switch.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/create-model-layout-release-20261215/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);config=json.loads((p/'config-before-switch.json').read_text());assert all(c['status']=='running' for c in config.values()) and config['ltdata-backend-1']['health']=='healthy';s=json.loads((p/'data-before-switch.json').read_text());assert s['runtime_hashes']==json.loads((p/'api-manifest.json').read_text());assert s['revision']==json.loads((p/'release-meta.json').read_text())['base_database_revision']
PY
git fetch origin main
git merge-base --is-ancestor "$revision" origin/main
git merge --ff-only "$revision"
docker tag "$(field base_frontend)" ltdata-frontend:before-create-model-layout-20261215
switched=0;verified=0
cleanup(){ status=$?;trap - EXIT;if [ "$switched" -eq 1 ] && [ "$verified" -ne 1 ];then bash "$source/docs/create-model-layout-release-20261215/rollback.sh" || status=1;fi;exit "$status"; }
trap cleanup EXIT
switched=1
docker tag "ltdata-frontend:create-model-layout-$short" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
python3 "$source/docs/create-model-layout-release-20261215/verify-config.py" > "$release/config-after-switch.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/create-model-layout-release-20261215/production-state.py" > "$release/data-after-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);b=json.loads((p/'config-before-switch.json').read_text());a=json.loads((p/'config-after-switch.json').read_text())
for name in ['ltdata-backend-1','ltdata-clean-worker-1']:assert b[name]==a[name],name
name='ltdata-frontend-1';assert a[name]['fingerprint']==b[name]['fingerprint'];assert a[name]['image']==json.loads((p/'candidate-images.json').read_text())['frontend'];assert a[name]['status']=='running' and a[name]['restarts']==0
s=json.loads((p/'data-after-switch.json').read_text());assert s['runtime_hashes']==json.loads((p/'api-manifest.json').read_text());assert s['revision']==json.loads((p/'release-meta.json').read_text())['base_database_revision']
print('Frontend switched; API, worker and schema remain unchanged')
PY
echo RELEASE_LOCK_HELD_AWAITING_VERIFICATION
read -r verification
test "$verification" = VERIFIED
verified=1
