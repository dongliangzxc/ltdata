import json,hashlib,urllib.request,os
from pathlib import Path
OUT=Path(os.environ['QA_RELEASE_DIR']);m=json.loads((OUT/'frontend-manifest.json').read_text());revision=json.loads((OUT/'release-meta.json').read_text())['revision'];checks=[]
for name,sha in m.items():
 req=urllib.request.Request('https://data.runtotech.com/'+name+'?release='+revision[:7],headers={'Cache-Control':'no-cache'})
 with urllib.request.urlopen(req,timeout=45) as r:data=r.read()
 actual=hashlib.sha256(data).hexdigest();assert actual==sha,name;checks.append({'asset':name,'sha256':actual})
(OUT/'production-assets.json').write_text(json.dumps(checks,indent=2));print('Matched public assets:',len(checks))
