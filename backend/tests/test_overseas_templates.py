"""Overseas mapping, real headers/quality APIs, parser and migration regression."""
import csv
import importlib.util
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.api import upload
from app.models.database import get_db
from app.models.schemas import ColumnTemplate, Country, Category
from app.services.excel_parser import iter_mapped_chunks
from app.services.import_helper import find_best_template
from app.services.overseas_templates import MAPPINGS, adapt_mapping


def migration():
    path = Path(__file__).parents[1] / 'alembic/versions/p85a1b2c3d4e5_overseas_templates.py'
    spec = importlib.util.spec_from_file_location('overseas_migration', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def seed(db):
    for platform, (name, mapping) in MAPPINGS.items():
        db.add(ColumnTemplate(name=name, platform=platform, mapping=mapping, is_builtin=1))
    db.add_all([Country(code='US', name_cn='美国', currency_code='USD', region='overseas', is_active=1),
                Country(code='VN', name_cn='越南', currency_code='VND', region='overseas', is_active=1),
                Category(code='camera', name='监控摄像头')])
    db.commit()


@pytest.mark.parametrize('platform', ['shopee', 'amazon'])
@pytest.mark.parametrize('suffix', ['', '(₫)', '（USD）', ' ( RM )'])
def test_headers_and_values(db, tmp_path, monkeypatch, platform, suffix):
    seed(db)
    mapping = MAPPINGS[platform][1]
    columns = [col + suffix if field in {'price', 'sales_amount'} else col for col, field in mapping.items()]
    values = {'item_id': '000123' if platform == 'shopee' else 'B0ABC01234', 'item_name': '测试商品',
              'item_image': 'https://example.test/a.png', 'item_url': 'https://example.test/item',
              'brand_raw': '原始品牌', 'price': '0', 'sales_qty': '10', 'sales_amount': '1200.50'}
    path = tmp_path / f'202609_{platform}_US_[监控摄像头].csv'
    with path.open('w', newline='', encoding='utf-8-sig') as file:
        writer = csv.writer(file); writer.writerow(columns); writer.writerow([values[field] for field in mapping.values()])
    monkeypatch.setattr(upload.settings, 'UPLOAD_DIR', str(tmp_path / 'storage'))
    app = FastAPI(); app.include_router(upload.router); app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        response = client.post('/api/upload/headers', files={'file': (path.name, path.read_bytes())})
        assert response.status_code == 200
        body = response.json()
        assert body['suggested_template']['name'] == MAPPINGS[platform][0]
        assert body['match_score'] == 100
        resolved = body['suggested_template']['mapping']
        assert list(resolved.values()) == list(mapping.values())
        assert body['filename_hints']['country_code'] == 'US'
        assert body['filename_hints']['month'] == 202609
        assert body['filename_hints']['platform'] == platform
        report = client.post('/api/upload/validate', json={'temp_file_id': body['temp_file_id'], 'mapping': resolved})
        assert report.status_code == 200 and report.json()['issue_count'] == 0
    rows = list(iter_mapped_chunks(path, resolved, [], tolerate_invalid_numbers=True))[0][0]
    assert rows[0]['item_id'] == values['item_id']
    assert rows[0]['brand_raw'] == '原始品牌' and rows[0]['brand_std'] is None
    assert rows[0]['price'] == 0 and rows[0]['sales_amount'] == 1200.5
    assert db.query(ColumnTemplate).count() == 2


def test_collision_extra_and_module_isolation(db):
    seed(db)
    mapping = MAPPINGS['shopee'][1]
    resolved = adapt_mapping([*mapping, '价格(₫)', '排名'], mapping, 'shopee')
    assert resolved['价格'] == resolved['价格(₫)'] == resolved['排名'] == '__ext__'
    assert resolved['月销售额'] == 'sales_amount'
    assert adapt_mapping(['价格（USD）'], {'价格': 'price', '价格(₫)': 'ref_price'}, 'shopee') == {'价格（USD）': '__ext__'}
    for platform in ['jd', 'tmall', 'kuaishou', None]:
        assert adapt_mapping(['价格(₫)'], mapping, platform) is mapping
    db.add(ColumnTemplate(name='其他模块', module='models', platform='shopee', mapping={'独有': 'price'})); db.commit()
    assert upload._find_best_template(['独有'], db)[0] is None
    # The shared helper used by model/rule/URL imports retains exact semantics.
    assert find_best_template(['价格(₫)'], 'sales', db) == (None, 0)


def test_migration_is_idempotent_and_retains_custom_rules(db, monkeypatch):
    custom = ColumnTemplate(name='海外-虾皮', platform='shopee', mapping={'自定义': 'price'}, is_builtin=0)
    db.add(custom); db.commit()
    module = migration()
    monkeypatch.setattr(module, 'op', Operations(MigrationContext.configure(db.connection())))
    module.upgrade(); module.upgrade(); module.downgrade()
    db.expire_all()
    assert db.query(ColumnTemplate).count() == 2
    assert db.get(ColumnTemplate, custom.id).mapping == {'自定义': 'price'}
    amazon = db.query(ColumnTemplate).filter_by(name='海外-亚马逊').one()
    assert amazon.mapping == MAPPINGS['amazon'][1] and amazon.is_builtin == 1


@pytest.mark.parametrize('value', ['', 'NaN', '1,200', '₫100'])
def test_unit_labels_do_not_clean_invalid_cell_values(tmp_path, value):
    from app.services.upload_validation import inspect_upload_values
    path = tmp_path / 'invalid.csv'
    with path.open('w', encoding='utf-8', newline='') as file:
        writer = csv.writer(file); writer.writerow(['价格(₫)', '月销售额(₫)']); writer.writerow([value, '0'])
    resolved = adapt_mapping(['价格(₫)', '月销售额(₫)'], MAPPINGS['shopee'][1], 'shopee')
    report = inspect_upload_values(path, resolved, [], filename_month=202609, filename_platform='shopee')
    assert report['issue_count'] > 0
