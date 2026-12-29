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
assert len(added) == 15 and all(k.startswith('tests.test_dispatch_links::') and v[0]=='passed' for k,v in added.items())
if report['unresolved']:
    assert os.environ.get('CONFIRMED_EXISTING_FAILURES') == 'yes'
assert '264 passed' in (qa/'backend.log').read_text()
front = (qa/'frontend.log').read_text().splitlines()
assert sorted(s for s in front if s.startswith('src/') and s.endswith('.test.cjs')) == sorted(
    str(p.relative_to('frontend')) for p in Path('frontend/src').rglob('*.test.cjs'))
assert (qa/'typecheck.log').read_text().strip() == 'TypeScript OK' and 'built in' in (qa/'build.log').read_text()
subprocess.run(['node','frontend/scripts/sync-manual.mjs','--check'],check=True)
related = qa/'related/mixed'
for name,count in (('links/results.json',5),('related/empty/months.json',1),('related/mixed/months.json',5)):
    obj = json.loads((qa/name).read_text())
    assert not obj['errors'] and 'failure' not in obj and len(obj['passed'])==count
checks = json.loads((related/'data-check.json').read_text())
assert checks['browserGroups']==13 and checks['downloadSales']==117 and checks['downloadRows']==12
assert not checks['server500'] and not checks['pageErrors'] and checks['temporaryRulesRemoved']
for p in [qa/'links/manual.md', related/'manual.md', related/'downloaded-manual.md']:
    assert p.read_bytes()==Path('docs/使用手册.md').read_bytes()
for p in [qa/'links/trace-admin.zip',related/'trace-coverage_admin.zip',related/'trace-months.zip']:
    with ZipFile(p) as z:
        assert z.testzip() is None
sql = json.loads((qa/'links/sql.json').read_text())
assert sql['before'][1]==['jd',5,1039] and sql['after'][1]==['jd',6,1046]
assert not git('diff', '--name-only')
tested = json.loads((out/'tested.json').read_text())
files = git('diff','--name-only',base).splitlines()
assert {k:digest(Path(k)) for k in files if k.startswith(('backend/','frontend/'))} == tested
assert all(k in tested or k in ('docs/使用手册.md','问题记录.md') or k.startswith(
    ('docs/dispatch-links-20261228/','docs/dispatch-links-release-20261229/')) for k in files)
dist = qa/'frontend-dist'
assert {str(f.relative_to(dist)):digest(f) for f in dist.rglob('*') if f.is_file()} == json.loads((out/'build-digests.json').read_text())
print('PASS existing failure comparison, focused, frontend, UI, manual, SQL, sources and bundle')
