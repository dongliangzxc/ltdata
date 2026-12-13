#!/bin/bash
set -euo pipefail
release=/tmp/luotu-dispatch-coverage-release-20261213
cd /root/luotu/ltdata
# Never overwrite another publisher's containers.
python3 - "$release" <<'PY'
import json,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);old=json.loads((p/'release-meta.json').read_text());new=json.loads((p/'candidate-images.json').read_text())
for role in ['backend','frontend']:
 actual=subprocess.check_output(['docker','inspect','ltdata-'+role+'-1','--format','{{.Image}}'],text=True).strip()
 assert actual in [old['base_'+role],new[role]],'Another release owns '+role
PY
docker tag ltdata-backend:before-dispatch-coverage-20261213 ltdata-backend:latest
docker tag ltdata-frontend:before-dispatch-coverage-20261213 ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend frontend
