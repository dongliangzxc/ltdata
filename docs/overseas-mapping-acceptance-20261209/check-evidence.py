"""Independently reconcile browser/API outputs, actual SQL data and downloads."""
import json,sqlite3
from pathlib import Path
from decimal import Decimal
from openpyxl import load_workbook
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[1]
env=json.loads((OUT/'environment.json').read_text())
report=json.loads((OUT/'browser-results.json').read_text())
assert not report.get('failure'),report.get('failure')
assert not report['pageErrors'] and not report['serverErrors']
with sqlite3.connect(f"file:{env['runtime']}/main.db?mode=ro",uri=True) as db:
 db.row_factory=sqlite3.Row
 rows=[dict(r) for r in db.execute('select id,file_id,item_id,platform,month,week_of_month,country_code,brand_raw,brand_std,item_image,item_url,price,sales_qty,sales_amount,extra_data from raw_data order by id')]
 templates=[dict(r) for r in db.execute("select name,platform,mapping,is_builtin from column_templates order by id")]
 jobs=[dict(r) for r in db.execute('select id,status,inserted_rows,skipped_rows from upload_confirm_jobs order by id')]
 assert len(rows)==9,rows
 shopee=next(r for r in rows if r['item_id']=='000123')
 assert shopee['country_code']=='VN' and shopee['month']==202609 and shopee['platform']=='shopee'
 assert Decimal(str(shopee['sales_amount']))==Decimal('1234567.89') and shopee['price']==0
 assert shopee['brand_raw']=='原始品牌' and shopee['brand_std'] is None
 assert shopee['item_image']=='https://example.test/a.png' and shopee['item_url']=='https://example.test/000123'
 assert json.loads(shopee['extra_data'])=={'排名':'1'}
 amazon=next(r for r in rows if r['item_id']=='B0ABC01234')
 assert amazon['country_code']=='US' and amazon['price']==99.5 and amazon['sales_amount']==995
 assert len([r for r in rows if r['item_id']=='OLD-jd'])==2
 assert all(j['status']=='done' for j in jobs)
 assert len([r for r in templates if r['name'].startswith('海外-')])==2
 workbook=load_workbook(OUT/'rawdata-overseas.xlsx',read_only=True,data_only=True)
 records=list(workbook.active.values);header=records[0]
 exported=[dict(zip(header,row)) for row in records[1:]]
 assert len(exported)==2
 exported_shopee=next(r for r in exported if r['商品ID']=='000123')
 assert exported_shopee['国家']=='VN' and exported_shopee['价格']==0
 assert Decimal(str(exported_shopee['销售额']))==Decimal('1234567.89')
 assert (OUT/'downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
 checks={'raw_count':len(rows),'job_count':len(jobs),'exported_rows':len(exported),'browser_checks':len(report['checks']),'rows':rows,'jobs':jobs,'templates':templates,'checks':'SQL/API/Excel/manual reconciliation passed'}
 (OUT/'data-evidence.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2))
 print(json.dumps({k:v for k,v in checks.items() if k not in {'rows','jobs','templates'}},ensure_ascii=False))
