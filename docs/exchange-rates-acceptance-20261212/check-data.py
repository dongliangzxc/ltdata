"""Independent SQL and XLSX assertions, no production access."""
import json,sqlite3
from pathlib import Path
import os
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/exchange-rates-20261212'))
env=json.loads((OUT/'environment.json').read_text());before=json.loads((OUT/'data-before.json').read_text())
with sqlite3.connect(Path(env['runtime'])/'main.db') as connection:
    connection.row_factory=sqlite3.Row
    recovered = any(item['name'].startswith('B14') and item['status']=='passed' for item in json.loads((OUT/'browser-results.json').read_text())['checks'])
    for table in ['raw_data','cleaned_data','match_results']:
        after=[dict(row) for row in connection.execute(f'SELECT * FROM {table} ORDER BY id')]
        if table=='cleaned_data' and recovered:
            assert after[:len(before[table])]==before[table]
            extra=after[len(before[table]):]
            assert len(extra)==1 and extra[0]['is_recovered']==1 and extra[0]['price']==10 and extra[0]['sales_amount']==100
            assert extra[0]['raw_data_id']==env['ids']['rows']['amazon-camera-filter_link']['raw_id']
            filtered=connection.execute('SELECT is_recovered FROM filtered_items WHERE id=?',(env['ids']['rows']['amazon-camera-filter_archive']['filter_id'],)).fetchone()
            assert filtered[0]==0
        else:
            assert after==before[table],table+' must remain unchanged'
    rates=[dict(row) for row in connection.execute('SELECT * FROM monthly_exchange_rates')]
    assert len(rates)==2 and {r['platform'] for r in rates}=={'shopee','tiktok'}
book=load_workbook(OUT/'downloaded-template.xlsx',read_only=True)
assert list(next(book.active.values))==['平台','月','国家/地区','换成美金汇率','换成人民币汇率'];book.close()
for name in ['original-export.xlsx','reviewed-export.xlsx']:
    book=load_workbook(OUT/name,read_only=True,data_only=True);found=False
    for sheet in book:
        rows=iter(sheet.values);headers=list(next(rows,()))
        price_header='价格' if '价格' in headers else '原价格'
        sales_header='销售额' if '销售额' in headers else '调整后销售额'
        if price_header not in headers or sales_header not in headers:continue
        for row in rows:
            if row[headers.index(price_header)] in (10,'10') and row[headers.index(sales_header)]==100:found=True
    assert found,name+' must contain original price10/sales100'
    book.close()
assert (OUT/'downloaded-manual.md').read_text()==(ROOT/'docs/使用手册.md').read_text()
print('SQL原始/匹配及存量清洗数据未改变（授权恢复仅新增原币记录）；月度记录删除回退正确；两个真实导出原币正确；模板及手册一致。')
