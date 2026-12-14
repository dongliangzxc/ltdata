from pathlib import Path
import sys,json,hashlib
p=Path(sys.argv[1]);source=p/'source'
for name,sha in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==sha,name
comparison=json.loads((p/'test-comparison.json').read_text());assert not comparison['new_failures'] and not comparison['changed_reasons']
for name,n in [('isolated-browser-results.json',9),('related-browser-results.json',11),('position-browser-results.json',17),('review-browser-results.json',18)]:
 r=json.loads((p/name).read_text());assert len(r['checks'])==n and all(x['status']=='passed' for x in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
assert json.loads((p/'mysql-results.json').read_text())['status']=='passed'
f=json.loads((p/'frontend-results.json').read_text());assert f=={'passed':101,'failed':0}
print('Committed sources, full comparison, 55 real browser flows, MySQL and frontend verified')
