#!/bin/bash
set -euo pipefail
cd /root/luotu/ltdata
release=/tmp/luotu-exchange-rates-release-20261213
old_api=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-exchange-rates-release-20261213/release-meta.json"))["base_backend"])')
old_web=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-exchange-rates-release-20261213/release-meta.json"))["base_frontend"])')
docker tag "$old_api" ltdata-backend:latest
docker tag "$old_web" ltdata-frontend:latest
if [ "$(docker inspect ltdata-backend-1 --format '{{.Image}}')" != "$old_api" ]; then docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend; fi
if [ "$(docker inspect ltdata-frontend-1 --format '{{.Image}}')" != "$old_web" ]; then docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend; fi
printf '%s\n' 'Previous application restored. Additive p89 table and all uploaded FX data are retained; no database downgrade.'
