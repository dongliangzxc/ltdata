"""Compare source cells, actual SQL/API results and actual downloaded workbooks."""
import json,sqlite3,re
from decimal import Decimal
from pathlib import Path
import openpyxl
OUT=Path(__file__).resolve().parent;ROOT=OUT.parents[1]
env=json.loads((OUT/'environment.json').read_text());report=json.loads((OUT/'browser-results.json').read_text());fixtures=json.loads((OUT/'fixtures.json').read_text())
assert not report.get('failure'),report.get('failure')
assert not report['pageErrors'] and not report['serverErrors']
source=openpyxl.load_workbook(fixtures['native'],read_only=True,data_only=True).active
allrows=list(source.values);headers=list(allrows[0]);expected={str(row[headers.index('商品ID')]):dict(zip(headers,row)) for row in allrows[1:] if row[0] is not None}
with sqlite3.connect(f"file:{env['runtime']}/main.db?mode=ro",uri=True) as db:
 db.row_factory=sqlite3.Row
 rows=[dict(r) for r in db.execute('select * from raw_data where file_id=? order by id',(report['nativeFileId'],))]
 assert len(rows)==len(expected)==368
 for r in rows:
  e=expected[r['item_id']];raw=str(e['商品售价']).strip();plain=raw.removeprefix('RM').strip().replace(',','')
  price=None if re.search(r'\d\s*-\s*\d',plain) else Decimal(plain)
  assert r['price_raw']==raw and ((r['price'] is None) if price is None else Decimal(str(r['price']))==price)
  assert Decimal(str(r['sales_amount']))==Decimal(str(e['销售额']))
  assert r['sales_qty']==e['销量'] and r['country_code']=='MY' and r['month']==202607 and r['platform']=='tiktok'
  assert r['brand_raw'] is None and r['brand_std'] is None and r['shop_name']==e['店铺名']
  assert r['item_url']==e['TikTok 官网商品详情页'] and r['item_image']==e['商品图片']
  extra=json.loads(r['extra_data']);assert int(extra['总销量'])==e['总销量']
 count=db.execute('select count(*) from raw_data').fetchone()[0];assert count==378,count
 tasks=[dict(r) for r in db.execute('select id,status,inserted_rows,skipped_rows from upload_confirm_jobs order by id')];assert all(t['status']=='done' for t in tasks)
 original_ids={r['item_id'] for r in rows};assert len(original_ids)==368
with sqlite3.connect(f"file:{env['runtime']}/analytics.db?mode=ro",uri=True) as db:
 db.row_factory=sqlite3.Row
 published=[dict(r) for r in db.execute('select item_id,platform,price,price_raw,sales_qty,sales_amount from published_items order by item_id')]
 assert len(published)==2 and all(r['platform']=='tiktok' for r in published)
 assert published[0]['price_raw']=='RM22.23' and published[1]['price_raw']=='RM118.12 - 199.83' and published[1]['price'] is None
workbook=openpyxl.load_workbook(OUT/'raw-pair.xlsx',read_only=True,data_only=True);r=list(workbook.active.values);exported=[dict(zip(r[0],v)) for v in r[1:]]
assert len(exported)==2 and {r['价格'] for r in exported}=={'RM22.23','RM118.12 - 199.83'}
w=openpyxl.load_workbook(OUT/'native-raw.xlsx',read_only=True,data_only=True);r=list(w.active.values);assert len(r)-1==368
assert (OUT/'downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
summary={'browser_checks':len(report['checks']),'sample_rows':368,'sample_ranges':sum(r['price'] is None for r in rows),'sample_numeric_prices':sum(r['price'] is not None for r in rows),'sample_sales_qty':sum(r['sales_qty'] for r in rows),'sample_sales_amount':str(sum(Decimal(str(r['sales_amount'])) for r in rows)),'all_raw_rows':count,'upload_jobs':len(tasks),'published':published,'sql_source_export_manual_reconciliation':'passed'}
(OUT/'data-evidence.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));print(json.dumps(summary,ensure_ascii=False))
