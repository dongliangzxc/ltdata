"""Validate a release checkout and its local evidence. Does not contact production."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
from xml.etree import ElementTree
from zipfile import ZipFile

root = Path(__file__).resolve().parents[2]
out = Path(os.environ['QA_OUTPUT_DIR']).resolve()
base = 'bf8c1186cc6e37ae0c3086ad34922d9619c6e7dd'


def xml(name):
    cases = {}
    for case in ElementTree.parse(out/name).iter('testcase'):
        node = case.get('classname') + '::' + case.get('name')
        issue = next((c for c in case if c.tag in ('failure', 'error', 'skipped')), None)
        assert node not in cases
        cases[node] = [issue.tag, issue.get('message', '')] if issue is not None else ['passed', '']
    return cases


def check_backend():
    before = xml('baseline.xml')
    if os.environ.get("QA_REUSE_BF8C118") == "1":
        # One release only, explicitly approved on 2026-12-20. No simulated candidate result.
        import runpy
        assert sha256((out/'baseline.xml').read_bytes()).hexdigest() == "9f145c19a0197f69069e430f211945e4a98cb9d67f44c2157e3aff09000b37a1"
        runpy.run_path(str(Path(__file__).with_name("backend-evidence.py")))
        assert len(before) == 2632
        assert Counter(value[0] for value in before.values()) == dict(failure=72, error=6, passed=2547, skipped=7)
        if not (out/'candidate-full.xml').exists():
            print("Approved reuse of identical bf8c118 backend results. Rerun is partial.")
            return
    after = xml('candidate-full.xml')
    changes = {k: [before.get(k), after.get(k)] for k in sorted(before.keys() | after.keys())
               if before.get(k) != after.get(k)}
    report = dict(total=len(after), outcomes=Counter(value[0] for value in after.values()),
                  differences=changes, remaining={k: v for k, v in after.items() if v[0] in ('failure', 'error')})
    (out/'full-comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(report['total'], report['outcomes'], 'differences', len(changes))
    assert len(before) == 2632 and not changes
    assert report['outcomes'] == dict(failure=72, error=6, passed=2547, skipped=7)
    assert '72 failed, 2545 passed, 1 skipped, 6 xfailed, 2 xpassed, 6 errors' in (out/'candidate-full.log').read_text()
    subprocess.run(['git', 'diff', '--exit-code', base, '--', 'backend', 'sql', 'sample_data'], cwd=root, check=True)


def check_frontend():
    subprocess.run(['shasum','-a','256','-c',out/'built.sha256'], check=True, cwd=root)
    log = (out/'frontend-tests.log').read_text().splitlines()
    expected = {str(p.relative_to(root)) for p in (root/'frontend/src').rglob('*.test.cjs')}
    assert len(expected) == 112 and expected.issubset(set(log)) and log[-1]=='FILES=112 FAILED=[]'
    assert 'tsc --noEmit passed' in (out/'typecheck.log').read_text()
    assert '✓ built in' in (out/'build.log').read_text()
    assert (out/'manual.md').read_bytes()==(root/'docs/使用手册.md').read_bytes()
    results = json.loads((out/'browser-results.json').read_text())
    assert len(results['checks']) == 10 and all(c['passed'] for c in results['checks'])
    assert not results['errors'] and not results.get('failure')
    assert results['requests'] and all(r['category_code'] and r['status']==200 for r in results['requests'])
    sql = json.loads((out/'sql.json').read_text())
    assert sql['manualExact'] and len(sql['models'])==5 and len(sql['changed'])==2 and sql['unchanged']==18
    for user in ('admin','headphone','none'):
        with ZipFile(out/f'audit_{user}.zip') as z:
            assert z.testzip() is None
    log = (out/'server.log').read_text()
    assert 'Traceback (most recent call last)' not in log and not re.search(r'HTTP/1.1" 5\d\d',log)
    build = out/'dist'
    files = sorted(p for p in build.rglob('*') if p.is_file())
    manifest = {str(p.relative_to(build)): sha256(p.read_bytes()).hexdigest() for p in files}
    assert len(files)==6 and all(k=='index.html' or '/'+k in log for k in manifest)
    script = next(p for p in files if p.match('index-*.js')).read_text()
    for phrase in ['品牌下拉只显示当前品类的品牌名称','筛选总销量','已选销量']:
        assert phrase in script
    (out/'frontend-manifest.json').write_text(json.dumps(manifest, indent=2))
    print('Frontend, manual, login scopes, page and SQL results passed', len(results['requests']), 'scoped brand responses')
    with tarfile.open(out/'frontend.tar.gz', 'w:gz',format=tarfile.USTAR_FORMAT) as tar:
        for p in files:
            tar.add(p, arcname='dist/'+str(p.relative_to(build)))
        tar.add(out/'frontend-manifest.json',arcname='frontend-manifest.json')


if __name__ == '__main__':
    check_frontend()
    check_backend()
