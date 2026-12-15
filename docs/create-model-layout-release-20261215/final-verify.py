"""Read-only final service/source/asset/data inventory before releasing the deploy lock."""
import json,os,subprocess,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);DOC=Path(__file__).resolve().parent
for target,script,command in [('config-after-browser.json','verify-config.py','python3 -'),('data-after-browser.json','production-state.py','docker exec -i ltdata-backend-1 python -')]:
 result=subprocess.check_output(['ssh','-o','BatchMode=yes','root@39.107.251.184',command],input=(DOC/script).read_bytes());json.loads(result);(OUT/target).write_bytes(result)
for name in ['config-before-switch.json','config-after-switch.json','data-before-switch.json','data-after-switch.json','candidate-images.json','frontend-image-manifest.txt']:
 (OUT/name).write_bytes(subprocess.check_output(['ssh','-o','BatchMode=yes','root@39.107.251.184','cat /tmp/luotu-create-model-layout-release-20261215/'+name]))
read=lambda n:json.loads((OUT/n).read_text());meta=read('release-meta.json');config=read('config-after-browser.json');before=read('config-before-switch.json')
revision=subprocess.check_output(['ssh','-o','BatchMode=yes','root@39.107.251.184','cd /root/luotu/ltdata && git rev-parse HEAD'],text=True).strip();assert revision==meta['revision']
for name in ['ltdata-backend-1','ltdata-clean-worker-1']:assert config[name]==before[name],name
assert config['ltdata-backend-1']['health']=='healthy';front=config['ltdata-frontend-1'];assert front['image']==read('candidate-images.json')['frontend'];assert front['fingerprint']==before['ltdata-frontend-1']['fingerprint'];assert front['restarts']==0 and front['status']=='running'
data=read('data-after-browser.json');old=read('data-before-switch.json');assert data['runtime_hashes']==read('api-manifest.json') and data['revision']==old['revision']==meta['base_database_revision']
checks=read('production-browser-results.json');assert not checks.get('preflight');assert len(checks['checks'])==8 and all(c['status']=='passed' for c in checks['checks']);assert not checks['blockedWrites'] and not checks['pageErrors'] and not checks['serverErrors']
assert (OUT/'production-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
assets=read('public-assets.json');assert assets['hashes']==read('frontend-manifest.json')
for name,digest in read('source-manifest.json').items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
keys=['tables','archive_status_counts','exclusion_sample_hash','filtered_sample_hash','review_sample_hash','dispatch_rule_hash','raw_sample_hash','dispatch_sample_hash','mapping_sample_hash','active_ids']
changed=[name for name in keys if old[name]!=data[name]]
r={'status':'verified','revision':revision,'frontendImage':front['image'],'apiContainerUnchanged':True,'workerContainerUnchanged':True,'apiModulesUnchanged':len(data['runtime_hashes']),'databaseRevision':data['revision'],'productionBrowserChecks':8,'businessWrites':0,'manualDownloadExact':True,'publicAssetsMatched':assets['matched'],'changedSampleKeys':changed,'samplingAllUnchanged':not changed,'fullDatabaseCompared':False,'deployed':True}
(OUT/'final-verification.json').write_text(json.dumps(r,indent=2));print(json.dumps(r,indent=2))
