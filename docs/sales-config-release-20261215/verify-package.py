"""Verify committed inputs, exact runtime modules, test gates and tested static assets."""
import json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1]);source=p/'source'
read=lambda n:json.loads((p/n).read_text())
for name,sha in read('source-manifest.json').items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==sha,name
comparison=read('test-comparison.json');assert not comparison['new_failures'] and not comparison['changed_reasons']
frontend=read('frontend-results.json');assert all(x['passed'] for x in frontend)
assert sorted(x['file'] for x in frontend)==sorted(str(f.relative_to(source)) for f in (source/'frontend/src').rglob('*.test.cjs'))
for folder,name,count in [('sales','browser-results.json',10),('top-search','browser-results.json',4),('browser','browser-results.json',8),('related-actions','browser-results.json',9),('related-recovery','browser-results.json',11),('position-final','filtered-browser-results.json',17),('position-review','browser-results.json',18),('amount-related','browser-results.json',9)]:
    r=read(folder+'/'+name);assert len(r['checks'])==count and all(c['status']=='passed' for c in r['checks']),folder
    assert not r['pageErrors'] and not r['serverErrors'],folder
assert read('sales/data-check.json')['passed']==32
assert read('cache-baseline.json')['staleRuleReproduced'] is True
assert read('cache-candidate.json')['staleRuleReproduced'] is False
assert read('worker-results.json')['passed']==15
assert read('worker-service-results.json')=={'passed':79,'failed':0,'errors':0}
for service,changed in [('api',{'app/api/rules_api.py','app/services/data_cleaner.py','app/services/sales_condition.py'}),('worker',{'app/services/data_cleaner.py','app/services/sales_condition.py'})]:
    a=read(service+'-baseline-manifest.json');b=read(service+'-candidate-manifest.json')
    assert {n for n in set(a)|set(b) if a.get(n)!=b.get(n)}==changed,service
    for name in changed:assert hashlib.sha256((source/'backend'/name).read_bytes()).hexdigest()==b[name],name
print('Committed sources, exact API/worker modules, all frontend tests, 86 browser flows and worker/data checks verified')
