"""Check fetched deployment evidence and record bounded production verification."""
import json,os
from pathlib import Path
out=Path(os.environ['QA_RELEASE_DIR'])
def load(name):return json.loads((out/name).read_text())
meta=load('release-meta.json');before=load('data-before-switch.json');after=load('data-after-switch.json');browser_after=load('data-after-browser.json')
runtime=load('runtime-baseline-manifest.json');assert before['runtime_hashes']==after['runtime_hashes']==browser_after['runtime_hashes']==runtime
fields=['revision','tables','active_ids','archive_status_counts','filtered_sample_hash','review_sample_hash','dispatch_rule_hash','raw_sample_hash','dispatch_sample_hash','mapping_sample_hash']
changes={phase:[field for field in fields if before[field]!=state[field]] for phase,state in [('after_switch',after),('after_browser',browser_after)]}
production=load('production-browser-results.json');assert len(production['checks'])==6 and all(c['status']=='passed' for c in production['checks']);assert not production['pageErrors'] and not production['serverErrors']
assert len(production['blockedWrites'])==1 and production['blockedWrites'][0]['method']=='PUT'
assets=load('public-assets.json');assert len(assets)==len(load('frontend-manifest.json'))
inventory=load('final-inventory.json');assert inventory['revision']==meta['revision'] and inventory['api_health']=='healthy'
initial={line.split()[0]:line.split() for line in (out/'release-base.txt').read_text().splitlines()[1:]}
for name in ['/ltdata-backend-1','/ltdata-clean-worker-1']:
 actual=inventory['containers'][name];assert [actual['id'],actual['image'],str(actual['restarts'])]==initial[name][1:4]
assert inventory['containers']['/ltdata-frontend-1']['image']==load('candidate-images.json')['frontend']
assert inventory['containers']['/ltdata-frontend-1']['restarts']==0
front=load('frontend-tests.json');assert not any(r['exit_code'] for r in front)
isolated=load('isolated/browser-results.json');assert len(isolated['checks'])==17 and all(c['status']=='passed' for c in isolated['checks'])
comparison=load('test-comparison.json');assert not comparison['introduced'] and not comparison['changed_reasons']
result={'status':'passed','revision':meta['revision'],'frontend_image':load('candidate-images.json')['frontend'],'frontend_test_files':len(front),'backend_full':comparison['candidate'],'backend_new_failures':0,'isolated_browser_checks':17,'isolated_sql':load('isolated/data-check.json'),'production_browser_checks':6,'production_business_writes':0,'production_aborted_probe':1,'production_page_errors':0,'production_server500':0,'source_files':len(load('source-manifest.json')),'runtime_modules_unchanged':len(runtime),'public_assets_matched':len(assets),'api_worker_unchanged':True,'schema':browser_after['revision'],'bounded_inventory_changes':changes,'manual_deployed':True,'rollback_tag':'ltdata-frontend:before-recent-model-dropdown-20261214','limitations':['Production successful save and subsequent memory were exercised only in isolated real APIs, not by writing production products','No production load, concurrent writes or whole-database bytewise comparison']}
if any(changes.values()):result['status']='needs_review'
(out/'final-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False,indent=2))
assert not any(changes.values()),'Bounded production data changed; inspect and record concurrent business activity before delivery'
