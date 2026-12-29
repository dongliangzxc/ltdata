#!/bin/bash
set -euo pipefail
revision=$1
base=$2
release=$3
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = "$base"
test "$(git rev-parse "$revision"^)" = "$base"
test -z "$(git diff HEAD --name-only)"
src="$release/source"
mkdir "$src" "$release/dist"
git archive "$revision" | tar -x -C "$src"
tar -xzf "$release/frontend.tar.gz" -C "$release/dist"
d="$src/docs/history-placeholder-release-20261229"
prev="$src/docs/review-fields-20261220"
python3 "$src/docs/monthly-report-release-20261228/verify.py" "$release" source
image_id(){ docker inspect -f '{{.Image}}' "$1"; }
api=$(image_id ltdata-backend-1)
web=$(image_id ltdata-frontend-1)
worker=$(image_id ltdata-clean-worker-1)
tag=history-placeholder-${revision:0:10}
docker build --build-arg BASE_IMAGE="$api" -t "ltdata-backend:$tag" -f "$d/Dockerfile.api" "$src"
docker build --build-arg BASE_IMAGE="$web" -t "ltdata-frontend:$tag" -f "$prev/Dockerfile.frontend" "$release/dist"
docker run --rm --network none --entrypoint python "ltdata-backend:$tag" -c 'from app.main import app; from app.api.historical_api import _usable_model_value; from app.services.matcher import history_brand_references; assert _usable_model_value("无") is None and _usable_model_value("待补") is None and _usable_model_value("AIR900")=="AIR900"; print("API smoke passed")'
docker run --rm --network none --entrypoint python "ltdata-backend:$tag" -c 'import hashlib,json,pathlib;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for d in ("/app/app","/app/alembic/versions") for p in pathlib.Path(d).rglob("*.py")}))' > "$release/runtime.json"
python3 - "$release" <<'PY'
import sys,json
from pathlib import Path
p=Path(sys.argv[1])
assert json.loads((p/'meta.json').read_text())['runtime']==json.loads((p/'runtime.json').read_text())
PY
bash "$d/mysql.sh" "ltdata-backend:$tag"
exec 9>/tmp/luotu-production-release.lock
flock -n 9
git fetch origin main
test "$(git rev-parse origin/main)" = "$revision"
test "$(git rev-parse HEAD)" = "$base"
test -z "$(git diff HEAD --name-only)"
test "$(image_id ltdata-backend-1)" = "$api"
test "$(image_id ltdata-frontend-1)" = "$web"
test "$(image_id ltdata-clean-worker-1)" = "$worker"
compose(){ docker compose -f docker-compose.rds.yml "$@"; }
state(){ docker exec -i ltdata-backend-1 python - < "$src/docs/monthly-report-release-20261228/state.py" > "$release/$1.json"
  if test "$1" = before; then
    python3 - "$release" <<'CHECK'
import sys,json,pathlib
root=pathlib.Path(sys.argv[1])
s=json.loads((root/'before.json').read_text())
assert s['runtime']==json.loads((root/'meta.json').read_text())['base_runtime']
assert not s['queued'] and s['revision']=='monthly_reports_20261228'
for key,ids in s['active'].items():
    assert set(ids)<=set({'DispatchRedispatchJob':[40],'DispatchBatch':[688,708,741]}.get(key,[])),(key,ids)
CHECK
    docker exec ltdata-backend-1 python -c 'from app.models.database import SessionLocal
from app.models.monthly_reports import MonthlyRun
with SessionLocal() as db:
    assert db.query(MonthlyRun).filter_by(status="running").count()==0'
  else
    python3 "$src/docs/monthly-report-release-20261228/verify.py" "$release" "$1"
  fi
 }
healthy(){ for i in $(seq 1 70); do if test "$(docker inspect -f '{{.State.Health.Status}}' ltdata-backend-1)" = healthy;then return 0;fi;sleep 2; done;return 1; }
test "$(docker image inspect -f '{{.Id}}' ltdata-backend:latest)" = "$api"
test "$(docker image inspect -f '{{.Id}}' ltdata-frontend:latest)" = "$web"
python3 "$prev/verify-config.py" > "$release/config-before.json"
state before
docker tag "$api" "ltdata-backend:$tag-original"
docker tag "$web" "ltdata-frontend:$tag-original"
docker tag "$worker" "ltdata-worker:$tag-original"
rollback_worker(){ SALES_CONFIG_WORKER_IMAGE="ltdata-worker:$tag-original" docker compose -f docker-compose.rds.yml -f "$src/docs/sales-config-release-20261215/worker-override.yml" up -d --no-build --no-deps clean-worker; }
switched=0;verified=0
cleanup(){
 status=$?
 trap - EXIT
 set +e
 if test "$verified" = 0; then
  echo "Deployment stopped, restoring previous services"
  docker tag "$web" ltdata-frontend:latest
  docker tag "$api" ltdata-backend:latest
  if test "$switched" = 1;then
   compose up -d --no-build --no-deps backend
   healthy && echo ROLLBACK_API_HEALTHY
   rollback_worker
   compose up -d --force-recreate --no-build --no-deps frontend
  fi
 fi
 exit "$status"
}
trap cleanup EXIT
docker tag "ltdata-backend:$tag" ltdata-backend:latest
switched=1
compose stop clean-worker
compose up -d --no-build --no-deps backend
healthy
compose up -d --force-recreate --no-build --no-deps clean-worker
docker tag "ltdata-frontend:$tag" ltdata-frontend:latest
compose up -d --force-recreate --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
test "$(image_id ltdata-backend-1)" = "$(docker image inspect -f '{{.Id}}' "ltdata-backend:$tag")"
test "$(image_id ltdata-frontend-1)" = "$(docker image inspect -f '{{.Id}}' "ltdata-frontend:$tag")"
python3 "$prev/verify-config.py" > "$release/config-after.json"
state after
test "$(image_id ltdata-clean-worker-1)" = "$(image_id ltdata-backend-1)"
docker exec ltdata-clean-worker-1 python -c 'from app.services.matcher import _previous_edits, history_brand_references; from app.models.monthly_reports import MonthlyTemplate; print("Worker runtime OK")'
python3 - "$release" <<'PY'
import hashlib,sys,subprocess,json
from pathlib import Path
for key,digest in json.loads((Path(sys.argv[1])/'meta.json').read_text())['frontend'].items():
 data=subprocess.check_output(['docker','exec','ltdata-frontend-1','wget','-q','-O','-','http://127.0.0.1/'+key])
 assert hashlib.sha256(data).hexdigest()==digest,key
print('Static files OK')
PY
test -z "$(git diff HEAD --name-only)"
echo RELEASE_AWAITING_PUBLIC_CHECK
read -r -t 360 decision
test "$decision" = VERIFIED
state after
git merge --ff-only "$revision"
test "$(git rev-parse HEAD)" = "$revision"
verified=1
echo "RELEASE_VERIFIED $revision"
