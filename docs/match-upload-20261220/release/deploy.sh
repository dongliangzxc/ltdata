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
d="$src/docs/match-upload-20261220/release"
prev="$src/docs/review-fields-20261220"
python3 "$d/verify.py" "$release" source
image_id(){ docker inspect -f '{{.Image}}' "$1"; }
api=$(image_id ltdata-backend-1)
web=$(image_id ltdata-frontend-1)
worker=$(image_id ltdata-clean-worker-1)
tag=match-upload-${revision:0:10}
docker build --build-arg BASE_IMAGE="$api" --target compatible -t "ltdata-backend:$tag-rollback" -f "$d/Dockerfile.api" "$src"
docker build --build-arg BASE_IMAGE="$api" --target candidate -t "ltdata-backend:$tag" -f "$d/Dockerfile.api" "$src"
docker build --build-arg BASE_IMAGE="$web" -t "ltdata-frontend:$tag" -f "$prev/Dockerfile.frontend" "$release/dist"
docker run --rm --network none --entrypoint python "ltdata-backend:$tag" -c 'from app.api.match_api import _sales_adjustment_error; from app.models.schemas import MatchResult; assert MatchResult.sales_coefficient.type.precision==14; assert not _sales_adjustment_error(10,1500,10); from alembic.config import Config; from alembic.script import ScriptDirectory; assert ScriptDirectory.from_config(Config("alembic.ini")).get_heads()==["sales_coeff_14_4"];print("API smoke passed")'
docker run --rm --network none --entrypoint python "ltdata-backend:$tag" -c 'import hashlib,json,pathlib;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for d in ("/app/app","/app/alembic/versions") for p in pathlib.Path(d).rglob("*.py")}))' > "$release/runtime.json"
python3 - "$release" <<'PY'
import sys,json
from pathlib import Path
p=Path(sys.argv[1])
assert json.loads((p/'meta.json').read_text())['runtime']==json.loads((p/'runtime.json').read_text())
PY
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
state(){ docker exec -i ltdata-backend-1 python - < "$d/state.py" > "$release/$1.json"; python3 "$d/verify.py" "$release" "$1"; }
healthy(){ for i in $(seq 1 70); do if test "$(docker inspect -f '{{.State.Health.Status}}' ltdata-backend-1)" = healthy;then return 0;fi;sleep 2; done;return 1; }
python3 "$prev/verify-config.py" > "$release/config-before.json"
state before
docker tag "$api" "ltdata-backend:$tag-original"
docker tag "$web" "ltdata-frontend:$tag-original"
# Use the repository's existing maintenance mechanism. Never narrow the column on rollback.
maintenance=0;switched=0;verified=0;migrated=0
cleanup(){
 status=$?
 trap - EXIT
 set +e
 if test "$verified" = 0; then
  echo "Deployment stopped, restoring previous services"
  docker tag "$web" ltdata-frontend:latest
  if test "$migrated" = 1;then docker tag "ltdata-backend:$tag-rollback" ltdata-backend:latest;else docker tag "$api" ltdata-backend:latest;fi
  if test "$switched" = 1;then
   compose up -d --no-build --no-deps backend
   healthy && echo ROLLBACK_API_HEALTHY
   compose up -d --no-build --no-deps frontend
  fi
 fi
 if test "$maintenance" = 1;then python3 "$d/maintenance.py" disable "$release" || status=1;fi
 exit "$status"
}
trap cleanup EXIT
maintenance=1
python3 "$d/maintenance.py" enable "$release"
state before
docker tag "ltdata-backend:$tag" ltdata-backend:latest
compose run --rm -T --no-deps --entrypoint python backend - < "$d/migrate.py"
migrated=1
switched=1
compose up -d --no-build --no-deps backend
healthy
docker tag "ltdata-frontend:$tag" ltdata-frontend:latest
compose up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
test "$(image_id ltdata-backend-1)" = "$(docker image inspect -f '{{.Id}}' "ltdata-backend:$tag")"
test "$(image_id ltdata-frontend-1)" = "$(docker image inspect -f '{{.Id}}' "ltdata-frontend:$tag")"
python3 "$prev/verify-config.py" > "$release/config-after.json"
state after
python3 - "$release" <<'PY'
import hashlib,sys,subprocess,json
from pathlib import Path
for key,digest in json.loads((Path(sys.argv[1])/'meta.json').read_text())['frontend'].items():
 data=subprocess.check_output(['docker','exec','ltdata-frontend-1','wget','-q','-O','-','http://127.0.0.1/'+key])
 assert hashlib.sha256(data).hexdigest()==digest,key
print('Static files OK')
PY
python3 "$d/maintenance.py" disable "$release"
maintenance=0
test -z "$(git diff HEAD --name-only)"
echo RELEASE_AWAITING_PUBLIC_CHECK
read -r -t 360 decision
test "$decision" = VERIFIED
git merge --ff-only "$revision"
test "$(git rev-parse HEAD)" = "$revision"
verified=1
echo "RELEASE_VERIFIED $revision"
