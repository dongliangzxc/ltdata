from pathlib import Path
import sys,json,hashlib
p=Path(sys.argv[1]);source=p/'source';read=lambda name:json.loads((p/name).read_text())
for name,sha in read('source-manifest.json').items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==sha,name
r=read('test-comparison.json');assert not r['new_failures'] and not r['changed_reasons']
for name,n in [('isolated-browser-results.json',9),('top-search-browser-results.json',4),('actions-browser-results.json',9),('recovery-browser-results.json',11),('position-browser-results.json',17),('review-browser-results.json',18)]:
 r=read(name);assert len(r['checks'])==n and all(c['status']=='passed' for c in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
assert read('mysql-results.json')['status']=='passed'
front=read('frontend-gate.json');assert front['failed']==0 and front['passed']>=104
assert set(read('api-baseline-manifest.json'))==set(read('api-candidate-manifest.json'))
assert {n for n,sha in read('api-baseline-manifest.json').items() if sha!=read('api-candidate-manifest.json')[n]}=={'app/api/match_api.py','app/api/rules_api.py'}
print('Committed source inputs, complete baseline/candidate comparison, 68 browser flows, MySQL and frontend verified')
