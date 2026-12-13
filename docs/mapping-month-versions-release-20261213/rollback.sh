#!/bin/bash
set -euo pipefail
release=/tmp/luotu-mapping-versions-release-20261213
cd /root/luotu/ltdata
python3 - "$release" <<'PY'
import json,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text());new=json.loads((p/'candidate-images.json').read_text())
for role,name in [('backend','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]:
 image=subprocess.check_output(['docker','inspect',name,'--format','{{.Image}}'],text=True).strip();allowed={m['base_images'][role],new[role]}
 if role=='backend':allowed.add(subprocess.check_output(['docker','image','inspect','ltdata-backend:rollback-mapping-versions-20261213','--format','{{.Id}}'],text=True).strip())
 assert image in allowed,'Another release changed '+role+'; refuse rollback overwrite'
PY
has_period=$(docker compose -f docker-compose.rds.yml run --rm -T --no-deps backend python -c 'from sqlalchemy import inspect;from app.models.database import engine;print(int("data_period" in {c["name"] for c in inspect(engine).get_columns("item_url_mappings")}))')
if [ "$has_period" = 0 ];then
 read -r api worker front < <(python3 -c 'import json;m=json.load(open("/tmp/luotu-mapping-versions-release-20261213/release-meta.json"))["base_images"];print(m["backend"],m["worker"],m["frontend"])')
 docker tag "$api" ltdata-backend:latest
 docker tag "$front" ltdata-frontend:latest
 printf 'services:\n  clean-worker:\n    image: %s\n' "$worker" > "$release/before-migration-rollback.yml"
 docker compose -f docker-compose.rds.yml -f "$release/before-migration-rollback.yml" up -d --no-build --no-deps backend clean-worker frontend
 exit 0
fi
docker compose -f docker-compose.rds.yml stop -t 120 clean-worker
docker tag ltdata-backend:rollback-mapping-versions-20261213 ltdata-backend:latest
docker tag ltdata-frontend:before-mapping-versions-20261213 ltdata-frontend:latest
printf 'services:\n  backend:\n    command: ["python", "/app/monthly-readonly.py"]\n' > "$release/readonly-override.yml"
docker compose -f docker-compose.rds.yml -f "$release/readonly-override.yml" up -d --no-build --no-deps backend frontend
# Never downgrade p92 or discard monthly history. Keep the old worker stopped.
