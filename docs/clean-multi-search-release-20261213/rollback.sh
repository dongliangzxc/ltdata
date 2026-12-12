#!/bin/bash
set -euo pipefail
cd /root/luotu/ltdata
release=/tmp/luotu-clean-multi-search-release-20261213
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
old_api=$(field base_backend)
old_web=$(field base_frontend)
docker tag "$old_api" ltdata-backend:latest
docker tag "$old_web" ltdata-frontend:latest
if [ "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" != "$old_api" ]; then
  docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend
fi
if [ "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" != "$old_web" ]; then
  docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
fi
echo 'Previous API/frontend images restored; no worker change or database migration.'
