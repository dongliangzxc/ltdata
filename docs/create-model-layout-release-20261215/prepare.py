"""Package tested committed inputs and assets; never includes runtime credentials."""
import os,json,hashlib,subprocess,tarfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
read=lambda name:json.loads((OUT/name).read_text())
comparison=read('test-comparison.json');assert comparison['cases']>2400 and not comparison['new_failures'] and not comparison['changed_reasons']
frontend=read('frontend.json');assert len(frontend)>=104 and not any(c['exit'] for c in frontend)
(OUT/'frontend-results.json').write_text(json.dumps({'files':len(frontend),'failed':[]},indent=2))
browser=read('isolated/browser-results.json');assert len(browser['checks'])==24 and all(c['status']=='passed' for c in browser['checks']);assert not browser['pageErrors'] and not browser['serverErrors']
data=read('isolated/data-verification.json');assert data['status']=='passed' and data['newSeriesAndBrandSQL']=='passed'
for name in ['typecheck.log','build.log']:assert (OUT/'isolated'/name).exists()
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip()
changed=[n for n in subprocess.check_output(['git','diff',read('base-revision.json')['revision'],'HEAD','--name-only','-z'],cwd=ROOT).decode().split('\0') if n]
allowed={'frontend/src/components/CreateModelModal.tsx','frontend/src/components/CreateModelModal.layout.test.cjs','frontend/src/pages/Manual/content.json','docs/使用手册.md','docs/快手数据操作指南.md','问题记录.md'}
assert all(n in allowed or n.startswith('docs/create-model-layout-release-20261215/') or n.startswith('docs/create-model-layout-acceptance-20261214/') for n in changed),changed
assert not subprocess.check_output(['git','ls-files','frontend/node_modules','backend/.venv'],cwd=ROOT,text=True).strip()
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();base=read('base-revision.json')['revision'];config=read('config-before.json')
assert all(c['status']=='running' for c in config.values()) and config['ltdata-backend-1']['health']=='healthy'
meta={'revision':revision,'base_revision':base,'base_api':config['ltdata-backend-1']['image'],'base_worker':config['ltdata-clean-worker-1']['image'],'base_frontend':config['ltdata-frontend-1']['image'],'base_database_revision':read('data-before-prepare.json')['revision']};(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['frontend','docs/使用手册.md','docs/快手数据操作指南.md','docs/create-model-layout-release-20261215','docs/create-model-layout-acceptance-20261214','问题记录.md']
names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0');manifest={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names if n}
for name,digest in read('tested-source-hashes.json').items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
(OUT/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
root_api={str(p.relative_to(ROOT/'backend')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'backend/app').rglob('*.py')};assert root_api==read('api-manifest.json')
subprocess.run(['git','merge-base','--is-ancestor',base,revision],cwd=ROOT,check=True)
for label in ['test-baseline','test-candidate']:
 app={str(p.relative_to(OUT/label)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (OUT/label/'app').rglob('*.py')};assert app==read('api-manifest.json')
test_inputs={}
for p in (OUT/'test-candidate/tests').rglob('*.py'):
 rel='backend/tests/'+str(p.relative_to(OUT/'test-candidate/tests'));digest=hashlib.sha256(p.read_bytes()).hexdigest();assert digest==hashlib.sha256((ROOT/rel).read_bytes()).hexdigest();assert digest==hashlib.sha256((OUT/'test-baseline/tests'/p.relative_to(OUT/'test-candidate/tests')).read_bytes()).hexdigest();test_inputs[rel]=digest
for folder in ['sql','sample_data']:
 for p in (OUT/folder).rglob('*'):
  if p.is_file():
   rel=str(p.relative_to(OUT));digest=hashlib.sha256(p.read_bytes()).hexdigest();assert digest==hashlib.sha256((ROOT/rel).read_bytes()).hexdigest();test_inputs[rel]=digest
(OUT/'test-inputs-manifest.json').write_text(json.dumps(test_inputs,ensure_ascii=False,indent=2))
assets={str(p.relative_to(OUT/'isolated/dist')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (OUT/'isolated/dist').rglob('*') if p.is_file()};assert 'index.html' in assets and not any(Path(n).name.startswith('._') for n in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as t:
 for n in sorted(assets):t.add(OUT/'isolated/dist'/n,arcname=n)
shutil.copy2(OUT/'isolated/browser-results.json',OUT/'isolated-results.json');shutil.copy2(OUT/'isolated/data-verification.json',OUT/'isolated-data.json')
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as t:
 for n in ['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','api-manifest.json','test-comparison.json','frontend-results.json','isolated-results.json','isolated-data.json']:t.add(OUT/n,arcname=n)
print(json.dumps({'revision':revision,'sources':len(manifest),'assets':len(assets)}))
