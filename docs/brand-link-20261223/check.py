"""Verify the isolated candidate, the linked test evidence and the approved comparison."""
import hashlib,json,subprocess,sys,os,zipfile
from pathlib import Path

out=Path(os.environ['O'])
here=Path(__file__).resolve().parent
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def git(*args):
    return subprocess.check_output(['git','-c','core.quotePath=false',*args],text=True).strip()
def read(name):
    return (out/name).read_text()
def load(name):
    return json.loads(read(name))
def inputs():
    tracked=git('ls-files','backend','frontend','docs/使用手册.md').splitlines()
    return {name:digest(Path(name)) for name in tracked if Path(name).is_file()}
if sys.argv[1]=='snapshot':
    (out/'inputs.json').write_text(json.dumps(inputs(),ensure_ascii=False,indent=2))
    print('Input snapshot recorded')
    sys.exit()
assert inputs()==load('inputs.json')
subprocess.run([sys.executable,here/'compare.py',out],check=True)
assert '12 passed' in read('focused.log')
count=len(list(Path('frontend/src').rglob('*.test.cjs')))
assert f'FILES={count} FAILED=[]' in read('frontend-tests.log')
assert 'tsc --noEmit passed' in read('typecheck.log') and 'built in' in read('build.log')
assert '站内手册与文档内容一致' in read('manual.log')
for prefix,total in [('',10),('links/',7)]:
    assert digest(out/(prefix+'manual.md'))==digest(Path('docs/使用手册.md'))
    b=load(prefix+'browser-results.json')
    assert len(b['checks'])==total and all(x['passed'] for x in b['checks'])
    assert not b['errors'] and load(prefix+'sql.json')['manualExact']
    for trace in ['audit_admin.zip','audit_headphone.zip','audit_none.zip']:
        with zipfile.ZipFile(out/(prefix+trace)) as z:
            assert z.testzip() is None
assert not git('diff','--name-only')
print('Verified full regression comparison, new tests, builds and browser evidence')
