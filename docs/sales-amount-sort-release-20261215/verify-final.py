"""Review exact running images, public assets, read-only UI and bounded data samples."""
from pathlib import Path
import os,json
from datetime import datetime
from zoneinfo import ZoneInfo
OUT=Path(os.environ['QA_RELEASE_DIR']);read=lambda n:json.loads((OUT/n).read_text())
meta=read('release-meta.json');images=read('candidate-images.json');before=read('config-before-switch.json');after=read('config-after-browser.json');report=read('production-browser-results.json')
assert len(report['checks'])==7 and all(c['status']=='passed' for c in report['checks']);assert not report['blockedWrites'] and not report['pageErrors'] and not report['serverErrors']
for key,name in [('api','ltdata-backend-1'),('frontend','ltdata-frontend-1')]:
 assert after[name]['image']==images[key] and after[name]['fingerprint']==before[name]['fingerprint'];assert after[name]['status']=='running' and after[name]['restarts']==0
assert after['ltdata-backend-1']['health']=='healthy';assert before['ltdata-clean-worker-1']==after['ltdata-clean-worker-1']
s=read('data-after-browser.json');assert s['revision']=='p92a1b2c3d4e5' and s['runtime_hashes']==read('api-candidate-manifest.json')
assert read('worker-after-manifest.json')==read('worker-baseline-manifest.json')
assert read('public-assets.json')['hashes']==read('frontend-manifest.json')
ROOT=Path(__file__).resolve().parents[2];assert (OUT/'production-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
audit=read('production-error-audit.json');assert not audit['api500'] and audit['exceptionMarkers']==0
keys=['tables','archive_status_counts','exclusion_sample_hash','filtered_sample_hash','review_sample_hash','dispatch_rule_hash','raw_sample_hash','dispatch_sample_hash','mapping_sample_hash','active_ids','month'];start=read('data-before-switch.json')
differences={phase:{k:{'before':start[k],'after':state[k]} for k in keys if start[k]!=state[k]} for phase,state in [('after_switch',read('data-after-switch.json')),('after_browser',s)]}
(OUT/'state-comparison.json').write_text(json.dumps({'fields':keys,'differences':differences,'notFullDatabaseComparison':True},ensure_ascii=False,indent=2))
result={'status':'verified_awaiting_lock_release' if not any(differences.values()) else 'needs_concurrent_activity_review','revision':meta['revision'],'images':images,'checkedAt':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),'frontendTests':read('frontend-gate.json')['passed'],'isolatedBrowserFlows':68,'productionReadOnlyFlows':7,'productionBusinessWrites':0,'mysqlChecks':len(read('mysql-results.json')['checks']),'workerUnchanged':True,'onlyApiChanged':['app/api/match_api.py','app/api/rules_api.py'],'apiModules':len(read('api-candidate-manifest.json')),'databaseRevision':s['revision'],'sourceInputs':len(read('source-manifest.json')),'publicAssets':read('public-assets.json')['matched'],'stateSamplesUnchanged':not any(differences.values()),'notFullDatabaseComparison':True,'remainingTestFailures':read('test-comparison.json')['remaining']}
(OUT/'final-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(result['status']);assert not any(differences.values()),'Inspect concurrent business activity before accepting changes'
