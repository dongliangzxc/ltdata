"""Validate one release against the actual base and the user-reviewed failures."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

out = Path(os.environ['O'])
here = Path(__file__).resolve().parent
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def files(folder):
    return {str(f.relative_to(folder)):digest(f) for f in folder.rglob('*') if f.is_file() and '__pycache__' not in f.parts}

def load(name):
    return json.loads((out/name).read_text())

def git(*args):
    return subprocess.check_output(['git','-c','core.quotePath=false',*args],text=True).strip()

base=(out/'base.txt').read_text().strip()
assert (out/'remote-before.txt').read_text().split()[0] == base
assert not git('diff','--name-only')
mode=sys.argv[1]
assert git('rev-parse','HEAD^' if mode=='verify' else 'HEAD') == base
tested={n:digest(Path(n)) for n in git('diff','--name-only',base).splitlines()}
build=files(out/'dist')
if mode=='freeze':
    (out/'tested.json').write_text(json.dumps(tested,indent=2,ensure_ascii=False))
    (out/'build-digests.json').write_text(json.dumps(build,indent=2))
    sys.exit()
assert tested==load('tested.json') and build==load('build-digests.json')
assert set(n for n in tested if n.startswith('backend/')) == {
    'backend/app/api/models_api.py','backend/app/services/spec_suggestions.py',
    'backend/tests/test_creation_spec_suggestions.py'}
assert 'tsc --noEmit passed' in (out/'typecheck.log').read_text()
assert 'built in' in (out/'build.log').read_text()
subprocess.run(['node','frontend/scripts/sync-manual.mjs','--check'],check=True)
logs=(out/'frontend.log').read_text().splitlines()
assert not any(s.startswith('FAIL ') for s in logs)
assert {s[5:] for s in logs if s.startswith('PASS src/')} == {
    str(p.relative_to('frontend')) for p in Path('frontend/src').rglob('*.test.cjs')}
subprocess.run([sys.executable,here/'compare.py',out],check=True)
report=load('comparison.json')
assert not (set(name.replace('::','.') for name in report['failures'])-set(load('reviewed.json')))
data=load('spec-results.json')
assert len(data['checks'])==9 and all(c.get('passed') for c in data['checks'])
assert not data['errors'] and not data.get('failure') and load('spec-sql.json')['manualExact']
assert digest(out/'spec-manual.md') == digest(Path('docs/使用手册.md'))
for user in ['admin','processor','none']:
    with ZipFile(out/f'audit_{user}.zip') as trace:
        assert trace.testzip() is None
print('Verified candidate files, build, case comparison, browser evidence, database and manual')
