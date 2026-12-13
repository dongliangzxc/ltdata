"""Overseas fuzzy money headers through recommendation, parsing and supplement."""
import csv

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.api import upload
from app.api.clean import _resolve_supplement_mapping
from app.models.database import get_db
from app.models.schemas import ColumnTemplate
from app.services.excel_parser import iter_mapped_chunks, count_data_rows
from app.services.import_helper import find_best_template
from app.services.overseas_templates import MAPPINGS, adapt_mapping


@pytest.mark.parametrize('platform', ['shopee', 'amazon'])
@pytest.mark.parametrize('price,amount', [
    ('价格(₫)', '月销售额(₫)'), ('商品价格 ₫', '月销售额 / VND'),
    ('USD实际价格', 'Listing月销额 USD'), ('价格【RM】', '月销额【RM】'),
    ('当地货币价格/件', '商品销售额（印尼盾）'), ('  价格 $  ', '销售额'),
])
@pytest.mark.parametrize('suffix', ['.csv', '.xlsx'])
def test_fuzzy_headers_real_api_and_values(db, tmp_path, monkeypatch, platform, price, amount, suffix):
    mapping = MAPPINGS[platform][1]
    columns = [price if field == 'price' else amount if field == 'sales_amount' else col
               for col, field in mapping.items()]
    # Reader trims source headers before recommending mappings.
    normalized = [col.strip() for col in columns]
    values = dict(item_id='000123', item_name='验收商品', item_image='https://example.test/a.png',
                  item_url='https://example.test/000123', brand_raw='原始品牌', price=0,
                  sales_qty=10, sales_amount=1234567.89)
    path = tmp_path / f'202609_{platform}_VN_监控摄像头{suffix}'
    rows = [columns, [values[field] for field in mapping.values()]]
    if suffix == '.csv':
        with path.open('w', encoding='utf-8-sig', newline='') as stream:
            csv.writer(stream).writerows(rows)
    else:
        book = Workbook()
        for row in rows: book.active.append(row)
        book.save(path)
    for p, (name, rules) in MAPPINGS.items():
        db.add(ColumnTemplate(name=name, platform=p, mapping=rules, is_builtin=1))
    db.commit()
    monkeypatch.setattr(upload.settings, 'UPLOAD_DIR', str(tmp_path / 'uploads'))
    app = FastAPI(); app.include_router(upload.router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        response = client.post('/api/upload/headers', files={'file': (path.name, path.read_bytes())})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['match_score'] == 100
        assert body['suggested_template']['name'] == MAPPINGS[platform][0]
        resolved = body['suggested_template']['mapping']
        assert resolved[price.strip()] == 'price'
        assert resolved[amount.strip()] == 'sales_amount'
        report = client.post('/api/upload/validate', json={'temp_file_id': body['temp_file_id'], 'mapping': resolved})
        assert report.status_code == 200 and report.json()['issue_count'] == 0
    parsed = [r for chunk, _, _ in iter_mapped_chunks(path, resolved, []) for r in chunk]
    assert len(parsed) == count_data_rows(path) == 1
    assert parsed[0]['price'] == 0 and parsed[0]['sales_amount'] == 1234567.89
    assert parsed[0]['item_id'] == '000123'
    template = db.query(ColumnTemplate).filter_by(platform=platform).one()
    for template_id in [None, template.id]:
        supplement, ignored = _resolve_supplement_mapping(db, normalized, template_id)
        assert supplement == resolved and ignored == []
    assert template.mapping == mapping  # no mutation of stored rules


@pytest.mark.parametrize('platform', ['amazon', 'shopee'])
def test_fuzzy_conflicts_extras_and_explicit_template(platform):
    mapping = MAPPINGS[platform][1]
    columns = ['价格', 'USD商品价格', '月销售额', 'Listing月销额/USD', '价格计算后的销额', '排名', '销量/VND']
    resolved = adapt_mapping(columns, mapping, platform)
    assert all(resolved[column] == '__ext__' for column in columns)
    # A deliberate saved mapping remains authoritative, including ignore/extra.
    assert adapt_mapping(['商品价格/RM'], {'商品价格/RM': 'ref_price'}, platform) == {'商品价格/RM': 'ref_price'}
    assert adapt_mapping(['商品价格/RM'], {'商品价格/RM': '__ext__'}, platform) == {'商品价格/RM': '__ext__'}
    assert adapt_mapping(['商品价格/RM'], {'价格': 'price', '实际价格': 'ref_price'}, platform) == {'商品价格/RM': '__ext__'}
    assert adapt_mapping(['价格计算后的销额'], mapping, platform)['价格计算后的销额'] == 'sales_amount'


def test_other_modules_platforms_and_exact_custom_rules_are_unchanged(db):
    mapping = {'价格': 'price', '月销售额': 'sales_amount'}
    for platform in ['jd', 'tmall', 'taobao', 'douyin', 'kuaishou', 'tiktok', None]:
        assert adapt_mapping(['USD价格', '月销额 RM'], mapping, platform) is mapping
    for module in ['models', 'attr', 'url']:
        db.add(ColumnTemplate(module=module, platform='amazon', name=module, mapping=mapping))
    db.commit()
    assert upload._find_best_template(['USD价格', '月销额 RM'], db) == (None, 0)
    for module in ['models', 'attr', 'url']:
        assert find_best_template(['USD价格', '月销额 RM'], module, db) == (None, 0)


@pytest.mark.parametrize('suffix', ['.csv', '.xlsx', '.xls'])
def test_amazon_fourth_row_with_fuzzy_money_headers(tmp_path, suffix):
    from tests.test_amazon_fourth_row import fixture, COLUMNS
    columns = [*COLUMNS]
    columns[6:8] = ['商品月销售额 / USD', 'USD商品价格/件']
    path = fixture(tmp_path / f'202609_amazon_US{suffix}', columns=columns)
    assert upload._read_columns(path) == columns
    mapping = adapt_mapping(columns, MAPPINGS['amazon'][1], 'amazon')
    rows = [r for batch, _, _ in iter_mapped_chunks(path, mapping, []) for r in batch]
    assert len(rows) == count_data_rows(path) == 1
    assert rows[0]['price'] == 99.5 and rows[0]['sales_amount'] == 995
