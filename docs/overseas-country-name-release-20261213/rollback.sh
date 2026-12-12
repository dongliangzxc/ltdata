#!/bin/bash
set -euo pipefail
cd /root/luotu/ltdata
docker tag ltdata-frontend:before-overseas-country-name-20261213 ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
docker exec ltdata-frontend-1 nginx -t
