"""Cross-check evidence from local suites and compare exact case outcomes."""
from pathlib import Path
import json
import os
import re
from zipfile import ZipFile

root = Path(__file__).resolve().parents[2]
out = Path(os.environ['O'])/'final'
assert len((out/'frontend-results.log').read_text().splitlines())==111
assert all(line.startswith('PASS ') for line in (out/'frontend-results.log').read_text().splitlines())
assert 'exit 0' in (out/'typescript.log').read_text()
acceptance = {}
asset = re.search(r'/assets/index-[\w-]+\.js',(out/'dist/index.html').read_text()).group()
for suite, total in [('browser',8), ('related',9), ('position',18)]:
    results = json.loads((out/suite/'browser-results.json').read_text())
    assert len(results['checks'])==total and all(c.get('status','passed')=='passed' for c in results['checks'])
    assert not any(results.get(k) for k in ['failure','pageErrors','serverErrors','errors'])
    assert (out/suite/'downloaded-manual.md').read_bytes()==(root/'docs/使用手册.md').read_bytes()
    log = (out/suite/'server.log').read_text()
    assert asset in log and 'Traceback (most recent call last)' not in log and not re.search(r'HTTP/1.1" 5\d\d',log)
    traces = list((out/suite).glob('*.zip'))
    assert traces
    for trace in traces:
        with ZipFile(trace) as z:
            assert z.testzip() is None
    print(suite, total, 'cases,', len(traces), 'traces, manual and build verified')
    acceptance[suite] = total
assert '7 SQL checks passed' in (out/'browser/data.log').read_text()
assert '128 SQL checks passed' in (out/'related/data.log').read_text()
assert json.loads((out/'position/data-check.json').read_text())['status']=='passed'
assert json.loads((out/'review-data-check.json').read_text())['unfinishedExportStatus']==409
extra=json.loads((out/'filtered-data-check.json').read_text())
assert extra['status']=='passed' and not extra['pageErrors'] and not extra['server500']
assert len(json.loads((out/'filtered-browser-results.json').read_text())['checks'])==17
print('Extended filtered recovery, failed refresh and SQL verification passed')
import shutil
for filename in ['frontend-results.log','typescript.log']:
    shutil.copyfile(out/filename,out.parent/filename)
(out.parent/'acceptance.json').write_text(json.dumps(acceptance))
