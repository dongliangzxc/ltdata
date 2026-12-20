"""Validate immutable source, full frontend suite, browser traces and production baseline."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from zipfile import ZipFile

here = Path(__file__).resolve().parent
root = here.parents[1]
out = Path(os.environ['QA_OUTPUT_DIR'])
os.chdir(root)
assert not sys.flags.optimize
subprocess.run([sys.executable,here/'check-backend.py'],check=True)
backend = json.loads((out/'backend-check.json').read_text())
assert backend['complete'] or os.environ.get('QA_REUSE_UNCHANGED_BACKEND')=='1'
subprocess.run(['shasum','-a','256','-c',out/'built.sha256'],check=True)
subprocess.run(['shasum','-a','256','-c',out/'sources.sha256'],check=True)
log=(out/'frontend-tests.log').read_text().splitlines()
tests={str(p) for p in Path('frontend/src').rglob('*.test.cjs')}
assert len(tests)==114 and tests.issubset(set(log)) and log[-1]==f'FILES={len(tests)} FAILED=[]'
assert 'tsc --noEmit passed' in (out/'typecheck.log').read_text()
assert '✓ built in' in (out/'build.log').read_text()
related=out/'related'
for folder,prefix in [(out,'resize-'),(related,'')]:
    log=(folder/(prefix+'server.log')).read_text()
    assert 'Traceback (most recent call last)' not in log and not re.search(r'HTTP/1.1" 5\d\d',log)
    assert (folder/(prefix+'manual.md')).read_bytes()==Path('docs/使用手册.md').read_bytes()
    sql=json.loads((folder/(prefix+'sql.json')).read_text())
    assert sql['manualExact']
    if prefix:
        result=json.loads((out/'resize-results.json').read_text())
        assert [x['name'].split()[0] for x in result['passed']]==['R1','R2','R3','R4']+['R5']*5+['R6','R7']
        assert len(sql['models'])==1 and len(sql['specs'])==1
        traces=['resize-trace.zip']
    else:
        result=json.loads((related/'browser-results.json').read_text())
        assert len(result['checks'])==10 and all(r['passed'] for r in result['checks'])
        assert len(sql['models'])==5 and len(sql['changed'])==2 and sql['unchanged']==18
        traces=['audit_admin.zip','audit_headphone.zip','audit_none.zip']
    assert not result['errors'] and not result.get('failure')
    for trace in traces:
        with ZipFile(folder/trace) as z:
            assert any(n.endswith('.trace') for n in z.namelist())
build=out/'dist'
files=sorted(p for p in build.rglob('*') if p.is_file())
manifest={str(p.relative_to(build)):sha256(p.read_bytes()).hexdigest() for p in files}
assert len(files)==6 and all(k=='index.html' or '/'+k in log for k in manifest)
js=next(p for p in files if p.match('index-*.js')).read_text()
for phrase in ['调整表单和商品图片宽度','如何调整新建型号弹窗宽度？','品牌下拉只显示当前品类的品牌名称','筛选总销量','已选销量']:
    assert phrase in js
(out/'frontend-manifest.json').write_text(json.dumps(manifest,indent=2))
with tarfile.open(out/'frontend.tar.gz','w:gz',format=tarfile.USTAR_FORMAT) as tar:
    for p in files:
        tar.add(p,arcname='dist/'+str(p.relative_to(build)))
    tar.add(out/'frontend-manifest.json',arcname='frontend-manifest.json')
print('Verified 114 frontend tests, typecheck, build, both browser suites, SQL, manual and six assets.')
