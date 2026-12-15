from pathlib import Path
import json,sys,subprocess
p=Path(sys.argv[1]);read=lambda n:json.loads((p/n).read_text())
before,after,images=read('config-before-switch.json'),read('config-after-switch.json'),read('candidate-images.json')
for key,name in [('api','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]:
 assert after[name]['fingerprint']==before[name]['fingerprint'],name
 assert after[name]['image']==images[key] and after[name]['status']=='running' and after[name]['restarts']==0,name
assert after['ltdata-backend-1']['health']=='healthy'
s=read('data-after-switch.json');assert s['revision']=='p93a1b2c3d4e5'
assert s['runtime_hashes']==read('api-candidate-manifest.json')
for name,value in s['week_columns'].items():assert value==['int','NO','0'],(name,value)
a=read('data-before-switch.json')
for name in a:
 if name not in ['revision','runtime_hashes','week_columns']:assert a[name]==s[name],name
command='import pathlib,json,hashlib;print(json.dumps({str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path("/app/app").rglob("*.py")}))'
w=json.loads(subprocess.check_output(['docker','exec','ltdata-clean-worker-1','python','-c',command],text=True));assert w==read('worker-candidate-manifest.json')
(p/'worker-after-manifest.json').write_text(json.dumps(w,indent=2))
print('3 images/configurations, API/worker source manifests, p93, four INT columns and finite business-state comparison passed')
