"""Bundle only the committed tested production candidate and known artifacts."""
from pathlib import Path
import os,json,hashlib,subprocess,tarfile,shutil
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);read=lambda n:json.loads((OUT/n).read_text())
comparison=read('test-comparison.json');assert not comparison['new_failures'] and not comparison['changed_reasons']
for folder,name,n,label in [('isolated','browser-results.json',9,'isolated'),('top-search','browser-results.json',4,'top-search'),('related-actions','browser-results.json',9,'actions'),('related-recovery','browser-results.json',11,'recovery'),('position','filtered-browser-results.json',17,'position'),('position-review','browser-results.json',18,'review')]:
 r=read(folder+'/'+name);assert len(r['checks'])==n and all(x['status']=='passed' for x in r['checks']);assert not r['pageErrors'] and not r['serverErrors'];shutil.copy2(OUT/folder/name,OUT/(label+'-browser-results.json'))
for folder in ['isolated','top-search','related-actions','related-recovery']:
 assert all(r['passed'] for r in read(folder+'/data-results.json'))
assert read('mysql-results.json')['status']=='passed'
f=read('frontend-results.json');assert len(f)>=104 and all(x['status']=='passed' for x in f);(OUT/'frontend-gate.json').write_text(json.dumps({'passed':len(f),'failed':0}))
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip()
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();config=read('config-before.json')
meta={'revision':revision,'base_revision':read('base-revision.json')['revision'],'base_api':config['ltdata-backend-1']['image'],'base_worker':config['ltdata-clean-worker-1']['image'],'base_frontend':config['ltdata-frontend-1']['image']};(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['backend/app','backend/tests/test_match_sales_amount_sort.py','frontend','docs/使用手册.md','docs/sales-amount-sort-release-20261215','docs/sales-amount-sort-acceptance-20261214','docs/filtered-position-acceptance-20261214/browser.cjs','docs/filtered-actions-acceptance-20261214/browser.cjs','docs/filtered-recovery-acceptance-20261214/browser.cjs','docs/filtered-reason-search-20261214/browser.cjs','问题记录.md']
names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0');source={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names if n}
for n in ['app/api/match_api.py','app/api/rules_api.py']:assert source['backend/'+n]==read('api-candidate-manifest.json')[n]
for n,sha in read('tested-source-hashes.json').items():assert hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==sha,n
(OUT/'source-manifest.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))
dist=ROOT/'frontend/dist';assets={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob('*') if p.is_file()};assert 'index.html' in assets and not any(Path(n).name.startswith('._') for n in assets);(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as t:
 for n in sorted(assets):t.add(dist/n,arcname=n)
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as t:
 for n in ['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','api-baseline-manifest.json','api-candidate-manifest.json','worker-baseline-manifest.json','test-comparison.json','isolated-browser-results.json','top-search-browser-results.json','actions-browser-results.json','recovery-browser-results.json','position-browser-results.json','review-browser-results.json','mysql-results.json','frontend-gate.json']:t.add(OUT/n,arcname=n)
print(json.dumps({'revision':revision,'sources':len(source),'assets':len(assets)}))
