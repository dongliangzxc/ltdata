"""Check the final isolated build against the full report and page evidence before commit."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

out = Path(os.environ['O'])
scripts = Path(__file__).resolve().parent
root = scripts.parents[1]
assert Path.cwd() == root
def load(name):
    return json.loads((out/name).read_text())

def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def run(*cmd):
    return subprocess.check_output(cmd, text=True).strip()

assert run('git', 'rev-parse', 'HEAD') == '785197c9acdef7372dddc190518ceab9976469f9'
subprocess.run([sys.executable,scripts/'full-comparison.py'],check=True)
assert "FILES=115 FAILED=[]" == (out/'frontend-tests.log').read_text().splitlines()[-1]
assert (out/'typescript.log').read_text().strip()=="tsc --noEmit passed"
assert "built in" in (out/'build.log').read_text()
subprocess.run([os.environ['QA_NODE'], 'frontend/scripts/sync-manual.mjs', '--check'],check=True)
for name, folder in [('backend','backend'), ('frontend','frontend')]:
    for f, wanted in load(f'tested-{name}.json').items():
        assert digest(Path(f))==wanted, f
a,b=load('api-candidate-manifest.json'),load('api-baseline-manifest.json')
assert set(a)==set(b) and {k for k in a if a[k]!=b[k]}=={'app/api/models_api.py'}
assert all(digest(Path('backend')/f)==sha for f,sha in a.items())
for name, n in [('browser',11), ('brands',10), ('resize',11)]:
    prefix='resize-' if name=='resize' else ''
    r=load(name+'/'+(prefix or 'browser-')+'results.json')
    assert not r.get('failure') and not r['errors'],name
    if name=='brands':
        assert len(r['checks'])==n and all(row['passed'] for row in r['checks'])
    else:
        assert len(r['passed'])==n,(name,len(r['passed']))
    assert load(name+'/'+prefix+'sql.json')['manualExact']
    assert (out/name/(prefix+'manual.md')).read_bytes()==Path('docs/使用手册.md').read_bytes()
    assert list((out/name).glob('*.zip')), name
    print(name,n,'verified')
(out/'acceptance.json').write_text(json.dumps({'browser':11,'brands':10,'resize':11}))
files=run('git','-c','core.quotePath=false','diff','--cached','--name-only').splitlines()
assert files and not run('git','diff','--name-only')
for f in files:
    assert Path(f).is_file(), f
    assert subprocess.check_output(['git','show',':'+f]) == Path(f).read_bytes(),f
(out/'tested-inputs.json').write_text(json.dumps({f:digest(Path(f)) for f in files},indent=2,ensure_ascii=False))
print('Verified',len(files),'staged files')
