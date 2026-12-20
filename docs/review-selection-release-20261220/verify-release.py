"""Only package the explicitly tested release files after the frontend and isolation gates."""
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import os, re, json, sys, subprocess, tarfile
here=Path(__file__).resolve().parent
os.chdir(here.parents[1])
out=Path(os.environ['QA_OUTPUT_DIR'])
assert not sys.flags.optimize
subprocess.run([sys.executable,here/'check-backend.py'],check=True)
subprocess.run([os.environ['QA_NODE'],'frontend/scripts/sync-manual.mjs','--check'],check=True)
log=(out/'frontend-tests.log').read_text().splitlines()
tests={str(p) for p in Path('frontend/src').rglob('*.test.cjs')}
assert len(tests)>=115 and tests.issubset(set(log)) and log[-1]==f'FILES={len(tests)} FAILED=[]'
assert 'tsc --noEmit passed' in (out/'typecheck.log').read_text()
assert '✓ built in' in (out/'build.log').read_text()
manual=Path('docs/使用手册.md').read_bytes()
build=out/'dist'
manifest={str(p.relative_to(build)):sha256(p.read_bytes()).hexdigest() for p in sorted(build.rglob('*')) if p.is_file()}
assert len(manifest)==6
js=next((build/'assets').glob('index-*.js')).read_text()
for term in ['勾选仅统计销量','已匹配、已人工确认、已排除如何批量选择？','共选 ','清空勾选','筛选总销量','已选销量','多字段筛选与批量处理','原因多词','清空搜索','search_filters','勾选20条时只合计这20条']:
    assert term in js, term
suites={'selection':7,'browser':11,'batch':1,'related':9,'position':18}
for suite,count in suites.items():
    q=out/suite
    report=json.loads((q/'browser-results.json').read_text())
    assert len(report['checks'])==count and all(c.get('status','passed')=='passed' for c in report['checks'])
    assert not any(report.get(k) for k in ['errors','failure','pageErrors','serverErrors'])
    data=json.loads((q/('data-check.json' if suite=='position' else 'data-results.json')).read_text())
    assert data and (suite!='selection' or data['restored']['status']=='matched')
    if suite!='batch':
        assert (q/'downloaded-manual.md').read_bytes()==manual
    log=(q/'server.log').read_text()
    assert not re.search(r'HTTP/1.1" 5\d\d|Traceback \(most recent call last\)',log)
    assert all(name=='index.html' or '/'+name in log for name in manifest)
    traces=list(q.glob('*.zip'))
    assert traces
    for trace in traces:
        with ZipFile(trace) as z:
            assert z.testzip() is None and any(x.endswith('.trace') for x in z.namelist())
    print(suite,count,'passed',len(traces),'traces checked')
inputs=json.loads((out/'tested-inputs.json').read_text())
for name,digest in inputs.items():
    assert sha256(Path(name).read_bytes()).hexdigest()==digest,name
assert set(subprocess.check_output(['git','diff','--name-only','-z','6143a4f7f5f5d8871d9ec61d1cc3098d6212d54e']).decode().strip('\0').split('\0'))==set(inputs)
(out/'frontend-manifest.json').write_text(json.dumps(manifest,indent=2))
with tarfile.open(out/'frontend.tar.gz','w:gz',format=tarfile.USTAR_FORMAT) as tar:
    for name in manifest:
        tar.add(build/name,arcname='dist/'+name)
    tar.add(out/'frontend-manifest.json',arcname='frontend-manifest.json')
print('PASS',len(tests),'frontend files,',sum(suites.values()),'browser checks,',len(manifest),'assets')
