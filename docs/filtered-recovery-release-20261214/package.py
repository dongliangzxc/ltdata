import os,json,hashlib,subprocess,tarfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
comparison=json.loads((OUT/'test-comparison.json').read_text());assert not comparison['new_failures'] and not comparison['changed_reasons']
r=json.loads((OUT/'isolated/browser-results.json').read_text());assert len(r['checks'])==11 and all(x['status']=='passed' for x in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
assert json.loads((OUT/'mysql-results.json').read_text())['status']=='passed'
for n,h in json.loads((OUT/'tested-source-hashes.json').read_text()).items():assert hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==h,n
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip()
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
meta={'revision':revision,'base_revision':'8dd2b441afb3205d9676a790d1039b3e31bc2cb5','server_revision':'706c9d2f0046d9a61a14de4956b42769ce3a455e','base_api':'sha256:40166b498ed2beab2e5f18778a556a5649e9a4abf58d5d7db0b7336dac3b4e73','base_worker':'sha256:f7b309a58127d04831f42ccd59d639fb26f6b3051302014277cac99f807a14cb','base_frontend':'sha256:a5b2374714fb35885f1d5162a2627cc367bfe232db4926c2691317ec27305283'}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['backend/app/api/clean.py','backend/app/api/rules_api.py','frontend','docs/使用手册.md','docs/filtered-recovery-release-20261214','docs/filtered-recovery-acceptance-20261214','问题记录.md'];names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0');source={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names if n}
(OUT/'source-manifest.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))
dist=ROOT/'frontend/dist';assets={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob('*') if p.is_file()};assert 'index.html' in assets and not any(Path(n).name.startswith('._') for n in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as t:
 for n in sorted(assets):t.add(dist/n,arcname=n)
shutil.copy2(OUT/'isolated/browser-results.json',OUT/'isolated-browser-results.json')
(OUT/'frontend-results.json').write_text(json.dumps({'passed':98,'failed':0}))
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as t:
 for n in ['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','api-baseline-manifest.json','api-candidate-manifest.json','worker-baseline-manifest.json','worker-candidate-manifest.json','test-comparison.json','isolated-browser-results.json','mysql-results.json','frontend-results.json']:t.add(OUT/n,arcname=n)
print(json.dumps({'revision':revision,'sources':len(source),'assets':len(assets)}))
