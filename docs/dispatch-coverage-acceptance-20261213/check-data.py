"""Independent persisted SQL and downloaded artifact checks."""
import json, sqlite3, os
from pathlib import Path
import openpyxl
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/dispatch-coverage-20261213')))
env=json.loads((OUT/'environment.json').read_text());report=json.loads((OUT/'browser-results.json').read_text())
assert len(report['checks'])==13 and all(x['status']=='passed' for x in report['checks'])
assert not report['pageErrors'] and not report['serverErrors']
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
 rows=db.execute('''WITH latest AS (
 SELECT MAX(b.id) id FROM dispatch_batches b LEFT JOIN upload_files f ON f.id=b.file_id
 WHERE b.status='done' GROUP BY COALESCE(NULLIF(b.batch_key,''),NULLIF(f.batch_key,''),CAST(b.file_id AS TEXT))
 ) SELECT r.month,COUNT(d.id),SUM(COALESCE(r.sales_qty,0)) FROM dispatch_items d
 JOIN latest l ON l.id=d.batch_id JOIN raw_data r ON r.id=d.raw_data_id
 WHERE d.category_code='headphone' AND lower(r.platform)='jd' AND r.week_of_month=0
 GROUP BY r.month ORDER BY r.month DESC''').fetchall()
 assert rows==[(202601,5,47),(202512,3,30),(202511,2,20),(202510,1,10),(202509,1,10)],rows
 assert db.execute('SELECT COUNT(*) FROM dispatch_rules').fetchone()[0]==3
 assert db.execute('SELECT is_active FROM dispatch_rules WHERE id=?',(env['ids']['rule'],)).fetchone()[0]==1
 assert db.execute('SELECT COUNT(*) FROM dispatch_batches WHERE file_id=?',(env['ids']['pending_file'],)).fetchone()[0]==2
book=openpyxl.load_workbook(OUT/'dispatch.xlsx',read_only=True,data_only=True)
all_rows=[]
for sheet in book:
 values=list(sheet.values)
 if len(values)>1:all_rows.extend(dict(zip(values[0],row)) for row in values[1:])
book.close()
assert len(all_rows)==12, (len(all_rows),all_rows[:2])
assert sum(row['销量'] or 0 for row in all_rows)==117
assert all(str(row['平台']).lower()=='jd' for row in all_rows)
assert (OUT/'downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
result={'browserGroups':13,'sqlMonths':rows,'downloadRows':12,'downloadSales':117,'manualExact':True,'temporaryRulesRemoved':True,'pageErrors':0,'server500':0}
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
