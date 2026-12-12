#!/bin/bash
set -euo pipefail
release=/tmp/luotu-mapping-month-release-20261213
cd /root/luotu/ltdata
python3 - "$release" <<'PYCAS'
import sys,json,subprocess
from pathlib import Path
p=Path(sys.argv[1]);base=json.loads((p/'release-meta.json').read_text())['base_images'];candidate=json.loads((p/'candidate-images.json').read_text())
for role,name,compat in [('backend','ltdata-backend-1','ltdata-backend:rollback-mapping-month-20261213'),('worker','ltdata-clean-worker-1','ltdata-worker:rollback-mapping-month-20261213'),('frontend','ltdata-frontend-1','ltdata-frontend:before-mapping-month-20261213')]:
 image=subprocess.check_output(['docker','inspect',name,'--format','{{.Image}}'],text=True).strip();old=subprocess.check_output(['docker','image','inspect',compat,'--format','{{.Id}}'],text=True).strip()
 assert image in {base[role],candidate[role],old},'Another release changed '+role+'; refuse to overwrite it'
print('Rollback ownership verified')
PYCAS
docker tag ltdata-backend:rollback-mapping-month-20261213 ltdata-backend:latest
docker tag ltdata-frontend:before-mapping-month-20261213 ltdata-frontend:latest
printf 'services:\n  clean-worker:\n    image: ltdata-worker:rollback-mapping-month-20261213\n' > "$release/worker-rollback.yml"
docker compose -f docker-compose.rds.yml -f "$release/worker-rollback.yml" up -d --no-build --no-deps backend
for i in $(seq 1 60); do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ];then break;fi;sleep 2;done
docker compose -f docker-compose.rds.yml -f "$release/worker-rollback.yml" up -d --no-build --no-deps clean-worker frontend
# Preserve p91 and all saved mode values. Never downgrade the production schema.
