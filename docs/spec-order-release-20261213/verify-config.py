"""Compare semantic container configuration; Docker mount-list order is immaterial."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

p=Path(sys.argv[1])
a=json.loads((p/'config-before.json').read_text())
a['mounts']=sorted(a['mounts'],key=lambda m:m['Destination'])
c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
b={'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
result={key:a[key]==b[key] for key in a}
(p/'config-verification.json').write_text(json.dumps(result,indent=2))
assert all(result.values()), result
print('Backend environment, mount destinations, command and entrypoint are preserved')
