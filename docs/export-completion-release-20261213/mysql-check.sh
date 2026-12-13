#!/bin/bash
set -euo pipefail
image=$1
code=$(cd "$(dirname "$0")" && pwd)
network=export-completion-qa
cleanup(){ docker rm -f export-completion-mysql >/dev/null 2>&1 || true;docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name export-completion-mysql --network "$network" --memory 768m -e MYSQL_ROOT_PASSWORD=TemporaryExportCompletionOnly -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=export_completion_qa mysql:8.0.36 --performance-schema=OFF >/dev/null
ready=0
for i in $(seq 1 60);do if docker exec export-completion-mysql mysqladmin ping -uroot -pTemporaryExportCompletionOnly --silent >/dev/null 2>&1;then ready=1;break;fi;sleep 1;done
test "$ready" = 1
docker run --rm -i --network "$network" --entrypoint python -e DATABASE_URL=mysql+pymysql://root:TemporaryExportCompletionOnly@export-completion-mysql:3306/export_completion_qa -e ANALYTICS_DATABASE_URL=mysql+pymysql://root:TemporaryExportCompletionOnly@export-completion-mysql:3306/export_completion_qa -e SECRET_KEY=temporary-isolated-export-completion -e EXPORT_DIR=/tmp/qa-exports -e UPLOAD_DIR=/tmp/qa-uploads -e CLEAN_BACKGROUND_ENABLED=false -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false -e OPENCODE_API_KEY= "$image" - < "$code/mysql-check.py"
