"""Pure synthetic parsing in a temp directory; no business DB or upload writes."""
import csv
import json
import tempfile
from pathlib import Path
from openpyxl import Workbook
from app.api.upload import _read_columns
from app.services.excel_parser import iter_mapped_chunks, count_data_rows
from app.services.import_helper import read_columns
from app.services.overseas_templates import MAPPINGS, adapt_mapping

result = {'amazon_formats': [], 'shopee_formats': [], 'unchanged_platforms': [], 'business_db_writes': 0}
with tempfile.TemporaryDirectory(prefix='overseas-fuzzy-parser-') as folder:
    root = Path(folder)
    for platform in ['amazon', 'shopee']:
        mapping = MAPPINGS[platform][1]
        columns = ['USD商品价格/件' if field == 'price' else '当地月销额【USD】' if field == 'sales_amount' else col for col, field in mapping.items()]
        values = dict(item_id='000123', item_name='合成解析探针', item_image='', item_url='https://example.test/a', brand_raw='原始品牌', price=0, sales_qty=10, sales_amount=1234567.89)
        rows = [columns, [values[field] for field in mapping.values()]]
        for suffix in ['xlsx', 'csv']:
            path = root / f'202609_{platform}_US_probe.{suffix}'
            records = [['合成标题'], [], ['第三行说明'], *rows] if platform == 'amazon' else rows
            if suffix == 'csv':
                with path.open('w', encoding='utf-8-sig', newline='') as stream:
                    csv.writer(stream).writerows(records)
            else:
                book = Workbook()
                for row in records: book.active.append(row)
                book.save(path)
            assert _read_columns(path) == columns
            resolved = adapt_mapping(columns, mapping, platform)
            assert resolved['USD商品价格/件'] == 'price' and resolved['当地月销额【USD】'] == 'sales_amount'
            data = [row for batch, _, _ in iter_mapped_chunks(path, resolved, []) for row in batch]
            assert len(data) == count_data_rows(path) == 1
            assert data[0]['item_id'] == '000123' and data[0]['price'] == 0 and data[0]['sales_amount'] == 1234567.89
            result[platform+'_formats'].append(suffix)
        conflict = adapt_mapping([*columns, '价格(RM)'], mapping, platform)
        assert conflict['USD商品价格/件'] == conflict['价格(RM)'] == '__ext__'
    for platform in ['shopee', 'jd', 'tmall', 'taobao', 'douyin', 'kuaishou', 'tiktok', 'unknown', 'amazon_shopee', 'amazon_jd']:
        path = root / f'202609_{platform}_US_probe.xlsx'
        book = Workbook()
        for row in [['普通首行'], [], ['说明'], *rows]: book.active.append(row)
        book.save(path)
        assert _read_columns(path) == read_columns(path)
        result['unchanged_platforms'].append(platform)
print(json.dumps(result, ensure_ascii=False))
