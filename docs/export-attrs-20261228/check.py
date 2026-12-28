"""Compare actual browser downloads with isolated records and publication."""
import json
import os
from pathlib import Path
import sqlite3
from openpyxl import load_workbook

out = Path(os.environ['QA_OUTPUT_DIR'])
env = json.loads((out / 'environment.json').read_text())
jobs = env['ids']['jobs']
runtime = Path(env['runtime'])
partial = json.loads((out / 'fixture.json').read_text())['partial_model']
result = {}
for file in ['monthly', 'limited', 'history', 'all-attrs', 'resolved']:
    wb = load_workbook(out / (file + '.xlsx'), read_only=True, data_only=True)
    tables = {}
    for sheet in wb:
        headers, *rows = sheet.values
        tables[sheet.title] = [dict(zip(headers, row)) for row in rows]
    wb.close()
    ready = tables.get('监控摄像头-已处理', [])
    pending = tables.get('待补型号属性', [])
    assert len(ready) + len(pending) == 2
    key = 'model' if file == 'all-attrs' else 'attrs'
    month = 202610 if key == 'model' else 202611
    assert {r['宝贝ID'] for r in ready + pending} == {f'QA{jobs[key]}-{i}' for i in range(2)}
    assert all(r['月'] == month and r['销量'] == 10 for r in ready + pending)
    if file == 'resolved':
        assert len(ready) == 2 and {r['清晰度'] for r in ready} == {'8K', '4K'}
    else:
        assert len(pending) == (2 if key == 'model' else 1)
        assert all(r['型号ID'] == partial and r['产品系列'] == '待补系列' for r in pending)
        if ready:
            assert ready[0]['清晰度'] == '4K' and ready[0]['宝贝ID'].endswith('-1')
    result[file] = {name: [r['宝贝ID'] for r in rows] for name, rows in tables.items()}
assert (out / 'monthly.xlsx').read_bytes() == (out / 'history.xlsx').read_bytes()
with sqlite3.connect((runtime / 'main.db').as_uri() + '?mode=ro', uri=True) as db:
    counts = lambda key: dict(db.execute('SELECT match_status,count(*) FROM match_results WHERE clean_job_id=? GROUP BY match_status',(jobs[key],)))
    assert counts('attrs') == {'confirmed': 2}
    assert counts('model') == {'attrs_pending': 2}
    assert counts('url') == {'attrs_pending': 2}
    assert counts('pending') == {'pending': 1, 'attrs_pending': 1}
    result['export_counts'] = db.execute("SELECT clean_job_id,rows FROM export_jobs WHERE status='done' AND token!='legacy-attrs' ORDER BY id").fetchall()
    assert result['export_counts'] == [(jobs['attrs'], 1), (jobs['model'], 0), (jobs['attrs'], 1), (jobs['attrs'], 2)]
with sqlite3.connect((runtime / 'analytics.db').as_uri() + '?mode=ro', uri=True) as db:
    result['published'] = db.execute('SELECT count(*) FROM published_items WHERE clean_job_id=?', (jobs['attrs'],)).fetchone()[0]
    assert result['published'] == 1
(out / 'data-check.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
print('Workbook and database checks passed')
