#!/bin/bash
set -euo pipefail
image=$1
code=$(cd "$(dirname "$0")" && pwd)
network=history-placeholder-qa-$$
name=history-placeholder-db-$$
dbid=
password=$(openssl rand -hex 18)
docker network create --internal "$network" >/dev/null
cleanup(){
  if test -n "$dbid"; then docker rm -fv "$dbid" >/dev/null; fi
  docker network rm "$network" >/dev/null
}
trap cleanup EXIT
dbid=$(docker run -d --name "$name" --network "$network" --memory 768m --cpus=1 -e MYSQL_ROOT_PASSWORD="$password" -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=check_qa mysql:8.0.36 --performance-schema=OFF)
ready=0
for i in $(seq 1 80);do
 if docker exec "$dbid" mysql -h127.0.0.1 -uroot -p"$password" check_qa -e 'SELECT 1' >/dev/null 2>&1;then ready=1;break;fi
 sleep 1
done
test "$ready" = 1
url="mysql+pymysql://root:$password@$name:3306/check_qa"
docker run --rm -i --network "$network" --memory 1g --cpus=1 --entrypoint python \
  -e DATABASE_URL="$url" -e ANALYTICS_DATABASE_URL="$url" -e SECRET_KEY="$password" \
  -e EXPORT_DIR=/tmp/qa-exports -e UPLOAD_DIR=/tmp/qa-uploads -e CLEAN_BACKGROUND_ENABLED=false \
  -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false -e OPENCODE_API_KEY= "$image" - < "$code/mysql.py"
