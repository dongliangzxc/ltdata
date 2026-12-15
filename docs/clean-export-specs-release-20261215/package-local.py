"""Package only committed, tested inputs and build artifacts, never environment files."""
from pathlib import Path
import os,json,hashlib,subprocess,tarfile
root=Path(__file__).resolve().parents[2];out=Path(os.environ['QA_RELEASE_DIR']);revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
assert not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=root,text=True).strip()
files=['backend/app/services/exporter.py','backend/tests/test_exporter_spec_aliases.py','frontend/src/pages/Manual/content.json','frontend/src/pages/Manual/index.export-spec-aliases.test.cjs','docs/使用手册.md']
for folder in ['docs/clean-export-specs-acceptance-20261215','docs/clean-export-specs-release-20261215']:
 files += [str(p.relative_to(root)) for p in (root/folder).rglob('*') if p.is_file() and '__pycache__' not in str(p)]
(out/'tested-files.json').write_text(json.dumps({n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in files},ensure_ascii=False,indent=2))
manifest={str(p.relative_to(root/'frontend/dist')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'frontend/dist').rglob('*') if p.is_file()}
(out/'frontend-manifest.json').write_text(json.dumps(manifest,indent=2))
with tarfile.open(out/'frontend-dist.tar.gz','w:gz') as tar:
 for p in (root/'frontend/dist').rglob('*'):
  if p.is_file():tar.add(p,arcname=str(p.relative_to(root/'frontend/dist')))
m={'revision':revision,'base_revision':'1fc06a7e231fc15e4c0185608ae69617d8d6e986','database_revision':'p93a1b2c3d4e5','base_api':'sha256:90fa9ffa55b270b5b7c66068276998d3e20cc5d9ddcb1f8aa6b365de11ada002','base_worker':'sha256:5f1b153fefbe8726610c15264b0f203674eb5357afc311bc3ad41086f46b14dd','base_frontend':'sha256:9e5b510b869cc3fbc4eef21135593f93168d46c74b2bec1406beb494cadbe44f'}
(out/'release-meta.json').write_text(json.dumps(m,indent=2))
subprocess.run(['python3',str(root/'docs/clean-export-specs-release-20261215/verify-package.py'),str(out)],check=True)
names=['release-meta.json','tested-files.json','api-baseline-manifest.json','api-candidate-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','test-comparison.json','frontend-results.json','browser/browser-results.json','browser/reviewed-browser-results.json']
with tarfile.open(out/'release-artifacts.tar.gz','w:gz') as tar:
 for name in names:tar.add(out/name,arcname=name)
print(revision,len(manifest),'static assets; ready to push and build')
