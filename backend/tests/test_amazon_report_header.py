"""Sales report headers, malformed dimensions, original row numbers and scope."""
import io
import re
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.api import upload
from app.models.database import get_db
from app.models.schemas import ColumnTemplate
from app.services.excel_parser import count_data_rows, iter_mapped_chunks, iter_source_chunks
from app.services.import_helper import read_columns
from app.services.overseas_templates import MAPPINGS
from app.services.upload_validation import inspect_upload_values


COLUMNS = ['序号', '主图', '产品名称', 'ASIN', 'URL', 'Listing月销量', 'Listing月销额($)', '实际价格($)', '品牌', '扩展项']
VALUES = [1, 'https://example.test/a.png', '验收净化器', 'B000000001', 'https://www.amazon.com/dp/B000000001', 10, 995, 99.5, '原始品牌', '保留']


def report(path, header_row=4, *, broken_dimension=False, bad_price=False, active_trend=False, columns=None):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '产品'
    sheet.append(['20261008_Top100 202609_Air Purifiers产品看板导出'])
    for _ in range(2, header_row):
        sheet.append(['说明/汇总，不是明细'])
    sheet.append(columns or COLUMNS)
    for i in range(3):
        values = list(VALUES)
        values[3] = f'B00000000{i+1}'
        if i == 0 and bad_price:
            values[7] = '--'
        sheet.append(values)
    trend = workbook.create_sheet('销量趋势')
    trend.append(['ASIN', '202609'])
    trend.append(['TREND', 99999])
    if active_trend:
        workbook.active = 1
    workbook.save(path)
    if broken_dimension:
        source = io.BytesIO(path.read_bytes())
        target = io.BytesIO()
        with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, 'w') as changed:
            for info in original.infolist():
                content = original.read(info.filename)
                if info.filename == 'xl/worksheets/sheet1.xml':
                    content = re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:A1"', content)
                changed.writestr(info, content)
        path.write_bytes(target.getvalue())
    return path


def mapping():
    from app.services.overseas_templates import adapt_mapping
    return adapt_mapping(COLUMNS, MAPPINGS['amazon'][1], 'amazon')


@pytest.mark.parametrize('header_row', [2, 4, 20])
@pytest.mark.parametrize('broken_dimension', [False, True])
def test_report_header_data_count_and_original_warning_rows(tmp_path, header_row, broken_dimension):
    path = report(tmp_path / '202609_amazon_US_report.xlsx', header_row, broken_dimension=broken_dimension, bad_price=True, active_trend=True)
    assert upload._read_columns(path) == COLUMNS
    frames = list(iter_source_chunks(path, chunk_size=2, preserve_values=True))
    assert [len(frame) for frame in frames] == [2, 1]
    assert [int(i) for frame in frames for i in frame.index] == list(range(header_row + 1, header_row + 4))
    assert count_data_rows(path) == 3
    records = [record for batch, _, _ in iter_mapped_chunks(path, mapping(), [], chunk_size=2, tolerate_invalid_numbers=True) for record in batch]
    assert [r['item_id'] for r in records] == ['B000000001', 'B000000002', 'B000000003']
    assert records[0]['price'] is None
    assert records[1]['sales_qty'] == 10 and records[1]['sales_amount'] == 995 and records[1]['price'] == 99.5
    assert records[1]['extra_data']['扩展项'] == '保留'
    warnings = inspect_upload_values(path, mapping(), [], filename_month=202609, filename_platform='amazon')
    assert warnings['total_rows'] == 3 and warnings['issue_count'] == 1
    assert warnings['samples'][0]['row'] == header_row + 1


@pytest.mark.parametrize('kind', ['over_limit', 'missing_field', 'title_only'])
def test_incomplete_report_is_rejected_and_temp_removed(db, tmp_path, monkeypatch, kind):
    path = report(tmp_path / '202609_amazon_US_report.xlsx', 21 if kind == 'over_limit' else 4,
                  columns=['ASIN', '产品名称'] if kind == 'missing_field' else None)
    if kind == 'title_only':
        workbook = Workbook(); workbook.active.append(['产品看板导出']); workbook.save(path)
    monkeypatch.setattr(upload.settings, 'UPLOAD_DIR', str(tmp_path / 'storage'))
    app = FastAPI(); app.include_router(upload.router); app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        response = client.post('/api/upload/headers', files={'file': ('202609_amazon_US.xlsx', path.read_bytes())})
    assert response.status_code == 422
    assert '前20行未找到完整表头' in response.json()['detail']
    assert not list((tmp_path / 'storage/tmp').iterdir())


def test_real_headers_and_validate_use_same_table(db, tmp_path, monkeypatch):
    name, fields = MAPPINGS['amazon']
    db.add(ColumnTemplate(name=name, platform='amazon', mapping=fields, is_builtin=1)); db.commit()
    path = report(tmp_path / '202609_amazon_US_report.xlsx', broken_dimension=True, active_trend=True)
    monkeypatch.setattr(upload.settings, 'UPLOAD_DIR', str(tmp_path / 'storage'))
    app = FastAPI(); app.include_router(upload.router); app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        header = client.post('/api/upload/headers', files={'file': ('202609_amazon_US.xlsx', path.read_bytes())})
        assert header.status_code == 200
        body = header.json()
        assert body['columns'] == COLUMNS and body['suggested_template']['name'] == name
        payload = {'temp_file_id': body['temp_file_id'], 'mapping': body['suggested_template']['mapping']}
        validated = client.post('/api/upload/validate', json=payload)
        assert validated.status_code == 200
        assert validated.json()['total_rows'] == 3 and validated.json()['issue_count'] == 0
        weekly = client.post('/api/upload/validate', json={**payload, 'period_type': 'week', 'week': 5})
        assert weekly.status_code == 200 and weekly.json()['weeks'] == [5]


def test_custom_and_shared_module_headers_remain_first_row(tmp_path):
    path = report(tmp_path / 'custom.xlsx')
    # Shared imports still treat the title as their first-row header.
    assert read_columns(path) == ['20261008_Top100 202609_Air Purifiers产品看板导出']
    workbook = Workbook(); sheet = workbook.active
    sheet.append(['自定义第一列', '自定义第二列'])
    sheet.append(COLUMNS); sheet.append(VALUES); workbook.save(path)
    assert upload._read_columns(path) == ['自定义第一列', '自定义第二列']
    assert len(list(iter_source_chunks(path))[0]) == 2


def test_empty_first_sheet_does_not_import_active_trend(tmp_path):
    workbook = Workbook(); workbook.create_sheet('趋势').append(COLUMNS); workbook.active = 1
    path = tmp_path / '202609_amazon_US_empty.xlsx'; workbook.save(path)
    assert upload._read_columns(path) == []
    assert list(iter_source_chunks(path)) == []
    assert count_data_rows(path) == 0
