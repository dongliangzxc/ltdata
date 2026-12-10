"""FastMoss mapping: source semantics, prices, country consistency and regressions."""
import csv
import importlib.util
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.api import upload
from app.models.database import get_db
from app.models.schemas import ColumnTemplate, Country, UploadConfirmJob
from app.services.tiktok import MAPPING, NAME, numeric_price, price_values, check_country
from app.services.excel_parser import iter_mapped_chunks
from app.services.filename_metadata import parse_filename_metadata
from app.services.upload_validation import inspect_upload_values
from app.services.price_values import record_price_range, price_range
from app.utils.url_utils import extract_item_id


@pytest.mark.parametrize('value,expected', [
 ('RM22.23',(Decimal('22.23'),Decimal('22.23'))),('RM118.12  - 199.83',(Decimal('118.12'),Decimal('199.83'))),
 (' RM 0 ',(Decimal(0),Decimal(0))),('0-0',(Decimal(0),Decimal(0))),('3.14',(Decimal('3.14'),Decimal('3.14'))),
 ('RM9999999999.99',(Decimal('9999999999.99'),Decimal('9999999999.99'))),
 ('RM1,200',(Decimal('1200'),Decimal('1200'))),('RM1,630.92 - 1,684.96',(Decimal('1630.92'),Decimal('1684.96'))),
 ('RM1,23,456',None),('RM200-100',None),('RM-1',None),('RM12,34',None),('RMNaN',None),('RM1.234',None),('RM10000000000',None),
 ('USD100',None),('',None),(None,None),('RM1-RM2',None),('RM1-2-3',None),
])
def test_price_quotations(value, expected):
 assert price_values(value)==expected
 assert numeric_price(value)==(str(expected[0]) if expected and '-' not in str(value) else None)


def source(tmp_path, prices=('RM22.23','RM118.12  - 199.83'), countries=None, suffix='.csv'):
 rows=[]
 for index,price in enumerate(prices):
  values={'商品名称':f'验收投影仪{index}','商品ID':f'000173000000000000{index}','商品图片':'https://example.test/image.png',
   '店铺名':'验收店铺','商品售价':price,'国家/地区':(countries or ['MY']*len(prices))[index],'商品分类':'投影仪',
   '销量':10,'销售额':199.99,'总销量':99999,'总销售额':999999.99,
   'TikTok 官网商品详情页':f'https://shop.tiktok.com/view/product/000173000000000000{index}?region=MY',
   'FastMoss 商品详情页':'https://www.fastmoss.com/test','商品状态':'在售'}
  rows.append([values.get(c,'-') for c in MAPPING])
 path=tmp_path/('商品搜索_TT销量榜_202607-马来西亚'+suffix)
 if suffix=='.csv':
  with path.open('w',encoding='utf-8-sig',newline='') as f:
   writer=csv.writer(f);writer.writerow(MAPPING);writer.writerows(rows)
 else:
  from openpyxl import Workbook
  w=Workbook();s=w.active;s.append(list(MAPPING))
  for row in rows:s.append(row)
  w.save(path)
 return path


@pytest.fixture
def client(db,tmp_path,monkeypatch):
 db.add_all([Country(code='MY',name_cn='马来西亚',currency_code='MYR',region='overseas',is_active=1),
  Country(code='US',name_cn='美国',currency_code='USD',region='overseas',is_active=1),
  Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),
  ColumnTemplate(name=NAME,platform='tiktok',mapping=MAPPING,is_builtin=1)])
 db.commit();monkeypatch.setattr(upload.settings,'UPLOAD_DIR',str(tmp_path/'storage'))
 app=FastAPI();app.include_router(upload.router);app.dependency_overrides[get_db]=lambda:db
 return TestClient(app)


@pytest.mark.parametrize('alias',['TK','tk','TT','TikTok','tiktok','TT销量榜'])
def test_filename_aliases(client,db,alias):
 hints=parse_filename_metadata(f'商品搜索_{alias}_202607-马来西亚.xlsx',db)
 assert (hints.platform,hints.month,hints.country_code)==('tiktok',202607,'MY')
 assert parse_filename_metadata('商品搜索_TT销量榜amazon_202607-马来西亚.xlsx',db).platform is None
 assert parse_filename_metadata('202607_TK_amazon_MY.xlsx',db).platform_ambiguous


@pytest.mark.parametrize('suffix',['.csv','.xlsx'])
def test_native_headers_and_period_data(client,db,tmp_path,suffix):
 path=source(tmp_path,suffix=suffix)
 h=client.post('/api/upload/headers',files={'file':(path.name,path.read_bytes())})
 assert h.status_code==200;h=h.json();assert h['suggested_template']['name']==NAME
 assert h['match_score']==100 and len(h['columns'])==19
 payload={'temp_file_id':h['temp_file_id'],'mapping':h['suggested_template']['mapping']}
 v=client.post('/api/upload/validate',json=payload);assert v.status_code==200 and v.json()['issue_count']==0
 records=list(iter_mapped_chunks(path,MAPPING,[],source_platform='tiktok',tolerate_invalid_numbers=True))[0][0]
 assert records[0]['item_id']=='0001730000000000000'
 assert records[0]['price']==22.23 and records[0]['price_raw']=='RM22.23'
 assert records[1]['price'] is None and records[1]['price_raw']=='RM118.12  - 199.83'
 assert records[0]['sales_qty']==10 and records[0]['sales_amount']==199.99
 assert records[0]['extra_data']['总销量']=='99999' and records[0]['extra_data']['国家/地区']=='MY'
 assert records[0]['brand_raw'] is None and records[0]['shop_name']=='验收店铺'
 assert records[0]['category_lv1']=='投影仪'
 assert db.query(UploadConfirmJob).count()==0


def test_country_mismatch_and_missing_country_do_not_create_jobs(client,db,tmp_path):
 path=source(tmp_path)
 h=client.post('/api/upload/headers',files={'file':(path.name,path.read_bytes())}).json()
 for country,status in [('US',422),('CN',400)]:
  r=client.post('/api/upload/confirm',json={'temp_file_id':h['temp_file_id'],'mapping':MAPPING,'country_code':country,'quality_reviewed':True})
  assert r.status_code==status
 unknown=client.post('/api/upload/headers',files={'file':('202607_TK_unknown.csv',path.read_bytes())}).json()
 assert client.post('/api/upload/confirm',json={'temp_file_id':unknown['temp_file_id'],'mapping':MAPPING,'quality_reviewed':True}).status_code==400
 assert db.query(UploadConfirmJob).count()==0
 mixed=source(tmp_path,countries=['MY','US'])
 with pytest.raises(ValueError,match='国家'):check_country(mixed,'MY')


def test_country_mismatch_across_chunks(tmp_path,monkeypatch):
 import pandas as pd
 from app.services import excel_parser
 monkeypatch.setattr(excel_parser,'iter_source_chunks',lambda *a,**k:iter([pd.DataFrame({'国家/地区':['MY']}),pd.DataFrame({'国家/地区':['US']})]))
 with pytest.raises(ValueError,match='多个国家'):check_country(tmp_path/'source.csv',None)


def test_invalid_values_and_other_platform_isolation(tmp_path):
 path=source(tmp_path,prices=['RM200-100','RMNaN','RM12,34'])
 report=inspect_upload_values(path,MAPPING,[],filename_month=202607,filename_platform='tiktok')
 assert report['counts']['invalid_number']==3
 valid=source(tmp_path)
 for platform in ['shopee','amazon','kuaishou',None]:
  report=inspect_upload_values(valid,MAPPING,[],filename_month=202607,filename_platform=platform or 'jd')
  assert report['counts']['invalid_number']==2
  row=list(iter_mapped_chunks(valid,MAPPING,[],source_platform=platform,tolerate_invalid_numbers=True))[0][0][0]
  assert row['price'] is None and 'price_raw' not in row


def test_price_correction_range_detection_is_platform_scoped():
 for platform in ['tiktok','kuaishou','jd']:
  row=SimpleNamespace(platform=platform,price_raw='RM1 - 2')
  assert (record_price_range(row) is not None)==(platform=='tiktok')
 assert record_price_range(SimpleNamespace(platform='tiktok',price_raw='RM1')) is None
 assert record_price_range(SimpleNamespace(platform='tiktok',price_raw='RM0-0'))==(Decimal(0),Decimal(0))
 assert price_range('RM1-2') is None
 assert record_price_range(SimpleNamespace(platform='kuaishou',price_raw='1-2'))==(Decimal(1),Decimal(2))


@pytest.mark.parametrize('url,expected',[
 ('https://shop.tiktok.com/view/product/000123?region=MY',('tiktok','000123')),
 ('https://www.tiktok.com/view/product/123',('tiktok','123')),
 ('https://shop.tiktok.com.evil.test/view/product/123',None),
 ('https://www.fastmoss.com/zh/e-commerce/detail/123',None),
 ('https://shop.tiktok.com/view/product/abc',None),
])
def test_official_product_links(url,expected):assert extract_item_id(url)==expected


def test_aliases_in_downstream_services():
 from app.services.model_db_importer import normalize_platform,extract_item_id as model_id
 from app.services.clean_task_snapshot import normalize_platform as task_platform
 from app.api.url_mapping_api import _PLATFORM_MAP
 for value in ['TK','tk','TT','TikTok','tiktok']:
  assert normalize_platform(value)==task_platform(value)=='tiktok'
  assert _PLATFORM_MAP[value]=='tiktok'
  assert _PLATFORM_MAP[value.upper()]=='tiktok'
 assert model_id('https://shop.tiktok.com/view/product/000123?region=MY','tiktok')=='000123'


def test_migration_is_idempotent_and_keeps_existing_custom_template(db,monkeypatch):
 path=Path(__file__).parents[1]/'alembic/versions/p86a1b2c3d4e5_tiktok_template.py'
 spec=importlib.util.spec_from_file_location('tk_migration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 monkeypatch.setattr(module,'op',Operations(MigrationContext.configure(db.connection())))
 module.upgrade();module.upgrade();module.downgrade()
 template=db.query(ColumnTemplate).one();assert template.mapping==MAPPING and template.platform=='tiktok'
 template.mapping={'自定义':'price'};template.is_builtin=0;db.flush();module.upgrade();db.expire_all()
 assert db.query(ColumnTemplate).one().mapping=={'自定义':'price'}
