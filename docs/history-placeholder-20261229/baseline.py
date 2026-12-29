"""Use saved pre-edit source snapshots in a disposable copy. Never edit the working tree."""
from pathlib import Path
import tempfile, os, shutil, sys, subprocess
root=Path(__file__).resolve().parents[2]
out=Path(os.environ.get("QA_OUTPUT_DIR",root/'outputs/history-placeholder-20261229')).resolve()
base=Path(tempfile.mkdtemp(prefix="history-baseline-"))
target=base/'backend'
for name in ('app','tests','alembic'):
    shutil.copytree(root/'backend'/name,target/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc','history_identity.py'))
for name in ('pyproject.toml','alembic.ini','requirements-test.txt'):
    shutil.copy2(root/'backend'/name,target/name)
for src,dest in [('before.py','api/historical_api.py'),('matcher-before.py','services/matcher.py'),('clean-before.py','api/clean.py')]:
    shutil.copy2(out/src,target/'app'/dest)
for file,test in [('historical_import','overseas_history_placeholder'),('historical_matcher','legacy_none_placeholder')]:
    path=target/'tests'/f'test_{file}.py'
    path.write_text(path.read_text().split('\n\ndef test_'+test)[0])
for name in ('sample_data','frontend','scripts','docs','sql'):
    (base/name).symlink_to(root/name,target_is_directory=True)
with (out/'full-before.log').open('w') as log:
    sys.exit(subprocess.call([sys.executable,root/'docs/overseas-fuzzy-acceptance-20261213/run-tests.py',target,out/'full-before.xml'],stdout=log,stderr=subprocess.STDOUT))
