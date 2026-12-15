"""Create a credential-free release bundle from a tested local Git commit."""
import os,json,subprocess,hashlib,tarfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
read=lambda n:json.loads((OUT/n).read_text())
for name,sha in read('tested-source-hashes.json').items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==sha,name
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip()
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();config=read('config-before.json')
meta={'revision':revision,'base_revision':read('base-revision.json')['revision'],'database_revision':read('data-before-prepare.json')['revision'],'base_api':config['ltdata-backend-1']['image'],'base_worker':config['ltdata-clean-worker-1']['image'],'base_frontend':config['ltdata-frontend-1']['image']};(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['backend/app/api/rules_api.py','backend/app/services/data_cleaner.py','backend/app/services/sales_condition.py','backend/tests/test_sales_intervention.py','backend/tests/test_rules_api_permissions.py','frontend','docs/使用手册.md','docs/快手数据操作指南.md','docs/sales-amount-sort-acceptance-20261214/browser.cjs','docs/filtered-position-acceptance-20261214/browser.cjs','docs/sales-config-release-20261215','docs/sales-filter-acceptance-20261214','问题记录.md']
names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0');manifest={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names if n};(OUT/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
assets={str(p.relative_to(ROOT/'frontend/dist')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'frontend/dist').rglob('*') if p.is_file()};assert 'index.html' in assets and not any(Path(n).name.startswith('._') for n in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as t:
    for name in sorted(assets):t.add(ROOT/'frontend/dist'/name,arcname=name)
local_source=OUT/'source'
if not local_source.exists():local_source.symlink_to(ROOT,target_is_directory=True)
subprocess.run([os.sys.executable,str(ROOT/'docs/sales-config-release-20261215/verify-package.py'),str(OUT)],check=True)
files=['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','api-baseline-manifest.json','api-candidate-manifest.json','worker-baseline-manifest.json','worker-candidate-manifest.json','test-comparison.json','frontend-results.json','worker-results.json','worker-service-results.json','cache-baseline.json','cache-candidate.json','sales/data-check.json']
files += [folder+'/'+name for folder,name in [('sales','browser-results.json'),('top-search','browser-results.json'),('browser','browser-results.json'),('related-actions','browser-results.json'),('related-recovery','browser-results.json'),('position-final','filtered-browser-results.json'),('position-review','browser-results.json'),('amount-related','browser-results.json')]]
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as t:
    for name in files:t.add(OUT/name,arcname=name)
print(json.dumps({'revision':revision,'sources':len(manifest),'assets':len(assets)}))
