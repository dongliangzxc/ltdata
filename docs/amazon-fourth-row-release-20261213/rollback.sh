#!/bin/bash
set -euo pipefail
cd /root/luotu/ltdata
docker tag ltdata-backend:before-amazon-fourth-row-20261213 ltdata-backend:latest
docker tag ltdata-frontend:before-amazon-fourth-row-20261213 ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend frontend
