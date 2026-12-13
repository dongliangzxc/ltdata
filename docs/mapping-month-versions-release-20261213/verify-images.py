import json,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);meta=json.loads((p/'release-meta.json').read_text());short=meta['revision'][:7]
script="import json,hashlib;from pathlib import Path;print(json.dumps({str(p.relative_to('/app')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}))"
images={}
for role,name,manifest in [('backend','ltdata-backend:mapping-versions-'+short,'runtime-candidate-manifest.json'),('worker','ltdata-worker:mapping-versions-'+short,'worker-candidate-manifest.json')]:
 actual=json.loads(subprocess.check_output(['docker','run','--rm','--network','none',name,'python','-c',script],text=True));assert actual==json.loads((p/manifest).read_text()),role
 images[role]=subprocess.check_output(['docker','image','inspect',name,'--format','{{.Id}}'],text=True).strip()
front='ltdata-frontend:mapping-versions-'+short
lines=subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','sh',front,'-c','cd /usr/share/nginx/html && find . -type f -exec sha256sum {} \;'],text=True).splitlines()
actual={name.removeprefix('./'):sha for sha,name in [line.split(None,1) for line in lines]};assert actual==json.loads((p/'frontend-manifest.json').read_text())
images['frontend']=subprocess.check_output(['docker','image','inspect',front,'--format','{{.Id}}'],text=True).strip();(p/'candidate-images.json').write_text(json.dumps(images,indent=2));print('All candidate image module and asset hashes match exact tested inputs')
