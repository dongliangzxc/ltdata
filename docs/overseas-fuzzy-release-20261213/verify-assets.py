"""Verify public assets, with bounded TLS retry; no auth or business writes."""
import hashlib,json,re,sys,time,urllib.request
from pathlib import Path
out=Path(sys.argv[1]);base='https://data.runtotech.com'
def fetch(url):
 for i in range(4):
  try:return urllib.request.urlopen(url,timeout=45).read()
  except Exception:
   if i==3:raise
   time.sleep(1+i)
expected=json.loads((out/'frontend-manifest.json').read_text());index=fetch(base+'/');assert hashlib.sha256(index).hexdigest()==expected['index.html']
assets=sorted(set(re.findall(r'(?:src|href)="(/assets/[^"?#]+)',index.decode())))
result={'index.html':expected['index.html']}
for asset in assets:
 h=hashlib.sha256(fetch(base+asset)).hexdigest();assert h==expected[asset.lstrip('/')],asset;result[asset]=h
(out/'public-assets.json').write_text(json.dumps(result,indent=2));print('Matched',len(result),'public resources')
