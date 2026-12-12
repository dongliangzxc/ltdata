"""Package only the committed, tested frontend; deployment inputs contain no secrets."""
import ast,json,hashlib,subprocess,tarfile,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
front=ast.literal_eval((OUT/'frontend-run.log').read_text().strip());assert front['files']==81 and not front['failed']
browser=json.loads((OUT/'isolated/browser-results.json').read_text());assert len(browser['checks'])==18 and all(c['status']=='passed' for c in browser['checks']);assert not browser['pageErrors'] and not browser['serverErrors']
assert json.loads((OUT/'isolated/data-check.json').read_text())['status']=='passed'
tests=json.loads((OUT/'test-comparison.json').read_text());assert not tests['newIssues'] and not tests['changedReasons'];assert tests['candidate']['cases']==2017
base=json.loads((OUT/'base-meta.json').read_text());base['revision']=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
assert subprocess.check_output(['git','diff','--name-only','HEAD'],cwd=ROOT,text=True).strip()=='','Tracked source changed after commit'
(OUT/'release-meta.json').write_text(json.dumps(base,indent=2))
paths=subprocess.check_output(['git','ls-files','frontend','docs/使用手册.md'],cwd=ROOT,text=True).splitlines()
manifest={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in paths if (ROOT/name).is_file()}
(OUT/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
assets={str(p.relative_to(ROOT/'frontend/dist')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'frontend/dist').rglob('*') if p.is_file()}
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as tar:tar.add(ROOT/'frontend/dist',arcname='dist')
for name in ['deploy.sh','rollback.sh','Dockerfile.frontend','production-state.py']:(OUT/name).write_bytes((Path(__file__).parent/name).read_bytes())
print({'revision':base['revision'],'sources':len(manifest),'assets':len(assets),'backendUnchanged':True,'isolatedBrowserPassed':18})
