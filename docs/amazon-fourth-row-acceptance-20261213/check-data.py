import os
"""Compare every imported source row to SQL independently of the sales parser."""
import hashlib
import json
import sqlite3
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT / 'outputs/amazon-fourth-row-20261213')))
environment = json.loads((OUT / 'environment.json').read_text())
browser = json.loads((OUT / 'browser-results.json').read_text())
native_id = browser['nativeFile']['id']
source = OUT / 'original.xlsx'
# Normal mode ignores the incorrect serialized dimension and provides an
# independent implementation from the streaming production reader.
workbook = load_workbook(source, read_only=False, data_only=True)
sheet = workbook.worksheets[0]
columns = [str(cell.value).strip() if cell.value is not None else '' for cell in sheet[4]]
data = [dict(zip(columns, values)) for values in sheet.iter_rows(min_row=5, values_only=True)
        if any(value is not None and str(value).strip() for value in values)]
connection = sqlite3.connect(Path(environment['runtime']) / 'main.db')
connection.row_factory = sqlite3.Row
records = {row['item_id']: dict(row) for row in connection.execute('SELECT * FROM raw_data WHERE file_id=?', (native_id,))}
assert len(data) == len(records) == 1742
assert {str(row['ASIN']) for row in data} == set(records)


def number(value, *, integral=False):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or (integral and result != result.to_integral_value()):
            return None
        return result.quantize(Decimal('1' if integral else '.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


numeric_nulls = {field: 0 for field in ['sales_qty', 'sales_amount', 'price']}
for row in data:
    saved = records[str(row['ASIN'])]
    assert saved['platform'] == 'amazon' and saved['month'] == 202609
    assert saved['country_code'] == 'US' and saved['week_of_month'] == 0
    for source_field, target in [('产品名称', 'item_name'), ('主图', 'item_image'), ('URL', 'item_url'), ('品牌', 'brand_raw')]:
        assert saved[target] == row[source_field], (row['ASIN'], target)
    for source_field, target in [('Listing月销量', 'sales_qty'), ('Listing月销额($)', 'sales_amount'), ('实际价格($)', 'price')]:
        expected = number(row[source_field], integral=target == 'sales_qty')
        actual = number(saved[target], integral=target == 'sales_qty')
        assert expected == actual, (row['ASIN'], target, expected, actual)
        numeric_nulls[target] += expected is None
    extra = json.loads(saved['extra_data'])
    for field in ['序号', 'ParentASIN', 'ASIN月销量', 'ASIN月销额($)', '类目路径']:
        if row[field] is not None:
            assert extra[field] == str(row[field]), (row['ASIN'], field)

sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(source) == sha(OUT / 'downloaded-original.xlsx')
assert (OUT / 'downloaded-manual.md').read_bytes() == (ROOT / 'docs/使用手册.md').read_bytes()
result = {'source_rows': len(data), 'sql_rows': len(records), 'all_ids_and_values_match': True,
          'numeric_nulls': numeric_nulls, 'first_sheet_only': True, 'header_row': 4,
          'source_sha256': sha(source), 'original_download_identical': True, 'manual_download_identical': True}
(OUT / 'data-evidence.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
print(json.dumps(result, ensure_ascii=False, indent=2))
workbook.close()
for suffix in ['xlsx', 'xls', 'csv']:
    row=connection.execute('SELECT * FROM raw_data WHERE item_id=?', ('FOURTH-'+suffix,)).fetchone()
    assert row and row['item_name']=='验收第四行商品-'+suffix
    assert row['sales_qty']==10 and row['sales_amount']==995 and row['price']==99.5
    assert row['platform']=='amazon' and row['country_code']=='US' and row['month']==202609
    assert json.loads(row['extra_data'])['扩展项']=='保留'
result['fourth_row_formats_sql_checked']=['xlsx','xls','csv']
(OUT / 'data-evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
connection.close()
