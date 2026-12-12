#!/bin/bash
set -euo pipefail
cd /root/luotu/ltdata
# Keep p88 and all saved sorting values. The old API is compatible with the extra column.
docker tag ltdata-backend:rollback-spec-order-20261213 ltdata-backend:latest
docker tag ltdata-frontend:before-spec-order-20261213 ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend frontend
