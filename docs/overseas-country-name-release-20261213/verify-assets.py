import json,hashlib,urllib.request,os
from pathlib import Path
OUT=Path(os.environ['QA_RELEASE_DIR'])
expected=json.loads((OUT/'frontend-manifest.json').read_text())
actual={}
for name,sha in expected.items():
 request=urllib.request.Request('https://data.runtotech.com/'+name+'?release='+json.loads((OUT/'release-meta.json').read_text())['revision'][:7],headers={'Cache-Control':'no-cache'})
 with urllib.request.urlopen(request,timeout=20) as response:
  assert response.status==200
  actual[name]=hashlib.sha256(response.read()).hexdigest()
assert actual==expected,{name:{'expected':expected[name],'actual':actual.get(name)} for name in expected if actual.get(name)!=expected[name]}
(OUT/'public-assets.json').write_text(json.dumps({'matched':len(actual),'hashes':actual},indent=2))
print('All',len(actual),'public assets match the tested build')
