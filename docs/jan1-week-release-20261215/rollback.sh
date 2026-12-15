#!/bin/bash
set -euo pipefail
release=/tmp/luotu-jan1-week-release-20261215
source="$release/source"
field(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/release-meta.json" "$1"; }
cd /root/luotu/ltdata
for pair in 'api ltdata-backend-1 backend ltdata-backend' 'worker ltdata-clean-worker-1 clean-worker ltdata-worker' 'frontend ltdata-frontend-1 frontend ltdata-frontend';do
 read -r key container service tag <<< "$pair"
 current=$(docker inspect "$container" --format '{{.Image}}');candidate=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$release/candidate-images.json" "$key");base=$(field "base_$key")
 if [ "$current" != "$candidate" ] && [ "$current" != "$base" ];then echo "Refusing to overwrite another release: $container" >&2;exit 1;fi
 docker tag "$base" "$tag:jan1-rollback"
 if [ "$service" = clean-worker ];then
  printf 'services:\n  clean-worker:\n    image: %s\n' "$tag:jan1-rollback" > "$release/rollback-worker.yml"
  docker compose -f docker-compose.rds.yml -f "$release/rollback-worker.yml" up -d --no-build --no-deps clean-worker
 else
  docker tag "$base" "$tag:latest"
  docker compose -f docker-compose.rds.yml up -d --no-build --no-deps "$service"
 fi
done
healthy=0
for i in $(seq 1 45);do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ];then healthy=1;break;fi;sleep 2;done
test "$healthy" -eq 1
python3 "$source/docs/jan1-week-release-20261215/maintenance.py" disable
# INT is backward-compatible; never automatically shrink live period values.
echo JAN1_IMAGES_ROLLED_BACK_DATABASE_WIDTH_RETAINED
