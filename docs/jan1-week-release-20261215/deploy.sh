#!/bin/bash
set -euo pipefail
test "${JAN1_LOCK_HELD:-}" = 1
flock -n 9
release=/tmp/luotu-jan1-week-release-20261215
exec > >(tee "$release/deploy-console.log") 2>&1
source="$release/source"
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
revision=$(field revision)
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = "$(field base_revision)"
test -z "$(git diff HEAD --name-only)"
python3 "$source/docs/jan1-week-release-20261215/verify-package.py" "$release"
python3 "$source/docs/jan1-week-release-20261215/verify-config.py" > "$release/config-before-switch.json"
for pair in 'api ltdata-backend-1' 'worker ltdata-clean-worker-1' 'frontend ltdata-frontend-1';do
 read -r key container <<< "$pair";test "$(docker inspect "$container" --format '{{.Image}}')" = "$(field base_$key)"
done
git fetch origin main
git merge-base --is-ancestor "$revision" origin/main
git merge --ff-only "$revision"
maintenance=0;switched=0;verified=0;worker_stopped=0
cleanup(){ status=$?;trap - EXIT;if [ "$verified" -ne 1 ];then
 if [ "$switched" -eq 1 ];then bash "$source/docs/jan1-week-release-20261215/rollback.sh" || status=1
 else
  if [ "$worker_stopped" -eq 1 ];then docker start ltdata-clean-worker-1 || status=1;fi
  if [ "$maintenance" -eq 1 ];then python3 "$source/docs/jan1-week-release-20261215/maintenance.py" disable || status=1;fi
 fi
fi;exit "$status"; }
trap cleanup EXIT
maintenance=1
python3 "$source/docs/jan1-week-release-20261215/maintenance.py" enable
# Reloaded workers need time to retire before checking in-flight operations.
sleep 3
docker exec -i ltdata-backend-1 python - < "$source/docs/jan1-week-release-20261215/production-state.py" > "$release/data-before-switch.json"
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);s=json.loads((p/'data-before-switch.json').read_text());assert s['revision']=='p92a1b2c3d4e5';assert s['runtime_hashes']==json.loads((p/'api-baseline-manifest.json').read_text())
for name,ids in s['active_ids'].items():assert ids=={'DispatchRedispatchJob':[40],'DispatchBatch':[688,708,741]}.get(name,[]),(name,ids)
PY
docker stop -t 120 ltdata-clean-worker-1
worker_stopped=1
for pair in 'api ltdata-backend' 'worker ltdata-worker' 'frontend ltdata-frontend';do read -r key tag <<< "$pair";docker tag "$(field base_$key)" "$tag:before-jan1-week-20261215";done
python3 "$source/docs/jan1-week-release-20261215/migrate.py" | tee "$release/migration.log"
switched=1
docker tag "$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["api"])' "$release/candidate-images.json")" ltdata-backend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
healthy=0
for i in $(seq 1 60);do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ];then healthy=1;break;fi;sleep 2;done
test "$healthy" -eq 1
python3 - "$release" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]);images=json.loads((p/'candidate-images.json').read_text());(p/'worker-override.yml').write_text('services:\n  clean-worker:\n    image: '+images['worker']+'\n')
PY
docker compose -f docker-compose.rds.yml -f "$release/worker-override.yml" up -d --no-build --no-deps clean-worker
docker tag "$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["frontend"])' "$release/candidate-images.json")" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
docker exec ltdata-frontend-1 wget -q -O /dev/null http://127.0.0.1/
python3 "$source/docs/jan1-week-release-20261215/verify-config.py" > "$release/config-after-switch.json"
docker exec -i ltdata-backend-1 python - < "$source/docs/jan1-week-release-20261215/production-state.py" > "$release/data-after-switch.json"
python3 "$source/docs/jan1-week-release-20261215/verify-switch.py" "$release"
echo JAN1_SWITCH_READY_FOR_READ_ONLY_VERIFICATION
read -r verification
test "$verification" = VERIFIED
python3 "$source/docs/jan1-week-release-20261215/maintenance.py" disable
maintenance=0
python3 "$source/docs/jan1-week-release-20261215/verify-config.py" > "$release/config-final.json"
test -z "$(git diff HEAD --name-only)"
verified=1
echo JAN1_VERIFIED_WRITES_RESTORED
