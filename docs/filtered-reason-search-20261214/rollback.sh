#!/bin/bash
set -euo pipefail
release=/tmp/luotu-filtered-reason-search-20261214
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
cd /root/luotu/ltdata
short=$(field revision);short=${short:0:7}
for pair in 'api ltdata-backend-1' 'frontend ltdata-frontend-1'; do
 read -r service container <<< "$pair"
 current=$(docker inspect "$container" --format '{{.Image}}')
 candidate=$(docker image inspect "ltdata-$service:filtered-reason-search-$short" --format '{{.Id}}')
 base=$(field "base_$service")
 if [ "$current" = "$candidate" ]; then
  tag=ltdata-backend:latest;compose_service=backend
  if [ "$service" = frontend ]; then tag=ltdata-frontend:latest;compose_service=frontend;fi
  docker tag "$base" "$tag"
  docker compose -f docker-compose.rds.yml up -d --no-build --no-deps "$compose_service"
 elif [ "$current" != "$base" ]; then
  echo "Refusing to overwrite another release: $container" >&2;exit 1
 fi
done
