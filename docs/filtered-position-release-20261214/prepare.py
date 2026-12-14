"""Package the committed and tested frontend only; no business data or credentials."""
from pathlib import Path
import ast,json,hashlib,subprocess,tarfile,os
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
read=lambda name:json.loads((OUT/name).read_text())
front=ast.literal_eval((OUT/'frontend-run.log').read_text().strip());assert front=={'files':99,'failed':[]}
for file,n in [('isolated/browser-results.json',18),('isolated/filtered-browser-results.json',17)]:
 r=read(file);assert len(r['checks'])==n and all(c['status']=='passed' for c in r['checks']);assert not r['pageErrors'] and not r['serverErrors']
sql=read('isolated/filtered-data-check.json');assert sql['status']=='passed' and sql['newMatchedReviewResults']==sql['recoveredRows']==25
comparison=read('test-comparison.json');assert comparison['candidate']['cases']==2408 and not comparison['newIssues'] and not comparison['changedReasons']
assert not subprocess.check_output(['git','diff','--name-only','HEAD'],cwd=ROOT,text=True).strip()
meta=read('base-meta.json');meta['revision']=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=subprocess.check_output(['git','ls-files','frontend','docs/使用手册.md'],cwd=ROOT,text=True).splitlines();sources={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in paths if (ROOT/name).is_file()};(OUT/'source-manifest.json').write_text(json.dumps(sources,ensure_ascii=False,indent=2))
assets={str(p.relative_to(ROOT/'frontend/dist')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'frontend/dist').rglob('*') if p.is_file()};(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as tar:tar.add(ROOT/'frontend/dist',arcname='dist')
for name in ['deploy.sh','rollback.sh','Dockerfile.frontend','production-state.py']:(OUT/name).write_bytes((Path(__file__).parent/name).read_bytes())
print({'revision':meta['revision'],'sources':len(sources),'assets':len(assets),'browserPassed':35,'backendUnchanged':True})
