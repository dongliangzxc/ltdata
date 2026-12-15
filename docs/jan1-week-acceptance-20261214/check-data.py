import os
"""Assert persisted calendar keys, amounts, task snapshots and downloaded files."""
from pathlib import Path
import json,sqlite3,hashlib
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/jan1-week-20261214')))
env=json.loads((OUT/'environment.json').read_text());runtime=Path(env['runtime'])
with sqlite3.connect(runtime/'main.db') as db:
    db.row_factory=sqlite3.Row
    rows=[dict(r) for r in db.execute('SELECT month,week_of_month,week,sales_qty,sales_amount,item_id FROM raw_data ORDER BY week_of_month')]
    assert [(r['month'],r['week_of_month'],r['sales_qty'],r['sales_amount']) for r in rows]==[(202612,0,6,60),(202612,2,5,50),(202512,202601,1,10),(202612,202652,2,20),(202612,202701,3,30),(202701,202702,4,40)],rows
    assert sum(r['sales_qty'] for r in rows)==21
    jobs=[dict(r) for r in db.execute('SELECT id,source_scope,week_of_month,status FROM clean_jobs ORDER BY week_of_month')]
    assert sorted(j['week_of_month'] for j in jobs)==[0,2,202601,202652,202701,202702]
    assert db.execute('SELECT count(*) FROM cleaned_data').fetchone()[0]==6
    assert db.execute('SELECT count(*) FROM clean_job_items').fetchone()[0]==6
with sqlite3.connect(runtime/'analytics.db') as db:
    published=[list(r) for r in db.execute('SELECT month,week_of_month,sales_qty FROM published_items ORDER BY week_of_month')]
    assert published==[[r['month'],r['week_of_month'],r['sales_qty']] for r in rows]
sheet=list(load_workbook(OUT/'raw-2027W01.xlsx').active.values)
assert len(sheet)==2 and sheet[1][sheet[0].index('周次')]=='2027W01'
for filename in ['raw-2027W01.xlsx','dispatch-2027W01.xlsx']:
    book=load_workbook(OUT/filename)
    candidates=[list(s.values) for s in book if s.max_row>1]
    assert len(candidates)==1 and len(candidates[0])==2
    headers,row=candidates[0]
    assert (row[headers.index('月份')],row[headers.index('周次')],row[headers.index('销量')],row[headers.index('销售额')])==(202612,'2027W01',3,30)

dispatch=load_workbook(OUT/'dispatch-2027W01.xlsx');assert any('2027W01' in row for sheet in dispatch for row in sheet.values)
assert (OUT/'downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
report=json.loads((OUT/'browser-results.json').read_text());assert all(c['status']=='passed' for c in report['checks']);assert not report.get('failure');assert not report['pageErrors'];assert not report['serverErrors']
files=['backend/app/services/data_period.py','frontend/src/utils/dataPeriod.ts','frontend/src/components/DataPeriodFilter.tsx','frontend/src/components/YearWeekSelect.tsx','frontend/src/pages/Dispatch/index.tsx','frontend/src/pages/Workbench/index.tsx','frontend/src/pages/Clean/index.tsx','frontend/src/pages/Upload/index.tsx','frontend/src/pages/Manual/content.json','docs/使用手册.md','backend/tests/test_jan1_year_weeks.py']
(OUT/'data-verification.json').write_text(json.dumps({'raw':rows,'jobs':jobs,'published':published,'total_quantity':21,'download_rows':1,'manual_equal':True,'source_sha256':{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in files}},ensure_ascii=False,indent=2))
print('SQL / downloaded Excel / manual / browser results verified')
