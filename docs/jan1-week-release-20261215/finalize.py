"""Finalize only after read-only production checks and restored write access."""
from pathlib import Path
import os,json,hashlib,datetime,subprocess
out=Path(os.environ['QA_RELEASE_DIR']);root=Path(__file__).resolve().parents[2];read=lambda n:json.loads((out/n).read_text())
r=read('production-browser-results.json');assert len(r['checks'])==6 and all(x['status']=='passed' for x in r['checks']);assert not r['pageErrors'] and not r['serverErrors'] and not r['blockedWrites']
sales=read('sales-amount-production/production-browser-results.json');assert len(sales['checks'])==7 and all(x['status']=='passed' for x in sales['checks']);assert not sales['pageErrors'] and not sales['serverErrors'] and not sales['blockedWrites']
assert len(read('public-assets.json'))==len(read('frontend-manifest.json'))
assert (out/'production-manual.md').read_bytes()==(root/'docs/使用手册.md').read_bytes()
config=read('config-final.json');images=read('candidate-images.json');before=read('config-before-switch.json')
for key,name in [('api','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]:
 assert config[name]['image']==images[key] and config[name]['fingerprint']==before[name]['fingerprint'] and config[name]['status']=='running' and config[name]['restarts']==0
assert config['ltdata-backend-1']['health']=='healthy'
assert read('worker-final-manifest.json')==read('worker-candidate-manifest.json')
assert read('nginx-final.json')['sha256']==read('source-manifest.json')['nginx/default.conf']
assert read('nginx-final.json')['write_gate_present'] is False
s=read('data-after-browser.json');old=read('data-before-switch.json');assert s['revision']=='p93a1b2c3d4e5' and s['runtime_hashes']==read('api-candidate-manifest.json')
for k in old:
 if k not in ['revision','runtime_hashes','week_columns']:assert old[k]==s[k],k
assert all(x==['int','NO','0'] for x in s['week_columns'].values())
comparison=read('test-comparison.json');assert not comparison['new_failures'] and not comparison['changed_reasons']
assert read('migration-result.json')['exit']==0
result={'all_passed':True,'verified_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),'business_revision':read('release-meta.json')['revision'],'images':images,'migration':read('migration-result.json'),'schema':'p93a1b2c3d4e5','production_checks':13,'isolated_checks':20,'frontend_tests':len(read('frontend-results.json')),'full_regression':{k:comparison[k] for k in ['candidate','baseline','new_failures','changed_reasons']},'finite_business_state_unchanged':True,'writes_restored':True,'manual_online':True,'public_assets':len(read('public-assets.json')),'not_covered':['生产成功业务写入（隔离真实接口已验证）','生产MySQL大文件吞吐与多用户压力','全库逐行哈希比较']}
(out/'final-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False,indent=2))
