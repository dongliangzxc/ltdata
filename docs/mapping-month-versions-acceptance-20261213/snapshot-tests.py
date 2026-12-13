"""Freeze exact baseline/candidate source and fixture assets into a fresh output directory."""
import io,json,os,shutil,subprocess,tarfile,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);BASE=os.environ.get('QA_BASE_REVISION','e2476ec')
OUT.mkdir(parents=True,exist_ok=True)
for mode in ['baseline','candidate']:
 parent=OUT/('test-'+mode);parent.mkdir(exist_ok=False)
 shutil.copytree(ROOT/'backend',parent/'backend',ignore=shutil.ignore_patterns('.venv','__pycache__','.env','outputs','uploads','exports'))
 if mode=='baseline':
  for name in ['app','tests','alembic']:shutil.rmtree(parent/'backend'/name)
  data=subprocess.check_output(['git','archive',BASE,'backend/app','backend/tests','backend/alembic','docs','frontend','sample_data','sql'],cwd=ROOT)
  with tarfile.open(fileobj=io.BytesIO(data)) as archive:archive.extractall(parent,filter='data')
  prefix=(ROOT/'backend/tests/test_mapping_month_versions.py').read_text().split('\ndef version(')[0]
  (parent/'backend/tests/test_mapping_month_versions.py').write_text(prefix+'\n# Import parity; no new feature cases run in baseline.\n')
 else:
  for name in ['docs','frontend','sample_data','sql']:shutil.copytree(ROOT/name,parent/name,ignore=shutil.ignore_patterns('node_modules','dist','__pycache__'))
 manifest={str(p.relative_to(parent)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (parent/'backend/app').rglob('*.py')}
 (OUT/(mode+'-app-manifest.json')).write_text(json.dumps(manifest,indent=2))
(OUT/'base-revision.txt').write_text(BASE+'\n')
print('Frozen baseline and candidate; run ci.py baseline/candidate, then compare.py')
