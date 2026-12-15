#!/bin/bash
set -euo pipefail
release=/tmp/luotu-sales-config-release-20261215
cd /root/luotu/ltdata
source="$release/source"
python3 - "$release" <<'PY'
import json,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text());c=json.loads((p/'candidate-images.json').read_text())
for key,name in [('api','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]:
 try:actual=subprocess.check_output(['docker','inspect',name,'--format','{{.Image}}'],text=True).strip()
 except subprocess.CalledProcessError:continue
 assert actual in {m['base_'+key],c[key]},'Another release owns '+name
PY
read_meta(){ python3 -c "import json;print(json.load(open('$release/release-meta.json'))['$1'])"; }
docker tag "$(read_meta base_api)" ltdata-backend:latest
docker tag "$(read_meta base_frontend)" ltdata-frontend:latest
docker tag "$(read_meta base_worker)" ltdata-worker:before-sales-config-20261215
export SALES_CONFIG_WORKER_IMAGE=ltdata-worker:before-sales-config-20261215
docker compose -f docker-compose.rds.yml -f "$source/docs/sales-config-release-20261215/worker-override.yml" up -d --no-build --no-deps backend clean-worker frontend
for i in $(seq 1 40); do if [ "$(docker inspect ltdata-backend-1 --format '{{.State.Health.Status}}')" = healthy ]; then echo ROLLBACK_HEALTHY; exit 0; fi; sleep 2; done
exit 1
