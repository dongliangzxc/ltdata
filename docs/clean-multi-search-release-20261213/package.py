"""Package immutable manifests and tested assets after committing; no credentials."""
import hashlib
import json
import os
import subprocess
import tarfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ['QA_RELEASE_DIR'])
lines=(OUT/'release-base.txt').read_text().splitlines()
containers={line.split()[0]:line.split() for line in lines[1:]}
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
meta={'revision':revision,'base_revision':lines[0],
      'base_backend':containers['/ltdata-backend-1'][2],
      'base_frontend':containers['/ltdata-frontend-1'][2],
      'base_worker':containers['/ltdata-clean-worker-1'][2]}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['frontend','docs/使用手册.md','docs/clean-multi-search-acceptance-20261213',
       'docs/clean-multi-search-release-20261213','backend/app/api/match_api.py',
       'backend/app/api/rules_api.py','backend/app/services/review_search.py',
       'backend/tests/test_review_multi_search.py']
names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0')
manifest={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names if name}
(OUT/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
dist=Path(os.environ.get('QA_DIST',OUT/'ui-final'))
assets={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob('*') if p.is_file()}
assert 'index.html' in assets and all(not Path(n).name.startswith('._') for n in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as tar:
    for name in sorted(assets):tar.add(dist/name,arcname=name)
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as tar:
    for name in ['release-meta.json','source-manifest.json','frontend-manifest.json',
                 'frontend-dist.tar.gz','runtime-baseline-manifest.json',
                 'runtime-candidate-manifest.json','data-before-prepare.json']:
        tar.add(OUT/name,arcname=name)
print(json.dumps({'revision':revision,'source_files':len(manifest),'static_files':len(assets)},indent=2))
