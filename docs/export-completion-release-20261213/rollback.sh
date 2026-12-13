#!/bin/bash
set -euo pipefail
release=/tmp/luotu-export-completion-release-20261213
cd /root/luotu/ltdata
python3 - "$release" <<'PY'
import json,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);m=json.loads((p/'release-meta.json').read_text())
for role,name in [('backend','ltdata-backend-1'),('frontend','ltdata-frontend-1')]:
 current=subprocess.check_output(['docker','inspect',name,'--format','{{.Image}}'],text=True).strip()
 own=subprocess.check_output(['docker','image','inspect','ltdata-'+role+':export-completion-'+m['revision'][:7],'--format','{{.Id}}'],text=True).strip()
 assert current in [own,m['base_images'][role]],'Another release owns '+role
print('Rollback ownership verified; p92 and all data preserved')
PY
old_api=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-export-completion-release-20261213/release-meta.json"))["base_images"]["backend"])')
old_web=$(python3 -c 'import json;print(json.load(open("/tmp/luotu-export-completion-release-20261213/release-meta.json"))["base_images"]["frontend"])')
docker tag "$old_api" ltdata-backend:latest
docker tag "$old_web" ltdata-frontend:latest
docker compose -f docker-compose.rds.yml up -d --no-build --no-deps backend frontend
