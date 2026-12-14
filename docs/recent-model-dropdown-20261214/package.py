"""Gate and package committed frontend assets; never package configuration secrets."""
import json,hashlib,subprocess,tarfile,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
front=json.loads((OUT/'frontend-tests.json').read_text());assert len(front)==96 and not any(r['exit_code'] for r in front)
browser=json.loads((OUT/'isolated/browser-results.json').read_text());assert len(browser['checks'])==17 and all(r['status']=='passed' for r in browser['checks']);assert not browser['pageErrors'] and not browser['serverErrors']
assert json.loads((OUT/'isolated/data-check.json').read_text())['status']=='passed'
tests=json.loads((OUT/'test-comparison.json').read_text());assert not tests['introduced'] and not tests['changed_reasons'] and not tests['baseline_only']
provenance=json.loads((OUT/'baseline-provenance.json').read_text());assert provenance['production_runtime_matches_git'] and not provenance['previous_release_test_source_differences']
for name,expected in json.loads((OUT/'tested-frontend-hashes.json').read_text()).items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==expected,name
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip()
lines=(OUT/'release-base.txt').read_text().splitlines();containers={line.split()[0]:line.split() for line in lines[1:]}
assert not subprocess.check_output(['git','diff',lines[0],'--name-only','--','backend'],cwd=ROOT,text=True).strip()
meta={'revision':revision,'base_revision':lines[0],**{'base_'+role:containers['/ltdata-'+role+'-1'][2] for role in ['backend','frontend']},'base_worker':containers['/ltdata-clean-worker-1'][2]}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['frontend','backend/app','docs/使用手册.md','docs/recent-model-dropdown-20261214','docs/recent-model-acceptance-20261212','docs/recent-model-dropdown-20261214.md','问题记录.md']
names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0')
manifest={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names if name}
(OUT/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
dist=OUT/'ui';assets={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob('*') if p.is_file()}
assert 'index.html' in assets and all(not Path(n).name.startswith('._') for n in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as tar:
 for name in sorted(assets):tar.add(dist/name,arcname=name)
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as tar:
 for name in ['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','runtime-baseline-manifest.json']:
  tar.add(OUT/name,arcname=name)
print(json.dumps({'revision':revision,'sources':len(manifest),'assets':len(assets),'backendUnchanged':True,'browserPassed':17},indent=2))
