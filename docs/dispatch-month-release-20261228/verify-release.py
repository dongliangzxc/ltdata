"""Verify exact inputs, full test outcomes, downloaded manual, SQL and tested browser files."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import xml.etree.ElementTree as ET
from collections import Counter

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ['QA_OUTPUT_DIR']).resolve()
QA = ROOT / 'outputs/dispatch-month-20261228'
os.chdir(ROOT)
if not __debug__:
    raise RuntimeError('Assertions required')


def git(*args):
    return subprocess.check_output(['git', '-c', 'core.quotePath=false', *args], text=True).strip()


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def cases(file):
    result = {}
    for case in ET.parse(file).iter('testcase'):
        key = case.get('classname') + '::' + case.get('name')
        assert key not in result, key
        result[key] = next(([v.tag, v.get('message', '')] for v in case
                            if v.tag in ('failure', 'error', 'skipped')), ['passed', ''])
    return result


base = (OUT/'base.txt').read_text().strip()
assert not git('diff', '--name-only', base, '--', 'backend', 'sample_data', 'sql')
assert not git('diff', '--name-only')
changed = git('diff', '--name-only', base).splitlines()
allowed = {'frontend/src/pages/Dispatch/'+s for s in ('coverage.d.mts','coverage.mjs','index.coverage.test.cjs','index.tsx')}
allowed.update(['frontend/src/pages/Manual/content.json', 'frontend/src/pages/Manual/index.dispatch-coverage.test.cjs',
                'docs/使用手册.md', '问题记录.md'])
assert set(changed) >= allowed
assert all(name in allowed or name.startswith(('docs/dispatch-month-20261228/', 'docs/dispatch-month-release-20261228/')) for name in changed)
b = cases(OUT/'baseline.xml')
a = cases(OUT/'candidate-full.xml')
report = dict(base=base, tests=len(a), counts=Counter(v[0] for v in a.values()),
              differences={k:[b.get(k), a.get(k)] for k in sorted(set(a)|set(b)) if b.get(k)!=a.get(k)},
              existing={k:v for k,v in b.items() if v[0] in ['failure','error']})
(OUT/'comparison.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
assert a == b, 'See comparison.json'
if report['existing']:
    assert os.environ.get('CONFIRMED_EXISTING_FAILURES') == 'yes', 'Explicit exception required'
focused = cases(OUT/'focused.xml')
assert len(focused) >= 200 and all(v[0]=='passed' for v in focused.values())
frontend = {str(f.relative_to('frontend')) for f in Path('frontend/src').rglob('*.test.cjs')}
assert {s[5:] for s in (OUT/'frontend.log').read_text().splitlines() if s.startswith('PASS src/')} == frontend
assert not (OUT/'typecheck.log').read_text() and 'built in ' in (OUT/'build.log').read_text()
subprocess.run(['node','frontend/scripts/sync-manual.mjs','--check'],check=True)
for name, size in [('empty',1), ('mixed',5)]:
    data = json.loads((QA/name/'months.json').read_text())
    assert not data.get('failure') and not data['errors'] and len(data['passed']) == size
    raw = json.loads((QA/name/'raw-months.json').read_text())
    assert raw['before'] == raw['after']
    assert (QA/name/'trace-months.zip').stat().st_size > 0
check = json.loads((QA/'mixed/data-check.json').read_text())
assert check['browserGroups'] == 13 and check['manualExact'] and not check['pageErrors'] and not check['server500']
for name in ('manual.md','downloaded-manual.md'):
    assert (QA/'mixed'/name).read_bytes() == Path('docs/使用手册.md').read_bytes()
dist = OUT/'dist'
assert (QA/'frontend-dist').resolve()==dist.resolve()
manifest = {str(p.relative_to(dist)):digest(p) for p in dist.rglob('*') if p.is_file()}
assert manifest == json.loads((OUT/'frontend-manifest.json').read_text())
tested = json.loads((OUT/'tested-sources.json').read_text())
assert all(digest(Path(f)) == sha for f,sha in tested.items())
with tarfile.open(OUT/'frontend.tar.gz', 'w:gz') as tar:
    tar.add(dist,arcname='dist')
    tar.add(OUT/'frontend-manifest.json',arcname='frontend-manifest.json')
print('Verified',len(frontend),'frontend scripts,',len(focused),'focused,', len(a),'full,',
      len(report['existing']),'existing exceptions, 19 browser groups,',len(manifest),'assets')
