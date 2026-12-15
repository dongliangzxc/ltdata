#!/bin/bash
set -euo pipefail
release=/tmp/luotu-create-model-layout-release-20261215
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
cd /root/luotu/ltdata
revision=$(field revision);short=${revision:0:7}
current=$(docker inspect ltdata-frontend-1 --format '{{.Image}}')
candidate=$(docker image inspect "ltdata-frontend:create-model-layout-$short" --format '{{.Id}}')
base=$(field base_frontend)
if [ "$current" = "$candidate" ];then
 docker tag "$base" ltdata-frontend:latest
 docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
elif [ "$current" != "$base" ];then
 echo 'Refusing to overwrite another release frontend' >&2;exit 1
fi
docker exec ltdata-frontend-1 nginx -t
