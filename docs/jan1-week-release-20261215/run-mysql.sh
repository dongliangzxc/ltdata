#!/bin/bash
# Isolated repeatable rehearsal, intended for a Docker host; never production DBs.
set -euo pipefail
source=$(cd "$(dirname "$0")/../.." && pwd)
release=${QA_RELEASE_DIR:?Set QA_RELEASE_DIR to the release evidence directory}
qa_root=$(mktemp -d /tmp/luotu-jan1-mysql-repeat.XXXXXX)
qa_name=luotu-jan1-mysql-repeat-$$
api_base=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["base_api"])' "$release/release-meta.json")
worker_base=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["base_worker"])' "$release/release-meta.json")
cleanup(){ docker rm -f "$qa_name" "$qa_name-source" >/dev/null 2>&1 || true;rm -rf "$qa_root"; }
trap cleanup EXIT
mkdir -p "$qa_root/api" "$qa_root/worker"
cp -a "$source/backend/app" "$qa_root/api/app"
docker create --name "$qa_name-source" --network none "$worker_base" >/dev/null
docker cp "$qa_name-source:/app/app" "$qa_root/worker/app"
docker rm "$qa_name-source" >/dev/null
cp -a "$source/docs/jan1-week-release-20261215/worker-patch/app/." "$qa_root/worker/app/"
cp "$source/backend/alembic/versions/p93a1b2c3d4e5_jan1_year_weeks.py" "$qa_root/migration.py"
cp "$source/docs/jan1-week-release-20261215/mysql-rehearsal.py" "$qa_root/mysql-rehearsal.py"
docker run -d --name "$qa_name" --network none -e MYSQL_ROOT_PASSWORD=Jan1DisposableQA123 mysql:8.0.36 --skip-log-bin >/dev/null
ready=0
for i in $(seq 1 60);do if docker exec "$qa_name" sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysqladmin ping -uroot --silent' >/dev/null 2>&1;then ready=1;break;fi;sleep 1;done
test "$ready" -eq 1
for role in api worker;do
 image=$api_base;if [ "$role" = worker ];then image=$worker_base;fi
 docker run --rm --network "container:$qa_name" -v "$qa_root:/qa:ro" -w /qa \
  -e PYTHONPATH="/qa/$role" -e "DATABASE_URL=mysql+pymysql://root:Jan1DisposableQA123@127.0.0.1/jan1_qa_$role" \
  -e "ANALYTICS_DATABASE_URL=mysql+pymysql://root:Jan1DisposableQA123@127.0.0.1/jan1_qa_${role}_analytics" \
  -e UPLOAD_DIR=/tmp/qa-uploads -e EXPORT_DIR=/tmp/qa-exports -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false \
  --entrypoint python "$image" /qa/mysql-rehearsal.py
done
