"""Read-only final production verification; no credentials or business writes."""
import os,json,subprocess,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
r=subprocess.run(['ssh','-o','BatchMode=yes','root@39.107.251.184','docker exec -i ltdata-backend-1 python -'],input=(ROOT/'docs/dispute-review-release-20261213/production-state.py').read_text(),text=True,capture_output=True,timeout=60);assert r.returncode==0,r.stderr
(OUT/'data-after-browser.json').write_text(r.stdout)
a=json.loads((OUT/'data-before-switch.json').read_text());b=json.loads(r.stdout)
assert b['runtime_hashes']==json.loads((OUT/'runtime-candidate-manifest.json').read_text())
for key in ['revision','tables','active_ids','countries_hash','legacy_fx_hash','metadata_content_hash','sort_values','target_statuses','staged_statuses','monthly_fx_rows','disputed_count']:assert a[key]==b[key],key
ui=json.loads((OUT/'production-browser-results.json').read_text());assert all(c['status']=='passed' for c in ui['checks']);assert not ui['pageErrors'] and not ui['serverErrors'];assert len(ui['blockedWrites'])==1
assert json.loads((OUT/'switch-verification.json').read_text())['status']=='passed'
assets=json.loads((OUT/'public-assets.json').read_text());assert assets['matched']==len(json.loads((OUT/'frontend-manifest.json').read_text()))
assert (OUT/'production-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
for f,expected in json.loads((OUT/'source-manifest.json').read_text()).items():assert hashlib.sha256((ROOT/f).read_bytes()).hexdigest()==expected,f
result={'status':'passed','runtime_modules':len(b['runtime_hashes']),'public_assets':assets['matched'],'browser_checks':len(ui['checks']),'forwarded_business_writes':0,'blocked_client_probe':1,'page_errors':0,'api500':0,'disputed_count':b['disputed_count'],'schema_revision':b['revision'],'manual_download_matches':True,'sampled_data_and_configuration_preserved':True,'worker_unchanged':True,'note':'Limited sampled tables, metadata hashes and task states; not a full database byte comparison.'}
(OUT/'final-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
