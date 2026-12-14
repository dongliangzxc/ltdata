from pathlib import Path
import sys,json,hashlib
p=Path(sys.argv[1]);source=p/'source'
for name,sha in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==sha,name
t=json.loads((p/'test-comparison.json').read_text());assert not t['new_failures'] and not t['changed_reasons']
r=json.loads((p/'isolated-browser-results.json').read_text());assert len(r['checks'])==11 and all(x['status']=='passed' for x in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
assert json.loads((p/'mysql-results.json').read_text())['status']=='passed'
assert json.loads((p/'frontend-results.json').read_text())['passed']==98
print('Committed sources and tested package verified')
