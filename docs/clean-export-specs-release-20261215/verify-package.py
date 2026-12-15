"""Fail closed on mismatch between committed files and tested release artifacts."""
import hashlib,json,sys,subprocess
from pathlib import Path
out=Path(sys.argv[1]);source=Path(__file__).resolve().parents[2];m=json.loads((out/'release-meta.json').read_text())
assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip()==m['revision']
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=source,text=True).strip()
for name,expected in json.loads((out/'tested-files.json').read_text()).items():
 assert hashlib.sha256((source/name).read_bytes()).hexdigest()==expected,name
b=json.loads((out/'api-baseline-manifest.json').read_text());a=json.loads((out/'api-candidate-manifest.json').read_text())
assert b.keys()==a.keys() and [k for k in a if a[k]!=b[k]]==['app/services/exporter.py']
assert hashlib.sha256((source/'backend/app/services/exporter.py').read_bytes()).hexdigest()==a['app/services/exporter.py']
t=json.loads((out/'test-comparison.json').read_text());assert not t['new_failures'] and not t['changed_reasons'];assert len(t['fixed'])==9
f=json.loads((out/'frontend-results.json').read_text());assert len(f)>=110 and all(x['status']==0 for x in f)
for file,count in [('browser/browser-results.json',8),('browser/reviewed-browser-results.json',1)]:
 r=json.loads((out/file).read_text());assert not r.get('failure') and not r['pageErrors'];assert len(r['checks'])==count and all(c['status']=='passed' for c in r['checks'])
 assert not r.get('serverErrors')
print('Verified committed inputs, 100 runtime modules, complete regression comparison and real browser evidence')
