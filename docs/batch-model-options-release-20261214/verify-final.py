"""Verify immutable release and bounded production observations without secrets."""
import os,json
from pathlib import Path
O=Path(os.environ['QA_RELEASE_DIR'])
def load(n):return json.loads((O/n).read_text())
m=load('release-meta.json');s=load('data-before-switch.json');a=load('data-after-switch.json');b=load('data-after-browser.json');runtime=load('runtime-baseline-manifest.json')
assert s['runtime_hashes']==a['runtime_hashes']==b['runtime_hashes']==runtime
fields=['revision','tables','active_ids','archive_status_counts','filtered_sample_hash','review_sample_hash','dispatch_rule_hash','raw_sample_hash','dispatch_sample_hash','mapping_sample_hash']
changes={phase:[n for n in fields if s[n]!=t[n]] for phase,t in [('after_switch',a),('after_browser',b)]}
p=load('production-browser-results.json');assert len(p['checks'])==8 and all(c['status']=='passed' for c in p['checks']);assert not p['blockedWrites'] and not p['pageErrors'] and not p['serverErrors']
f=load('frontend-candidate.json');assert len(f)==97 and not any(r['exit'] for r in f)
c=load('test-comparison.json');assert not c['new_failures'] and not c['changed_reasons']
for name,count in [('browser-results.json',10),('regression-results.json',17)]:
 i=load('isolated/'+name);assert len(i['checks'])==count and all(x['status']=='passed' for x in i['checks'])
assert load('isolated/data-check.json')['status']=='passed'
assert len(load('public-assets.json'))==len(load('frontend-manifest.json'))
v=load('final-inventory.json');assert v['revision']==m['revision'] and v['api_health']=='healthy'
base={r.split()[0]:r.split() for r in (O/'release-base.txt').read_text().splitlines()[1:]}
for name in ['/ltdata-backend-1','/ltdata-clean-worker-1']:
 assert [v['containers'][name]['id'],v['containers'][name]['image']]==base[name][1:3]
assert v['containers']['/ltdata-frontend-1']['image']==load('candidate-images.json')['frontend']
result={'status':'passed' if not any(changes.values()) else 'needs_review','revision':m['revision'],'manual_deployed':True,'frontend_tests':len(f),'isolated_browser_checks':27,'production_browser_checks':8,'production_business_writes':0,'production_page_errors':0,'production_server500':0,'api_worker_unchanged':True,'runtime_modules_unchanged':len(runtime),'public_assets_matched':len(load('public-assets.json')),'schema':b['revision'],'bounded_data_changes':changes,'backend_new_failures':len(c['new_failures']),'backend_changed_failure_reasons':len(c['changed_reasons']),'rollback_tag':'ltdata-frontend:before-batch-model-options-release-20261214','limitations':['Existing full-backend failures disclosed in regression comparison; not a fully green suite','No production successful write, MySQL concurrency or load test','Bounded data samples do not establish whole-database bytewise equivalence']}
(O/'final-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False,indent=2));assert not any(changes.values()),'Inspect concurrent production changes before delivery'
