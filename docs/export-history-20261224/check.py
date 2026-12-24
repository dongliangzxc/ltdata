"""Cross-check saved workbooks against job scope, source and downloader rows."""
import json
import os
from pathlib import Path
import sqlite3

from openpyxl import load_workbook

out = Path(os.environ['QA_OUTPUT_DIR'])
env = json.loads((out / 'environment.json').read_text())
runtime = Path(env['runtime'])
results = json.loads((out / 'results.json').read_text())
assert not results['errors'] and len(results['checks']) == 9 and all(c['result']=='pass' for c in results['checks'])
checks = {}
with sqlite3.connect((runtime / 'main.db').as_uri() + '?mode=ro', uri=True) as db:
    db.row_factory = sqlite3.Row
    exports = {row['id']: row for row in db.execute('SELECT * FROM export_jobs')}
    assert len(exports) == 7
    assert exports[1]['category_code'] is None
    assert db.execute('SELECT count(*) FROM export_downloads WHERE job_id<4').fetchone()[0] == 0
    for job_id, files in [(4, ['admin','limited','again']), (5, ['week']), (6, ['match']), (7, ['brand'])]:
        row = exports[job_id]
        users = [r[0] for r in db.execute('SELECT username FROM export_downloads WHERE job_id=? ORDER BY username',(job_id,))]
        assert users == (['audit_admin','audit_limited'] if job_id < 6 else ['audit_limited'])
        assert json.loads(row['months']) == ([202612] if job_id == 5 else [202611])
        assert json.loads(row['weeks']) == ([202701] if job_id == 5 else [])
        assert row['category_code']=='camera' and json.loads(row['platforms'])==['jd']
        source = runtime / 'exports' / (row['token']+'_'+row['filename'])
        for name in files:
            file = out / (name + '.xlsx')
            assert file.read_bytes() == source.read_bytes()
            wb = load_workbook(file, read_only=True)
            values = list(wb['监控摄像头-已处理'].values)
            assert len(values) == (3 if job_id==5 else 6)
            assert all(dict(zip(values[0], v))['型号']=='完整型号' for v in values[1:])
            assert any(('成品导出transition' if job_id==5 else '成品导出done') in str(v) for v in values)
            if job_id==5:
                assert all('2027W01' in v for v in values[1:])
            checks[name] = dict(job=job_id, users=users, rows=len(values)-1, sheets=wb.sheetnames, exact=True)
            wb.close()
assert (out / 'manual.md').read_bytes() == (Path(os.environ['QA_SOURCE_ROOT']) / 'docs/使用手册.md').read_bytes()
(out/'data-check.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2))
print('Verified all workbooks, users, scopes and manual.')
