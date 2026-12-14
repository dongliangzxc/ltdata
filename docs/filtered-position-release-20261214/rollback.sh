#!/bin/bash
set -euo pipefail
release=/tmp/luotu-filtered-position-release-20261214
base=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-filtered-position-release-20261214/release-meta.json"))["base_frontend_image"])')
current=$(docker inspect ltdata-frontend-1 --format '{{.Image}}')
expected=$(cat "$release/new-image.txt")
if [ "$current" != "$expected" ] && [ "$current" != "$base" ]; then echo 'Refusing to roll back a frontend owned by another release' >&2; exit 1; fi
cd /root/luotu/ltdata
docker tag ltdata-frontend:before-filtered-position-20261214 ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
