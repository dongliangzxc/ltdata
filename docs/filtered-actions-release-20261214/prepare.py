"""Package committed tested inputs; no credentials or production data."""
import os,json,hashlib,subprocess,tarfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
read=lambda name:json.loads((OUT/name).read_text())
comparison=read('test-comparison.json');assert not comparison['new_failures'] and not comparison['changed_reasons']
for folder,name,n in [('isolated','browser-results.json',9),('related','browser-results.json',11),('position','filtered-browser-results.json',17),('position','browser-results.json',18)]:
 r=read(folder+'/'+name);assert len(r['checks'])==n and all(x['status']=='passed' for x in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
 target={'isolated':'isolated-browser-results.json','related':'related-browser-results.json'}.get(folder,'position-browser-results.json' if n==17 else 'review-browser-results.json');shutil.copy2(OUT/folder/name,OUT/target)
assert read('mysql-results.json')['status']=='passed'
assert '"passed": 101' in (OUT/'frontend-tests.log').read_text() and '"failures": []' in (OUT/'frontend-tests.log').read_text()
(OUT/'frontend-results.json').write_text(json.dumps({'passed':101,'failed':0}))
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip()
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
config=read('config-before.json');meta={'revision':revision,'base_revision':'1266bd946395cdba1327a9285cf32978737ed87d','base_api':config['ltdata-backend-1']['image'],'base_worker':config['ltdata-clean-worker-1']['image'],'base_frontend':config['ltdata-frontend-1']['image']}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['backend/app/api/rules_api.py','backend/tests/test_filtered_actions.py','frontend','docs/使用手册.md','docs/filtered-actions-release-20261214','docs/filtered-actions-acceptance-20261214','docs/filtered-recovery-acceptance-20261214/server.py','问题记录.md']
names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0');source={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names if n}
# Ensure the one overlaid API file and exact built frontend were the tested inputs.
assert source['backend/app/api/rules_api.py']==read('api-candidate-manifest.json')['app/api/rules_api.py']
for name,sha in read('tested-source-hashes.json').items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==sha,name
(OUT/'source-manifest.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))
dist=ROOT/'frontend/dist';assets={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob('*') if p.is_file()};assert 'index.html' in assets and not any(Path(n).name.startswith('._') for n in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as t:
 for n in sorted(assets):t.add(dist/n,arcname=n)
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as t:
 for n in ['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','api-baseline-manifest.json','api-candidate-manifest.json','worker-baseline-manifest.json','test-comparison.json','isolated-browser-results.json','related-browser-results.json','position-browser-results.json','review-browser-results.json','mysql-results.json','frontend-results.json']:t.add(OUT/n,arcname=n)
print(json.dumps({'revision':revision,'sources':len(source),'assets':len(assets)}))
