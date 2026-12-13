import json,hashlib,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);phase=sys.argv[2]
def config(name):
 c=json.loads(subprocess.check_output(['docker','inspect',name]))[0]
 return {'env_hash':hashlib.sha256(json.dumps(sorted(c['Config']['Env'])).encode()).hexdigest(),'mounts':sorted(c['Mounts'],key=lambda x:x['Destination']),'cmd':c['Config']['Cmd'],'entrypoint':c['Config']['Entrypoint']}
worker=json.loads(subprocess.check_output(['docker','inspect','ltdata-clean-worker-1']))[0]
actual={'backend':config('ltdata-backend-1'),'frontend':config('ltdata-frontend-1'),'worker':{'id':worker['Id'],'image':worker['Image']}}
if phase=='before':(p/'config-before.json').write_text(json.dumps(actual,indent=2))
else:assert actual==json.loads((p/'config-before.json').read_text()),'Configuration or worker changed'
print('Environment/mount/start command fingerprints and original worker verified:',phase)
