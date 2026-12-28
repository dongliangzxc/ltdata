"""Check the exact tested files and evidence before publishing the commit."""
import json,hashlib,os,subprocess,zipfile
from pathlib import Path
out=Path(os.environ['O'])
results=Path('outputs/export-attrs-20261228')
def load(path):
    return json.loads(path.read_text())
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

subprocess.run(['node','frontend/scripts/sync-manual.mjs','--check'],check=True)
subprocess.run([os.sys.executable,Path(__file__).with_name('compare.py'),out],check=True)
expected=load(out/'tested.json')
for file,value in expected.items():
    assert digest(Path(file))==value,file
frontend=(out/'frontend.log').read_text().splitlines()
scripts={str(f.relative_to('frontend')) for f in Path('frontend/src').rglob('*.test.cjs')}
assert {s[5:] for s in frontend if s.startswith('PASS src/')}==scripts
assert not any(s.startswith('FAIL ') for s in frontend)
assert not (results/'types.log').read_text()
assert 'built in' in (results/'build.log').read_text()
assert (out/'focused.log').read_text().strip().splitlines()[-1].split()[1].startswith('passed')
assert {str(f.relative_to(results/'dist')):digest(f) for f in (results/'dist').rglob('*') if f.is_file()}==load(out/'tested-dist.json')
manual=Path('docs/使用手册.md').read_bytes()
for key,n,files in [('attrs',7,5),('completion',19,7),('history',9,6),('dispatch',8,4)]:
    folder=results/key
    report=load(folder/('results.json' if key=='history' else 'browser-results.json'))
    assert len(report['checks'])==n and all(r.get('status',r.get('result')) in ('passed','pass') for r in report['checks'])
    assert not any(report.get(k) for k in ('errors','failure','serverErrors','pageErrors'))
    assert len(list(folder.glob('*.xlsx')))==files and load(folder/'data-check.json')
    assert (folder/('manual.md' if key=='history' else 'downloaded-manual.md')).read_bytes()==manual
    traces=list(folder.glob('*trace*.zip'))
    assert traces and all(zipfile.is_zipfile(f) for f in traces)
    print(key,n,files,len(traces),'OK')
print(len(scripts),'frontend scripts passed; source, browser, downloads and manual verified')
