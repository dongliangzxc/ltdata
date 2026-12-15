"""Verify live images/configuration, source, assets, read-only UI and sampled data."""
import os,json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
OUT=Path(os.environ['QA_RELEASE_DIR']);ROOT=Path(__file__).resolve().parents[2]
read=lambda n:json.loads((OUT/n).read_text())
meta=read('release-meta.json');images=read('candidate-images.json');before=read('config-before.json');after=read('config-after-browser.json');report=read('production-browser-results.json')
assert len(report['checks'])==11 and all(c['status']=='passed' for c in report['checks'])
assert not report['blockedWrites'] and not report['pageErrors'] and not report['serverErrors']
for service,name in [('api','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]:
    assert after[name]['image']==images[service] and after[name]['fingerprint']==before[name]['fingerprint'],name
    assert after[name]['status']=='running' and after[name]['restarts']==0,name
assert after['ltdata-backend-1']['health']=='healthy'
state=read('data-after-browser.json');assert state['revision']==meta['database_revision']
assert state['runtime_hashes']==read('api-candidate-manifest.json')
assert read('worker-after-manifest.json')==read('worker-candidate-manifest.json')
for service in ['api','worker']:assert read(service+'-runtime-proof.json')['passed']==35
assert read('public-assets.json')['hashes']==read('frontend-manifest.json')
assert (OUT/'production-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
audit=read('production-error-audit.json');assert not audit['api500'] and audit['exceptionMarkers']==0
keys=['tables','archive_status_counts','exclusion_sample_hash','filtered_sample_hash','review_sample_hash','intervention_rule_hash','dispatch_rule_hash','raw_sample_hash','dispatch_sample_hash','mapping_sample_hash','active_ids','month']
start=read('data-before-switch.json')
differences={phase:{key:{'before':start[key],'after':s[key]} for key in keys if start[key]!=s[key]} for phase,s in [('after_switch',read('data-after-switch.json')),('after_browser',state)]}
(OUT/'state-comparison.json').write_text(json.dumps({'sampleFields':keys,'differences':differences,'notFullDatabaseComparison':True},ensure_ascii=False,indent=2))
r={'status':'verified_awaiting_lock_release' if not any(differences.values()) else 'needs_concurrent_activity_review','revision':meta['revision'],'images':images,'checked_at':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),'frontendTests':len(read('frontend-results.json')),'isolatedBrowserFlows':86,'productionReadOnlyFlows':11,'realWorkerChecks':15,'workerServiceTests':79,'runtimePureChecks':70,'browserBusinessWrites':0,'apiModules':len(read('api-candidate-manifest.json')),'workerModules':len(read('worker-candidate-manifest.json')),'databaseRevision':state['revision'],'stateSampleUnchanged':not any(differences.values()),'notFullDatabaseComparison':True,'remainingTestFailures':read('test-comparison.json')['remaining']}
(OUT/'final-verification.json').write_text(json.dumps(r,ensure_ascii=False,indent=2));print(r['status']);assert not any(differences.values()),'Review concurrent activity before accepting data differences'
