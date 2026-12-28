"""Check downloaded reports against the real preview, fixture totals and pre-change tests."""
import json
from pathlib import Path
import sqlite3
from collections import Counter
from math import isclose

from openpyxl import load_workbook

root = Path(__file__).resolve().parents[2]
out = root / "outputs/monthly-report-20261228"
def read(name):
    return json.loads((out / name).read_text())

def failures(name):
    lines = (out / name / 'backend.log').read_text().splitlines()
    return sorted(s for s in lines if s.startswith(('FAILED tests/', 'ERROR tests/')))

before, after = failures('baseline'), failures('current')
def error_messages(mode):
    return Counter(line for line in (out / mode / 'backend.log').read_text().splitlines()
                   if line.startswith('E   ') and not line.startswith('E   [parameters:'))

same_causes = error_messages('baseline') == error_messages('current')
comparison = {"identical_summaries": before == after, "identical_error_messages": same_causes, "new": sorted(set(after)-set(before)),
              "missing": sorted(set(before)-set(after)), "all_current": after}
(out / 'compare.json').write_text(json.dumps(comparison, ensure_ascii=False, indent=2))
assert before == after and same_causes
report = read('preview.json')
browser = read('browser.json')
assert browser['errors'] == [] and len(browser['passed']) >= 12
assert (out/'download.md').read_bytes() == (root/'docs/使用手册.md').read_bytes()
book = load_workbook(out/'monthly.xlsx')
assert book.sheetnames == [s['name'] for s in report['sheets']] == ['屏幕构成','品牌与平台']
checked = 0
for sheet in report['sheets']:
    ws = book[sheet['name']]
    assert '202601' in ws['A1'].value and '修正优先' in ws['A1'].value
    assert ws.max_row == len(sheet['rows'])+3 and ws.max_column == len(sheet['headers'])
    for i, row in enumerate([sheet['headers'], *sheet['rows']],3):
        for j, value in enumerate(row,1):
            cell = ws.cell(i,j)
            assert cell.data_type != 'f'
            if isinstance(value, (float,int)):
                assert isclose(cell.value, value)
                assert ('%' in cell.number_format) == ('_' in sheet['metrics'][j-2])
            else:
                assert cell.value == value
            checked += 1
assert book.worksheets[0]['J6'].value == 50
assert book.worksheets[0]['L6'].value == 9 and book.worksheets[0]['M6'].value == 4
assert book.worksheets[1]['C5'].value == .75
dashboard = load_workbook(out/'dashboard.xlsx').active
assert tuple(next(dashboard.iter_rows(min_row=2, min_col=3, values_only=True))) == (1555,1565,2400,1.54,9)
runtime = Path(read('environment.json')['runtime'])
assert runtime.name.startswith('luotu-report-qa-')
with sqlite3.connect((runtime/'analytics.db').as_uri()+'?mode=ro',uri=True) as db:
    source = db.execute('SELECT count(*), sum(sales_qty),sum(sales_amount),sum(coalesce(corrected_sales_qty,sales_qty)) FROM published_items').fetchone()
    assert source == (10,2455,3300,2465)
    assert db.execute('SELECT count(*) FROM published_item_specs').fetchone()[0] == 3
    assert db.execute('SELECT sum(coalesce(corrected_sales_qty,sales_qty)) FROM published_items WHERE clean_job_id=1 AND month=202601 AND week_of_month=0').fetchone()[0] == 50
print(f'{checked} preview cells match Excel, headers/order, totals, growth, shares, number formats and blanks verified')
print('Published count and sums unchanged:', source, '3 specs, dashboard totals, manual bytes and browser checks passed')
print('Full suite failure/error summaries identical:',len(before))
