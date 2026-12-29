"""Compare original outcomes, new cases, exact tested files and Playwright evidence."""
import hashlib
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

if not __debug__:
    raise RuntimeError("Assertions required")
out = Path(os.environ["O"])
qa = out / 'browser'
base = (out/'base.txt').read_text().strip()


def git(*args):
    return subprocess.check_output(["git", "-c", "core.quotePath=false", *args], text=True).strip()


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def cases(path):
    result = {}
    for case in ET.parse(path).iter('testcase'):
        key = case.get('classname') + '::' + case.get('name')
        assert key not in result, key
        entry = next((x for x in case if x.tag in ('failure', 'error', 'skipped')), None)
        if entry is None:
            result[key] = ['passed', '']
            continue
        message = entry.get('message', '').partition(chr(10))[0]
        causes = [s for s in (entry.text or '').splitlines() if s.startswith('E ')]
        # SQL parameters contain generated timestamps. Compare the exception and SQL instead.
        details = [message] + [s for s in causes if '[parameters:' not in s]
        result[key] = [entry.tag, re.sub(' at 0x[0-9a-f]+', ' at <address>', '\n'.join(details))]
    return result


before = cases(out/'base.xml')
after = cases(out/'final/full.xml')
diff = {k: [v, after.get(k)] for k, v in before.items() if after.get(k) != v}
added = {k: v for k,v in after.items() if k not in before}
report = dict(base=base, original=len(before), candidate=len(after), changed=diff, added=added,
              original_status=Counter(v[0] for v in before.values()),
              candidate_status=Counter(v[0] for v in after.values()),
              unresolved={k:v for k,v in after.items() if v[0] in ('failure','error')})
(out/'comparison.json').write_text(json.dumps(report, indent=2, ensure_ascii=False))
print(report['original_status'], report['candidate_status'], 'changed', len(diff), 'added', len(added))
assert not diff and len(before) >= 2760, 'see comparison.json'
assert len(added)==4 and all(k.startswith(('tests.test_historical_import::','tests.test_historical_matcher::')) and v[0]=='passed' for k,v in added.items())
for suite,size in [('focused',245),('related',16)]:
    outcomes=cases(out/(suite+'.xml'))
    assert len(outcomes)==size and all(v[0]=='passed' for v in outcomes.values())
front=(qa/'frontend-tests.log').read_text().splitlines()
files=sorted(str(p) for p in Path('frontend/src').rglob('*.test.cjs'))
assert sorted(x for x in front if x.startswith('frontend/src/') and x.endswith('.test.cjs'))==files
assert front[-1]==f'FILES={len(files)} FAILED=[]'
assert 'tsc --noEmit passed' in (qa/'typecheck.log').read_text() and 'built in' in (qa/'build.log').read_text()
subprocess.run(['node','frontend/scripts/sync-manual.mjs','--check'],check=True)
assert (qa/'manual.md').read_bytes()==Path('docs/使用手册.md').read_bytes()
evidence=json.loads((qa/'browser.json').read_text())
assert len(evidence['passed'])==8 and not evidence['errors']
sql=json.loads((qa/'sql.json').read_text())
assert sql['history']==[602,1,1204] and sql['jobs']==[['done',602,602,0,0],['done',3,0,3,1]]
assert sql['results'][0][1:3]==['SETBRAND','pending'] and sql['results'][1][2:]==['matched','historical','AIR900']
assert sql['results'][2][2]=='pending' and sql['export']==602 and sql['manualEqual']
for user in ('audit_admin','audit_tablet'):
    with ZipFile(qa/f'trace-{user}.zip') as z:
        assert z.testzip() is None
dist=qa/'dist'
assert {str(p.relative_to(dist)):digest(p) for p in dist.rglob('*') if p.is_file()}==json.loads((out/'build-digests.json').read_text())
tested=json.loads((out/'tested.json').read_text())
changed=git('diff','--name-only',base).splitlines()
assert not git('diff','--name-only')
assert {f:digest(Path(f)) for f in changed if f.startswith(('frontend/','backend/'))}==tested
assert all(f in tested or f in ('docs/使用手册.md','docs/快手数据操作指南.md','问题记录.md') or f.startswith(('docs/history-placeholder-20261229/','docs/history-placeholder-release-20261229/')) for f in changed)
print("PASS full comparison, focused regression, UI, manual, SQL, files and bundle")
if report['unresolved']:
    assert os.environ.get('CONFIRMED_EXISTING_FAILURES')=='yes', 'Full suite is not green. Explicit approval required.'
