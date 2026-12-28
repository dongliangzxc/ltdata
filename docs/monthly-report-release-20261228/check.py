"""Require identical existing outcomes, successful new tests and the exact verified build."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import os
import subprocess
import xml.etree.ElementTree as ET
import zipfile

out = Path(os.environ["O"])
qa = out / 'browser'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cases(path):
    results = {}
    for tc in ET.parse(out/path).iter('testcase'):
        key = tc.get('classname')+'::'+tc.get('name')
        assert key not in results, key
        issue = next((child for child in tc if child.tag in {'failure','error','skipped'}), None)
        results[key] = ['passed',''] if issue is None else [issue.tag, issue.get('message','').partition(chr(10))[0]]
    return results


base = cases('base.xml')
candidate = cases('final/full.xml')
added = {k:v for k,v in candidate.items() if k not in base}
changed = {k:[v,candidate.get(k)] for k,v in base.items() if v != candidate.get(k)}
report = dict(baseline=Counter(v[0] for v in base.values()),
              candidate=Counter(v[0] for v in candidate.values()), changed=changed, added=added,
              unresolved={k:v for k,v in candidate.items() if v[0] in ['failure','error']})
(out/'comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(report['baseline'],report['candidate'],'changed',len(changed),'added',len(added))
assert not changed
assert len(added)==19 and all(k.startswith('tests.test_monthly_reports::') and v[0]=='passed' for k,v in added.items())
focused = cases('focused.xml')
assert len(focused) >= 239 and all(v[0]=='passed' for v in focused.values())
frontend = (qa/'frontend.log').read_text().splitlines()
assert not [s for s in frontend if s.startswith('FAIL_FILE')]
assert sorted(s.split(' ',1)[1] for s in frontend if s.startswith('PASS_FILE ')) == sorted(
    str(p.relative_to('frontend')) for p in Path('frontend/src').rglob('*.test.cjs'))
assert not (qa/'typecheck.log').read_text() and 'built in' in (qa/'build.log').read_text()
assert '19 passed' in (qa/'unit.log').read_text() and '155 passed' in (qa/'related.log').read_text()
assert '80 preview cells match Excel' in (out/'verified.log').read_text()
result = json.loads((qa/'browser.json').read_text())
assert not result['errors'] and len(result['passed'])==12
assert (qa/'download.md').read_bytes() == Path('docs/使用手册.md').read_bytes()
with zipfile.ZipFile(qa/'trace.zip') as z:
    assert z.testzip() is None
subprocess.run(['node','frontend/scripts/sync-manual.mjs','--check'],check=True)
assert not subprocess.check_output(['git','diff','--name-only'])
base_sha=(out/'base.txt').read_text().strip()
names=subprocess.check_output(['git','-c','core.quotePath=false','diff','--name-only',base_sha],text=True).splitlines()
tested = json.loads((out/'tested.json').read_text())
assert {s:digest(Path(s)) for s in names if s.startswith(('backend/', 'frontend/'))} == tested
for folder in [out/'dist',qa/'frontend-dist']:
    assert {str(f.relative_to(folder)):digest(f) for f in folder.rglob('*') if f.is_file()} == json.loads((out/'build-digests.json').read_text())
print('PASS full comparison, focused, frontend, QA, manual, tested sources and build')
