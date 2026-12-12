"""Fourth-row Amazon headers independent of title, across accepted formats."""
import csv

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.api import upload
from app.models.database import get_db
from app.models.schemas import ColumnTemplate
from app.services.excel_parser import count_data_rows, iter_source_chunks, iter_mapped_chunks
from app.services.overseas_templates import MAPPINGS, adapt_mapping
from app.services.upload_validation import inspect_upload_values

COLUMNS = ['ASIN', '产品名称', 'URL', '主图', '品牌', 'Listing月销量', 'Listing月销额（USD）', '实际价格(USD)', '扩展项']
VALUES = ['B000000123', '验收第四行商品', 'https://www.amazon.com/dp/B000000123', 'https://example.test/a.png', '原始品牌', '10', '995', '99.5', '保留']


def fixture(path, *, prefix=None, columns=None, values=None, encoding='utf-8-sig'):
    rows = (prefix if prefix is not None else [['海外月度销售数据', '美国'], [], ['说明：前三行不入库']]) + [columns or COLUMNS, values or VALUES]
    if path.suffix == '.csv':
        with path.open('w', encoding=encoding, newline='') as file:
            csv.writer(file).writerows(rows)
    elif path.suffix == '.xls':
        import xlwt
        book = xlwt.Workbook(); sheet = book.add_sheet('商品')
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                sheet.write(r, c, value)
        book.save(str(path))
    else:
        book = Workbook()
        for row in rows:
            book.active.append(row)
        book.create_sheet('销量趋势').append(['禁止导入趋势'])
        book.active = 1
        book.save(path)
    return path


@pytest.mark.parametrize('suffix,encoding', [('.xlsx', None), ('.xls', None), ('.csv', 'utf-8-sig'), ('.csv', 'gbk')])
@pytest.mark.parametrize('prefix', [None, [[], [], []], [['标题含\n换行'], ['汇总', 'USD'], ['说明']]])
def test_fourth_row_headers_validation_parser_count(db, tmp_path, monkeypatch, suffix, encoding, prefix):
    path = fixture(tmp_path / ('202609_amazon_US.xlsx'.replace('.xlsx', suffix)), prefix=prefix, encoding=encoding)
    db.add(ColumnTemplate(name='海外-亚马逊', platform='amazon', mapping=MAPPINGS['amazon'][1], is_builtin=1)); db.commit()
    monkeypatch.setattr(upload.settings, 'UPLOAD_DIR', str(tmp_path / 'storage'))
    app = FastAPI(); app.include_router(upload.router); app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        response = client.post('/api/upload/headers', files={'file': (path.name, path.read_bytes())})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['columns'] == COLUMNS
        assert body['suggested_template']['name'] == '海外-亚马逊'
        mapping = body['suggested_template']['mapping']
        checked = client.post('/api/upload/validate', json={'temp_file_id': body['temp_file_id'], 'mapping': mapping})
        assert checked.status_code == 200, checked.text
        assert checked.json()['total_rows'] == 1 and checked.json()['issue_count'] == 0
    assert count_data_rows(path) == 1
    frames = list(iter_source_chunks(path, chunk_size=1, preserve_values=True))
    assert [int(index) for frame in frames for index in frame.index] == [5]
    records = [row for batch, _, _ in iter_mapped_chunks(path, mapping, []) for row in batch]
    assert len(records) == 1
    assert records[0]['item_id'] == VALUES[0]
    assert records[0]['price'] == 99.5 and records[0]['sales_qty'] == 10 and records[0]['sales_amount'] == 995
    assert records[0]['extra_data']['扩展项'] == '保留'


@pytest.mark.parametrize('suffix', ['.xlsx', '.xls', '.csv'])
def test_warning_keeps_original_fifth_row(tmp_path, suffix):
    path = fixture(tmp_path / ('202609_amazon_US_warning' + suffix), values=[*VALUES[:7], '--', '保留'])
    report = inspect_upload_values(path, adapt_mapping(COLUMNS, MAPPINGS['amazon'][1], 'amazon'), [], filename_month=202609, filename_platform='amazon')
    assert report['total_rows'] == 1 and report['issue_count'] == 1
    assert report['samples'][0]['row'] == 5


@pytest.mark.parametrize('suffix', ['.xlsx', '.xls', '.csv'])
def test_existing_first_row_and_unrelated_custom_headers(tmp_path, suffix):
    path = fixture(tmp_path / ('202609_amazon_US_first' + suffix), prefix=[])
    assert upload._read_columns(path) == COLUMNS
    assert count_data_rows(path) == 1
    assert list(iter_source_chunks(path))[0].index.tolist() == [2]
    # An unrelated custom table must not start at an arbitrary later row.
    fixture(path, prefix=[['自定义A', '自定义B'], ['内容', '内容'], ['内容', '内容']], columns=['无关列1', '无关列2'], values=['数据1', '数据2'])
    assert upload._read_columns(path) == ['自定义A', '自定义B']


def test_first_row_amazon_header_wins_over_header_like_data(tmp_path):
    path = fixture(tmp_path / '202609_amazon_US_first.xlsx', prefix=[COLUMNS, VALUES, VALUES])
    assert list(iter_source_chunks(path))[0].index.tolist() == [2, 3, 4, 5]


@pytest.mark.parametrize('suffix', ['.xls', '.csv'])
def test_blank_and_duplicate_header_names_match_parser(tmp_path, suffix):
    path = fixture(tmp_path / ('202609_amazon_US_columns' + suffix), columns=[*COLUMNS, '', '重复', '重复'], values=[*VALUES, '空列内容', '甲', '乙'])
    columns = upload._read_columns(path)
    frame = list(iter_source_chunks(path))[0]
    assert columns == list(frame.columns)
    assert columns[-3:] == ['Unnamed: 9', '重复', '重复.1']
    assert frame.iloc[0]['Unnamed: 9'] == '空列内容'


@pytest.mark.parametrize('fourth_row', [False, True])
def test_csv_large_product_description_is_not_rejected(tmp_path, fourth_row):
    path = tmp_path / '202609_amazon_US_large.csv'
    text = '长商品说明' * 40000
    fixture(path, prefix=None if fourth_row else [], values=[*VALUES[:-1], text])
    assert upload._read_columns(path) == COLUMNS
    assert count_data_rows(path) == 1
    frame = list(iter_source_chunks(path, preserve_values=True))[0]
    assert frame.iloc[0]['扩展项'] == text


@pytest.mark.parametrize('token', ['shopee', 'jd', 'tmall', 'taobao', 'douyin', 'kuaishou', 'tiktok', 'unknown', 'amazon_shopee', 'amazon_jd'])
@pytest.mark.parametrize('suffix', ['.xlsx', '.xls', '.csv'])
def test_other_platforms_never_opt_into_fourth_row(tmp_path, token, suffix):
    from app.services.import_helper import read_columns
    path = fixture(tmp_path / (f'202609_{token}_US' + suffix),
                   prefix=[[f'原首列{i}' for i in range(9)], ['说明'] * 9, ['汇总'] * 9])
    if suffix == '.xlsx':
        from openpyxl import load_workbook
        book = load_workbook(path); book.active = 0; book.save(path)
    assert upload._read_columns(path) == read_columns(path)
    frames = list(iter_source_chunks(path, preserve_values=True))
    assert frames[0].index[0] == 2  # Legacy path retains preamble as data, never jumps to row five.


@pytest.mark.parametrize('token', ['amazon', 'AMAZON', 'amz', '亚马逊'])
def test_only_unambiguous_amazon_filename_enables_rule(token):
    from app.services.sales_workbook import is_amazon_file
    assert is_amazon_file('uuid_202609_' + token + '_US.xlsx')
    assert not is_amazon_file('202609_' + token + '_shopee_US.xlsx')
    assert not is_amazon_file('202609_' + token + '_jd_US.xlsx')
    assert not is_amazon_file('202609_notamazon_US.xlsx')


def test_non_amazon_csv_progress_keeps_legacy_physical_lines(tmp_path):
    path = tmp_path / '202609_shopee_VN.csv'
    path.write_text('产品id,商品名\n0001,"商品\n说明"\n\n', encoding='utf-8')
    assert count_data_rows(path) == 3  # Preserve the prior estimate, including a physical newline in a field.


def test_non_amazon_active_sheet_remains_unchanged(tmp_path):
    path = tmp_path / '202609_shopee_VN.xlsx'
    book = Workbook();book.active.append(['第一张']);sheet=book.create_sheet('原active');sheet.append(['产品id','商品名']);sheet.append(['000123','商品']);book.active=1;book.save(path)
    frame=list(iter_source_chunks(path))[0]
    assert list(frame.columns)==['产品id','商品名'] and frame.iloc[0]['产品id']=='000123'
    assert count_data_rows(path)==1
