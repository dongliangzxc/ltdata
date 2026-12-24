"""Compare exact inputs and reports for this release before commit or deployment."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

out = Path(os.environ["O"])
here = Path(__file__).resolve().parent
def load(name):
    return json.loads((out/name).read_text())
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

base = (out/'base.txt').read_text().strip()
assert base == (out/'remote-base.txt').read_text().split()[0]
assert not subprocess.check_output(['git','diff','--name-only'])
for name, sha in load('tested.json').items():
    assert digest(Path(name)) == sha, name
for name, sha in load('build-digests.json').items():
    assert digest(out/'dist'/name) == sha, name
subprocess.run([sys.executable,here/'compare.py',out],check=True)
assert "166 passed" in (out/'focused.log').read_text()
logs=(out/'frontend.log').read_text().splitlines()
assert not any(l.startswith('FAIL ') for l in logs)
assert {l[5:] for l in logs if l.startswith('PASS src/')} == {
    str(p.relative_to('frontend')) for p in Path('frontend/src').rglob('*.test.cjs')}
assert not (out/'typecheck.log').read_text().strip()
assert 'built in' in (out/'build.log').read_text()
subprocess.run(['node','frontend/scripts/sync-manual.mjs','--check'],check=True)
for suite,total in [('history',9),('completion',20),('dispatch',8)]:
    folder=out/suite
    data=load(suite+('/results.json' if suite=='history' else '/browser-results.json'))
    assert not any(data.get(k) for k in ('errors','pageErrors','serverErrors','failure')),suite
    assert len(data['checks'])==total and all(t.get('result',t.get('status')) in ('pass','passed') for t in data['checks'])
    assert load(suite+'/data-check.json')
    assert digest(folder/('manual.md' if suite=='history' else 'downloaded-manual.md'))==digest(Path('docs/使用手册.md'))
    traces=list(folder.glob('*trace*.zip'))
    assert len(traces)>=3
    for z in traces:
        with zipfile.ZipFile(z) as archive:
            assert archive.testzip() is None
print('Verified exact candidate, baseline, build, focused cases, all browser groups and manuals')
