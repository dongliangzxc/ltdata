import os,json,hashlib,urllib.request,time
from pathlib import Path
OUT=Path(os.environ['QA_RELEASE_DIR']);expected=json.loads((OUT/'frontend-manifest.json').read_text());actual={}
for name,sha in expected.items():
 url='https://data.runtotech.com/'+name+'?mapping-release='+sha[:12]
 for retry in range(3):
  try:
   data=urllib.request.urlopen(url,timeout=30).read();digest=hashlib.sha256(data).hexdigest();assert digest==sha,(name,digest,sha);actual[name]=digest;break
  except Exception:
   if retry==2:raise
   time.sleep(1)
(OUT/'public-assets.json').write_text(json.dumps(actual,indent=2));print('Public asset hashes verified:',len(actual))
