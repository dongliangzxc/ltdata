#!/bin/bash
set -euo pipefail
cd /root/luotu/ltdata
docker tag ltdata-backend:before-dispatch-grants-20261210 ltdata-backend:latest
docker tag ltdata-frontend:before-dispatch-grants-20261210 ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend frontend
# Keep the nullable p87 field and any later grants; old code tolerates the additive column.
# No automatic downgrade or business-data deletion, and the clean worker stays running.
