"""Cross-check evidence from local suites and compare exact case outcomes."""
from pathlib import Path
import json
import os
import re
from zipfile import ZipFile

root = Path(__file__).resolve().parents[2]
out = Path(os.environ['O'])/'live'
assert len((out/'frontend-results.log').read_text().splitlines())==114
assert all(line.startswith('PASS ') for line in (out/'frontend-results.log').read_text().splitlines())
assert 'exit 0' in (out/'typescript.log').read_text()
acceptance = {}
asset = re.search(r'/assets/index-[\w-]+\.js',(out/'dist/index.html').read_text()).group()
for suite, total in [('browser',11), ('batch',1), ('related',9), ('position',18)]:
    results = json.loads((out/suite/'browser-results.json').read_text())
    assert len(results['checks'])==total and all(c.get('status','passed')=='passed' for c in results['checks'])
    assert not any(results.get(k) for k in ['failure','pageErrors','serverErrors','errors'])
    if suite != 'batch':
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
acceptance['filtered']=17
batch=json.loads((out/'batch/data-results.json').read_text())
assert len(batch['confirmed'])==21 and batch['unchanged']==14 and batch['raw_and_archive_unchanged']
print('Extended filtered recovery, failed refresh and SQL verification passed')
def verify_brand_options(out):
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

verify_brand_options(out/'brands')
acceptance['brands']=10
def verify_resize(folder):
    assert (folder/'resize-manual.md').read_bytes()==(root/'docs/使用手册.md').read_bytes()
    sql = json.loads((folder/'resize-sql.json').read_text())
    assert sql['manualExact'] and len(sql['models'])==1 and len(sql['specs'])==1
    results = json.loads((folder/'resize-results.json').read_text())
    assert [x['name'].split()[0] for x in results['passed']]==['R1','R2','R3','R4']+['R5']*5+['R6','R7']
    assert not results['errors'] and not results.get('failure')
    with ZipFile(folder/'resize-trace.zip') as z:
        assert z.testzip() is None
    log=(folder/'resize-server.log').read_text()
    assert 'Traceback (most recent call last)' not in log and not re.search(r'HTTP/1.1" 5[0-9][0-9]',log)
verify_resize(out/'resize')
acceptance['resize']=11
import shutil
for filename in ['frontend-results.log','typescript.log']:
    shutil.copyfile(out/filename,out.parent/filename)
(out.parent/'acceptance.json').write_text(json.dumps(acceptance))
