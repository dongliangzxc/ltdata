#!/bin/bash
set -euo pipefail
release=/tmp/luotu-batch-model-options-release-20261214
cd /root/luotu/ltdata
python3 - "$release" <<'PY'
import json,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);old=json.loads((p/'release-meta.json').read_text());new=json.loads((p/'candidate-images.json').read_text())
actual=subprocess.check_output(['docker','inspect','ltdata-frontend-1','--format','{{.Image}}'],text=True).strip()
assert actual in [old['base_frontend'],new['frontend']],'Another release owns frontend'
PY
docker tag ltdata-frontend:before-batch-model-options-release-20261214 ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps frontend
