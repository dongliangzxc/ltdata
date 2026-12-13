"""Independently reconcile browser/API outputs, actual SQL data and downloads."""
import json,sqlite3,os
from pathlib import Path
from decimal import Decimal
from openpyxl import load_workbook
CODE=Path(__file__).resolve().parent
ROOT=CODE.parents[1]
OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/overseas-fuzzy-20261213')))
OUT.mkdir(parents=True,exist_ok=True)
env=json.loads((OUT/'environment.json').read_text())
report=json.loads((OUT/'browser-results.json').read_text())
assert not report.get('failure'),report.get('failure')
assert not report['pageErrors'] and not report['serverErrors']
with sqlite3.connect(f"file:{env['runtime']}/main.db?mode=ro",uri=True) as db:
 db.row_factory=sqlite3.Row
 rows=[dict(r) for r in db.execute('select id,file_id,item_id,platform,month,week_of_month,country_code,brand_raw,brand_std,item_image,item_url,price,sales_qty,sales_amount,extra_data from raw_data order by id')]
 templates=[dict(r) for r in db.execute("select name,platform,mapping,is_builtin from column_templates order by id")]
 jobs=[dict(r) for r in db.execute('select id,status,inserted_rows,skipped_rows from upload_confirm_jobs order by id')]
 assert len(rows)==12,rows
 shopee=next(r for r in rows if r['item_id']=='000123')
 assert shopee['country_code']=='VN' and shopee['month']==202609 and shopee['platform']=='shopee'
 assert Decimal(str(shopee['sales_amount']))==Decimal('1234567.89') and shopee['price']==0
 assert shopee['brand_raw']=='原始品牌' and shopee['brand_std'] is None
 assert shopee['item_image']=='https://example.test/a.png' and shopee['item_url']=='https://example.test/000123'
 assert json.loads(shopee['extra_data'])=={'排名':'1'}
 amazon=next(r for r in rows if r['item_id']=='B0ABC01234')
 assert amazon['country_code']=='US' and amazon['price']==99.5 and amazon['sales_amount']==995
 assert len([r for r in rows if r['item_id']=='OLD-jd'])==2
 for item,country in [('000456','MY'),('000789','VN'),('000790','VN')]:
  record=next(r for r in rows if r['item_id']==item)
  assert record['country_code']==country and record['price']==0.01 and record['sales_amount']==0.02
 clean_jobs=[dict(r) for r in db.execute('select id,platform,row_in,file_ids from clean_jobs order by id')]
 snapshots=[dict(r) for r in db.execute('select clean_job_id,raw_data_id,category_code,platform,dispatch_batch_id from clean_job_items order by id')]
 assert len(snapshots)==4
 shopee_job=next(job for job in clean_jobs if job['platform']=='shopee')
 assert shopee_job['row_in']==3
 shopee_ids={row['id'] for row in rows if row['item_id'] in {'000123','000789','000790'}}
 assert {item['raw_data_id'] for item in snapshots if item['clean_job_id']==shopee_job['id']}==shopee_ids
 for item in snapshots:
  assert item['category_code']=='camera'
  assert db.execute('select count(*) from dispatch_items where batch_id=? and raw_data_id=? and category_code=?',(item['dispatch_batch_id'],item['raw_data_id'],'camera')).fetchone()[0]==1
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
 checks={'raw_count':len(rows),'job_count':len(jobs),'exported_rows':len(exported),'browser_checks':len(report['checks']),'rows':rows,'jobs':jobs,'templates':templates,'clean_jobs':clean_jobs,'snapshots':snapshots,'checks':'SQL/API/Excel/manual reconciliation passed'}
 (OUT/'data-evidence.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2))
 print(json.dumps({k:v for k,v in checks.items() if k not in {'rows','jobs','templates','clean_jobs','snapshots'}},ensure_ascii=False))
