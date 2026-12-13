import json,subprocess,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1]);phase=sys.argv[2]
def config(name):
 c=json.loads(subprocess.check_output(['docker','inspect',name]))[0]
 return {'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda m:m['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint'],'working_dir':c['Config']['WorkingDir']}
state={role:config(name) for role,name in [('backend','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]}
if phase=='before':(p/'config-before.json').write_text(json.dumps(state,indent=2))
else:assert state==json.loads((p/'config-before.json').read_text()),'Container configuration changed beyond expected images'
print('Configuration fingerprints verified')
