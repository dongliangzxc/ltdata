"""Package only tested build files; never includes macOS archive metadata or credentials."""
import os,sys,json,hashlib,tarfile,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);DIST=ROOT/'frontend/dist'
files=sorted(p for p in DIST.rglob('*') if p.is_file() and not p.name.startswith('._') and p.name!='.DS_Store')
manifest={str(p.relative_to(DIST)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
assert 'index.html' in manifest
(OUT/'frontend-manifest.json').write_text(json.dumps(manifest,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as archive:
 for p in files:archive.add(p,arcname='dist/'+str(p.relative_to(DIST)),recursive=False)
paths=['backend/app/api/match_api.py','backend/tests/test_dispute_review.py','frontend/src/pages/Match/index.tsx','frontend/src/pages/Match/index.dispute.test.cjs','frontend/src/pages/Manual/content.json','frontend/src/pages/Manual/index.dispute.test.cjs','docs/使用手册.md']
source={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in paths}
(OUT/'source-manifest.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))
base=json.loads((OUT/'base-meta.json').read_text());meta={'revision':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),'base_revision':base['base_revision'],'base_backend':base['containers']['backend']['image'],'base_frontend':base['containers']['frontend']['image'],'base_worker':base['containers']['clean']['image'],'no_migration':True}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2));print('Packaged',len(files),'assets; backend source and release revision pinned')
