"""Package only committed, tested frontend assets and credential-free manifests."""
import os,json,hashlib,subprocess,tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
front=json.loads((OUT/'frontend-candidate.json').read_text());assert not any(r['exit'] for r in front)
comparison=json.loads((OUT/'test-comparison.json').read_text());assert not comparison['new_failures'] and not comparison['changed_reasons']
for name,n in [('browser-results.json',10),('regression-results.json',17)]:
 r=json.loads((OUT/'isolated'/name).read_text());assert len(r['checks'])==n and all(c['status']=='passed' for c in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
assert json.loads((OUT/'isolated/data-check.json').read_text())['status']=='passed'
for name,sha in json.loads((OUT/'tested-source-hashes.json').read_text()).items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==sha,name
base=(OUT/'release-base.txt').read_text().splitlines();containers={r.split()[0]:r.split() for r in base[1:]};revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip()
assert not subprocess.check_output(['git','diff',base[0],'--name-only','--','backend'],cwd=ROOT,text=True).strip()
meta={'revision':revision,'base_revision':base[0],'base_frontend':containers['/ltdata-frontend-1'][2],'base_backend':containers['/ltdata-backend-1'][2],'base_worker':containers['/ltdata-clean-worker-1'][2]}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['frontend','backend/app','docs/使用手册.md','docs/batch-model-options-acceptance-20261214','docs/batch-model-options-release-20261214','问题记录.md']
names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0');source={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names if n}
(OUT/'source-manifest.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))
dist=ROOT/'frontend/dist';assets={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob('*') if p.is_file()};assert 'index.html'in assets and all(not Path(n).name.startswith('._') for n in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as tar:
 for name in sorted(assets):tar.add(dist/name,arcname=name)
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as tar:
 for name in ['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','runtime-baseline-manifest.json','test-comparison.json','frontend-candidate.json']:tar.add(OUT/name,arcname=name)
print(json.dumps({'revision':revision,'sources':len(source),'assets':len(assets),'frontend_tests':len(front),'isolated_browser_checks':27,'backend_changes':0}))
