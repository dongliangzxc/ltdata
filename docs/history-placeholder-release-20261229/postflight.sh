set -euo pipefail
rev=$(cat "$O/revision.txt")
test "$(git ls-remote origin refs/heads/main | cut -f1)" = "$rev"
ssh -o BatchMode=yes -o ConnectTimeout=15 root@39.107.251.184 'cd /root/luotu/ltdata && test -z "$(git diff HEAD --name-only)" && git rev-parse HEAD && docker ps --format "{{.Names}} {{.Status}}" | grep ltdata' > "$O/production.log"
test "$(head -1 "$O/production.log")" = "$rev"
ssh -o BatchMode=yes root@39.107.251.184 'docker exec -i ltdata-backend-1 python -' < docs/monthly-report-release-20261228/state.py > "$O/postflight.json"
ssh -o BatchMode=yes root@39.107.251.184 'python3 -' < docs/review-fields-20261220/verify-config.py > "$O/production-containers.json"
python3 - <<'PY' | tee -a "$O/production.log"
import os,json
from pathlib import Path
o=Path(os.environ['O'])
def load(name):return json.loads((o/(name+'.json')).read_text())
post,meta,pre=load('postflight'),load('meta'),load('recheck')
assert post['runtime']==meta['runtime']
assert post['revision']==pre['revision']
print('Runtime digests OK. Schema unchanged:',post['revision'],'queued:',post['queued'],'active unchanged:',post['active']==pre['active'])
c=load('production-containers')
assert c['ltdata-backend-1']['health']=='healthy'
assert c['ltdata-backend-1']['image']==c['ltdata-clean-worker-1']['image']
for name,container in c.items():
    assert container['restarts']==0 and container['status']=='running'
    print(name,container['status'],container['restarts'],'restarts')
print('Production OK')
PY
cat "$O/production.log"
