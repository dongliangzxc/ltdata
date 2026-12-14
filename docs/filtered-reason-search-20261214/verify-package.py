from pathlib import Path
import sys,json,hashlib
p=Path(sys.argv[1]);source=p/'source'
for name,sha in json.loads((p/'source-manifest.json').read_text()).items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==sha,name
comparison=json.loads((p/'test-comparison.json').read_text());assert not comparison['new_failures'] and not comparison['changed_reasons']
for label,n in [('top-search',4),('reason',8),('actions',9),('recovery',11),('position',17),('review',18)]:
 r=json.loads((p/(label+'-browser-results.json')).read_text());assert len(r['checks'])==n and all(x['status']=='passed' for x in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
assert json.loads((p/'frontend-results.json').read_text())=={'passed':103,'failed':0}
print('Committed sources, full comparison, 67 real browser flows and 103 frontend tests verified')
