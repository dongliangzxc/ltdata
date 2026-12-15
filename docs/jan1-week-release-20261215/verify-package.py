from pathlib import Path
import sys,json,hashlib
p=Path(sys.argv[1]);source=p/'source';read=lambda n:json.loads((p/n).read_text())
for name,sha in read('source-manifest.json').items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==sha,name
comparison=read('test-comparison.json');assert not comparison['new_failures'] and not comparison['changed_reasons']
front=read('frontend-results.json');assert front and all(x['status']==0 for x in front)
for name,n in [('isolated-browser-results.json',9),('isolated-links-results.json',2)]:
 r=read(name);assert len(r['checks'])==n and all(x['status']=='passed' for x in r['checks']);assert not r.get('pageErrors',r.get('errors',[])) and not r.get('serverErrors',[])
for label in ['api','worker']:
 r=read('mysql-'+label+'-result.json');assert r['real_mysql_queue_clean_match_publish']=='passed' and r['migration']=='passed' and r['annual_downgrade_guard']=='passed'
assert read('isolated-data-verification.json')['manual_equal']
for label,n in [('api',12),('worker',4)]:
 b,c=read(label+'-baseline-manifest.json'),read(label+'-candidate-manifest.json');assert set(b)==set(c);assert sum(b[k]!=c[k] for k in b)==n
print('Git sources, exact source manifests, full failure comparison, frontend tests, 11 real browser flows and API/worker MySQL rehearsal verified')

r=read('sales-amount-browser-results.json');assert len(r['checks'])==9 and all(x['status']=='passed' for x in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
r=read('mysql-sales-amount-result.json');assert r['status']=='passed' and all(x['passed'] for x in r['checks'])
assert all(x['passed'] for x in read('sales-amount-data-results.json'))
