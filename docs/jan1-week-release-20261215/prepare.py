"""Package the committed exact candidate and its completed test evidence."""
from pathlib import Path
import os,json,subprocess,hashlib,tarfile,shutil
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);read=lambda n:json.loads((OUT/n).read_text())
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip()
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();config=read('config-before.json')
meta={'revision':revision,'base_revision':'953c1c61c6b4e9a4a5e52068fa762048728d9f4a',**{'base_'+k:config[n]['image'] for k,n in [('api','ltdata-backend-1'),('worker','ltdata-clean-worker-1'),('frontend','ltdata-frontend-1')]}}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
comparison=read('test-comparison.json');assert not comparison['new_failures'] and not comparison['changed_reasons']
front=read('frontend-results.json');assert front and all(x['status']==0 for x in front)
for label in ['api','worker']:
 lines=(OUT/('mysql-'+label+'.log')).read_text().splitlines();result=json.loads(next(x for x in reversed(lines) if x.startswith('{')));assert result['real_mysql_queue_clean_match_publish']=='passed';(OUT/('mysql-'+label+'-result.json')).write_text(json.dumps(result,indent=2))
shutil.copy2(OUT/'sales-amount-isolated/browser-results.json',OUT/'sales-amount-browser-results.json')
shutil.copy2(OUT/'sales-amount-isolated/data-results.json',OUT/'sales-amount-data-results.json')
lines=(OUT/'mysql-sales-amount.log').read_text().splitlines();(OUT/'mysql-sales-amount-result.json').write_text(next(x for x in reversed(lines) if x.startswith('{')))
for src,dst in [('browser-results.json','isolated-browser-results.json'),('links-browser-results.json','isolated-links-results.json'),('data-verification.json','isolated-data-verification.json')]:shutil.copy2(OUT/'isolated'/src,OUT/dst)
# Every tested production .py must equal the Git checkout/worker overlay.
api=read('api-candidate-manifest.json');worker=read('worker-candidate-manifest.json');before=read('worker-baseline-manifest.json')
for name,sha in api.items():assert hashlib.sha256((ROOT/'backend'/name).read_bytes()).hexdigest()==sha,name
for name in worker:
 if worker[name]!=before[name]:assert hashlib.sha256((ROOT/'docs/jan1-week-release-20261215/worker-patch'/name).read_bytes()).hexdigest()==worker[name],name
for name,sha in read('isolated-data-verification.json')['source_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==sha,name
names=subprocess.check_output(['git','ls-files','-z','backend/app','backend/alembic','backend/tests','frontend','docs/使用手册.md','docs/快手数据操作指南.md','docs/jan1-week-release-20261215','docs/jan1-week-acceptance-20261214','docs/jan1-week-release-20261215.md','docs/sales-amount-sort-acceptance-20261214','docs/sales-amount-sort-release-20261215','问题记录.md','nginx/default.conf'],cwd=ROOT).decode().split('\0')
manifest={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names if name};(OUT/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
dist=OUT/'isolated/dist';assets={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob('*') if p.is_file()};assert 'index.html' in assets and not any(Path(n).name.startswith('._') for n in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as tar:
 for name in sorted(assets):tar.add(dist/name,arcname=name)
payload=['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','api-baseline-manifest.json','api-candidate-manifest.json','worker-baseline-manifest.json','worker-candidate-manifest.json','test-comparison.json','frontend-results.json','isolated-browser-results.json','isolated-links-results.json','isolated-data-verification.json','mysql-api-result.json','mysql-worker-result.json','sales-amount-browser-results.json','sales-amount-data-results.json','mysql-sales-amount-result.json']
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as tar:
 for name in payload:tar.add(OUT/name,arcname=name)
print(json.dumps({'revision':revision,'Git_inputs':len(manifest),'assets':len(assets),'frontend_tests':len(front)}))
