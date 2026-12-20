"""Cross-check evidence from local suites and compare exact case outcomes."""
from pathlib import Path
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

root = Path(__file__).resolve().parents[2]
out = Path(os.environ.get('QA_OUTPUT_DIR', root / 'outputs/review-sales-20261220'))
baseline = Path(os.environ.get('QA_BASELINE', root/'outputs/review-sales-20261220/baseline-expanded'))
def outcomes(path):
    cases = ET.parse(path / 'backend-tests.xml').findall('.//testcase')
    return {c.get('classname')+'::'+c.get('name'): next((tag for tag in ('error','failure','skipped') if c.find(tag) is not None), 'passed') for c in cases}
before, after = outcomes(baseline), outcomes(out)
comparison = {
    'baseline': len(before), 'current': len(after),
    'added': {k:v for k,v in after.items() if k not in before},
    'removed': sorted(before.keys()-after.keys()),
    'changed': {k:[before[k], v] for k,v in after.items() if k in before and v!=before[k]},
    'failures': [k for k,v in after.items() if v!='passed'],
}
(out/'backend-comparison.json').write_text(json.dumps(comparison, ensure_ascii=False, indent=2))
assert not comparison['removed']
assert all(v=='passed' for v in comparison['added'].values())
assert all(v=='passed' for _,v in comparison['changed'].values())
assert 'FAILED=[]' in (out/'frontend-tests.log').read_text()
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
paths = ['backend/app/api/match_api.py','backend/app/api/rules_api.py','backend/tests/test_review_sales.py',
         'frontend/src/services/api.ts','frontend/src/pages/Match/index.tsx','frontend/src/pages/Match/index.layout.test.cjs',
         'frontend/src/pages/Match/utils/reviewSales.ts','frontend/src/pages/Match/index.review-sales.test.cjs',
         'frontend/src/pages/Manual/content.json','docs/使用手册.md','问题记录.md']
(out/'sources.json').write_text(json.dumps({p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in paths}, indent=2,ensure_ascii=False))
print('Backend cases compared:', len(before), len(after), 'existing failures:',len(comparison['failures']))
