"""Package tested build and pin exact Git sources; no configuration/credentials."""
import hashlib
import json
import os
import subprocess
import tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ['QA_RELEASE_DIR'])
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
dist=ROOT/'frontend/dist'
files=sorted(p for p in dist.rglob('*') if p.is_file() and not p.name.startswith('._') and p.name!='.DS_Store')
manifest={str(p.relative_to(dist)):digest(p) for p in files}
assert 'index.html' in manifest
(OUT/'frontend-manifest.json').write_text(json.dumps(manifest,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as archive:
    for path in files:archive.add(path,arcname=str(path.relative_to(dist)),recursive=False)
inputs=[*list((ROOT/'backend/app').rglob('*.py')),*list((ROOT/'frontend/src').rglob('*')),*list((ROOT/'docs/overseas-fuzzy-release-20261213').rglob('*'))]
inputs += [ROOT/'frontend/package.json', ROOT/'frontend/package-lock.json', ROOT/'docs/使用手册.md', ROOT/'backend/tests/test_overseas_fuzzy_mapping.py']
inputs=[p for p in inputs if p.is_file() and '__pycache__' not in p.parts]
(OUT/'source-manifest.json').write_text(json.dumps({str(p.relative_to(ROOT)):digest(p) for p in sorted(set(inputs))},ensure_ascii=False,indent=2))
base=json.loads((OUT/'base-meta.json').read_text())
meta={'revision':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'base_revision':base['base_revision'],'base_backend':base['containers']['backend']['image'],'base_frontend':base['containers']['frontend']['image'],'base_worker':base['containers']['worker']['image'],'no_migration':True}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
(OUT/'runtime-baseline-manifest.json').write_text(json.dumps(json.loads((OUT/'data-before-prepare.json').read_text())['runtime_hashes'],indent=2))
(OUT/'runtime-candidate-manifest.json').write_text(json.dumps({str(p.relative_to(ROOT/'backend')):digest(p) for p in (ROOT/'backend/app').rglob('*.py')},indent=2))
print('Packaged',len(files),'assets,',len(inputs),'source inputs, revision',meta['revision'])
