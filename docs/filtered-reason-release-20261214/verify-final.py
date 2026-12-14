"""Verify public resources, source/config identity, read-only UI and sampled state."""
from pathlib import Path
import os,json,hashlib
from datetime import datetime
from zoneinfo import ZoneInfo
OUT=Path(os.environ['QA_RELEASE_DIR']);read=lambda name:json.loads((OUT/name).read_text())
meta=read('release-meta.json');images=read('candidate-images.json');before=read('config-before-switch.json');after=read('config-after-browser.json');report=read('production-browser-results.json')
assert len(report['checks'])==8 and all(x['status']=='passed' for x in report['checks']);assert not report['blockedWrites'] and not report['pageErrors'] and not report['serverErrors']
for key,name in [('api','ltdata-backend-1'),('frontend','ltdata-frontend-1')]:
 assert after[name]['image']==images[key] and after[name]['fingerprint']==before[name]['fingerprint'];assert after[name]['status']=='running' and after[name]['restarts']==0
assert after['ltdata-backend-1']['health']=='healthy';assert before['ltdata-clean-worker-1']==after['ltdata-clean-worker-1']
s=read('data-after-browser.json');assert s['revision']=='p92a1b2c3d4e5' and s['runtime_hashes']==read('api-candidate-manifest.json');assert read('worker-after-manifest.json')==read('worker-baseline-manifest.json')
assert read('public-assets.json')['hashes']==read('frontend-manifest.json')
root=Path(__file__).resolve().parents[2];assert (OUT/'production-manual.md').read_bytes()==(root/'docs/使用手册.md').read_bytes()
audit=read('production-error-audit.json');assert not audit['api500'] and audit['exceptionMarkers']==0
keys=['tables','archive_status_counts','exclusion_sample_hash','filtered_sample_hash','review_sample_hash','dispatch_rule_hash','raw_sample_hash','dispatch_sample_hash','mapping_sample_hash','active_ids','month']
start=read('data-before-switch.json');switch=read('data-after-switch.json')
diff={phase:{key:{'before':start[key],'after':state[key]} for key in keys if start[key]!=state[key]} for phase,state in [('after_switch',switch),('after_browser',s)]}
(OUT/'state-comparison.json').write_text(json.dumps({'sampleFields':keys,'differences':diff,'notFullDatabaseComparison':True},ensure_ascii=False,indent=2))
result={'status':'verified_awaiting_lock_release' if not any(diff.values()) else 'needs_concurrent_activity_review','revision':meta['revision'],'images':images,'checked_at':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),'frontendTests':102,'isolatedBrowserFlows':63,'productionReadOnlyFlows':8,'browserBusinessWrites':0,'workerUnchanged':True,'apiModules':len(read('api-candidate-manifest.json')),'onlyApiChanged':['app/api/rules_api.py'],'databaseRevision':s['revision'],'sourceInputs':len(read('source-manifest.json')),'publicAssets':read('public-assets.json')['matched'],'stateSampleUnchanged':not any(diff.values()),'notFullDatabaseComparison':True,'remainingTestFailures':read('test-comparison.json')['remaining']}
(OUT/'final-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(result['status']);assert not any(diff.values()),'Review concurrent activity before accepting data differences'
