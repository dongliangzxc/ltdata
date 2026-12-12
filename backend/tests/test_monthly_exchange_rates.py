"""Monthly FX contract: atomic import, newest pair, currencies, compatibility and access."""
from io import BytesIO
from types import SimpleNamespace
import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError

from tests.test_countries_api import client as country_client, seed_cn
from app.api.countries_api import router
from app.models.schemas import Country, ExchangeRate, MonthlyExchangeRate, RawDataRecord
from app.services.currency_service import build_rate_map, currency_amounts, build_rate_options
from app.services.monthly_exchange_rates import HEADERS, MAX_BYTES, parse_workbook, import_rates


def workbook(rows, headers=HEADERS):
    book = Workbook()
    book.active.append(headers)
    for row in rows:
        book.active.append(row)
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


@pytest.fixture
def client(country_client):
    seed_cn(country_client)
    with country_client.Session() as db:
        db.add_all([
            Country(code='US', name_cn='美国', name_en='United States', currency_code='USD', is_active=1, region='overseas'),
            Country(code='DE', name_cn='德国', currency_code='EUR', is_active=1, region='overseas'),
            Country(code='JP', name_cn='日本', currency_code='JPY', is_active=0, region='overseas'),
        ])
        db.commit()
    return country_client


def upload(client, rows, **kwargs):
    return client.post('/api/monthly-exchange-rates/import', files={'file': ('rates.xlsx', workbook(rows, **kwargs), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})


def test_import_latest_per_pair_update_older_delete_and_legacy(client):
    rows = [['亚马逊',202610,'德国',1.1,7], ['amazon',202612,'DE',1.2,8],
            ['虾皮',202611,'DE',1.3,9], ['TK',202611,'美国',1,7.2]]
    assert upload(client, rows).json() == {'inserted':4,'updated':0,'total':4}
    # Latest is greatest month, independent of insertion order and product data month.
    assert upload(client, [['amz',202609,'DE',0.8,6]]).status_code == 200
    with client.Session() as db:
        db.add(ExchangeRate(country_code='DE',currency_code='EUR',rate_to_cny=5))
        db.commit()
        rates = build_rate_map(db)
        row = SimpleNamespace(country_code='DE', platform='AMAZON', month=202001, price=10, ref_price=20, sales_amount=100)
        values = currency_amounts(row, rates, 12)
        assert (values['price_usd'],values['price_cny'],values['sales_amount_usd'],values['sales_amount_cny']) == (12,80,120,800)
        assert values['adjusted_price_usd'] == 14.4 and values['adjusted_price_cny'] == 96
        assert values['ref_price_usd'] == 24 and values['exchange_rate_month'] == 202612
        row.platform='虾皮'
        assert currency_amounts(row,rates)['price_cny'] == 90
        row.platform='TK'
        assert currency_amounts(row,rates)['price_cny'] == 50 # legacy; not another platform's DE rate
        opts=build_rate_options(db)
        assert any(r.get('platform')=='amazon' and r['rate_month']==202612 for r in opts)
    assert upload(client,[['亚马逊',202612,'DE',1.4,10]]).json()=={'inserted':0,'updated':1,'total':1}
    records=client.get('/api/monthly-exchange-rates').json()
    current=[r for r in records if r['platform']=='amazon' and r['is_current']]
    assert len(current)==1 and current[0]['month']==202612
    assert client.delete('/api/monthly-exchange-rates/'+str(current[0]['id'])).status_code==200
    current=[r for r in client.get('/api/monthly-exchange-rates').json() if r['platform']=='amazon' and r['is_current']]
    assert len(current)==1 and current[0]['month']==202610
    assert client.delete('/api/monthly-exchange-rates/999999').status_code==404


@pytest.mark.parametrize('bad,fragment',[
    (['UNKNOWN',202612,'US',1,7],'平台'),
    (['TK',202613,'US',1,7],'YYYYMM'), (['TK',202614,'US',1,7],'YYYYMM'),
    (['TK',202600,'US',1,7],'YYYYMM'), (['TK','2026-12','US',1,7],'YYYYMM'),
    (['TK',202612,'未知',1,7],'国家'), (['TK',202612,'JP',1,7],'启用'),
    (['TK',202612,'CN',1,7],'海外'), (['TK',202612,None,1,7],'国家'),
    (['TK',202612,'US',0,7],'大于0'), (['TK',202612,'US',-1,7],'大于0'),
    (['TK',202612,'US',1,0],'大于0'), (['TK',202612,'US',None,7],'正数'),
    (['TK',202612,'US','=1+1',7],'正数'), (['TK',202612,'US','NaN',7],'大于0'),
    (['TK',202612,'US','inf',7],'大于0'), (['TK',202612,'US',True,7],'正数'),
    (['TK',202612,'US',1.123456789,7],'8位'), (['TK',202612,'US',10000000000,7],'小于'),
    (['TK',202612,'US',1,7,'extra'],'多余'),
])
def test_invalid_row_rolls_back_entire_file_including_existing_update(client,bad,fragment):
    assert upload(client,[['TK',202611,'US',1,7]]).status_code==200
    response=upload(client,[['TK',202611,'US',2,9],bad])
    assert response.status_code==400, response.text
    assert '第3行' in response.json()['detail'] and fragment in response.json()['detail']
    rows=client.get('/api/monthly-exchange-rates').json()
    assert len(rows)==1 and rows[0]['rate_to_cny']==7 and rows[0]['rate_to_usd']==1


def test_duplicate_normalized_combinations_empty_header_file_limits(client, monkeypatch):
    assert upload(client,[['TK',202612,'US',1,7],['tiktok',202612,'美国',1,7]]).status_code==400
    assert upload(client,[]).status_code==400
    assert upload(client,[['TK',202612,'US',1,7]],headers=['错']*5).status_code==400
    assert client.post('/api/monthly-exchange-rates/import',files={'file':('a.csv',b'x')}).status_code==400
    assert client.post('/api/monthly-exchange-rates/import',files={'file':('a.xlsx',b'broken')}).status_code==400
    assert client.post('/api/monthly-exchange-rates/import').status_code==422
    with client.Session() as db:
        with pytest.raises(ValueError,match='5MB'):parse_workbook(b'a'*(MAX_BYTES+1),db)
        import app.services.monthly_exchange_rates as service
        monkeypatch.setattr(service,'MAX_ROWS',1)
        with pytest.raises(ValueError,match='10000'):parse_workbook(workbook([['TK',202612,'US',1,7]]*2),db)
    assert client.get('/api/monthly-exchange-rates').json()==[]


def test_minimum_precision_blank_rows_country_alias_permissions_and_template(client):
    response=client.get('/api/monthly-exchange-rates/template')
    assert response.status_code==200
    book=load_workbook(BytesIO(response.content),read_only=True)
    assert list(next(book.active.values))==HEADERS
    book.close()
    assert upload(client,[[None]*5,['TT',202601,'United States',0.00000001,9999999999.99999999]]).status_code==400 # Excel float rounds above maximum
    assert upload(client,[[None]*5,['TT',202601,'United States',0.00000001,7.12345678]]).status_code==200
    ident=client.get('/api/monthly-exchange-rates').json()[0]['id']
    client.current_user.is_admin=0
    assert client.get('/api/monthly-exchange-rates').status_code==403
    assert client.get('/api/monthly-exchange-rates/template').status_code==403
    assert upload(client,[['TK',202612,'US',1,7]]).status_code==403
    assert client.delete('/api/monthly-exchange-rates/'+str(ident)).status_code==403
    assert client.get('/api/exchange-rates/options').status_code==200
    client.current_user.is_admin=1
    assert len(client.get('/api/monthly-exchange-rates').json())==1


def test_inactive_country_missing_rate_zero_null_and_original_unchanged(client):
    assert upload(client,[['TK',202612,'US',1,7]]).status_code==200
    with client.Session() as db:
        row=RawDataRecord(file_id=1,country_code='US',platform='TK',price=0,sales_amount=100)
        db.add(row);db.commit()
        before=(row.price,row.sales_amount)
        values=currency_amounts(row,build_rate_map(db))
        assert values['price_usd']==0 and values['price_cny']==0 and values['ref_price_usd'] is None
        db.query(Country).filter_by(code='US').one().is_active=0;db.commit()
        values=currency_amounts(row,build_rate_map(db))
        assert values['price_usd'] is None and values['price_cny'] is None
        assert (row.price,row.sales_amount)==before
    assert not client.get('/api/monthly-exchange-rates').json()[0]['is_current']


def test_concurrent_unique_key_conflict_is_atomic(db):
    row=dict(platform='amazon',country_code='US',month=202612,currency_code='USD',rate_to_usd=1,rate_to_cny=7)
    import_rates(db,[row],'a')
    db.add(MonthlyExchangeRate(**row))
    with pytest.raises(IntegrityError):db.commit()
    db.rollback()
    assert db.query(MonthlyExchangeRate).count()==1


def test_migration_preserves_legacy_and_downgrades():
    path=Path(__file__).parents[1]/'alembic/versions/p89a1b2c3d4e5_monthly_exchange_rates.py'
    spec=importlib.util.spec_from_file_location('monthly_fx_migration',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite:///:memory:')
    with engine.begin() as connection:
        connection.exec_driver_sql('CREATE TABLE exchange_rates (id INTEGER PRIMARY KEY, rate_to_cny NUMERIC)')
        connection.exec_driver_sql('INSERT INTO exchange_rates VALUES (1, 7.2)')
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            assert 'monthly_exchange_rates' in inspect(connection).get_table_names()
            assert connection.exec_driver_sql('SELECT rate_to_cny FROM exchange_rates').scalar_one()==7.2
            module.downgrade()
        assert 'monthly_exchange_rates' not in inspect(connection).get_table_names()
        assert connection.exec_driver_sql('SELECT COUNT(*) FROM exchange_rates').scalar_one()==1


def test_multiple_sheets_and_uncompressed_limit(client):
    book=Workbook();book.active.append(HEADERS);book.create_sheet('extra')
    stream=BytesIO();book.save(stream)
    assert client.post('/api/monthly-exchange-rates/import',files={'file':('a.xlsx',stream.getvalue())}).status_code==400
    from zipfile import ZipFile, ZIP_DEFLATED
    stream=BytesIO()
    with ZipFile(stream,'w',compression=ZIP_DEFLATED) as archive:
        archive.writestr('large.xml',b'a'*(50*1024*1024+1))
    response=client.post('/api/monthly-exchange-rates/import',files={'file':('a.xlsx',stream.getvalue())})
    assert response.status_code==400 and '50MB' in response.json()['detail']


def test_mysql_table_and_unique_constraint_compile():
    from sqlalchemy.schema import CreateTable, CreateIndex
    from sqlalchemy.dialects import mysql
    dialect=mysql.dialect()
    ddl=str(CreateTable(MonthlyExchangeRate.__table__).compile(dialect=dialect))
    assert 'UNIQUE (platform, country_code, month)' in ddl
    assert 'NUMERIC(18, 8)' in ddl
    for index in MonthlyExchangeRate.__table__.indexes:
        assert 'CREATE INDEX' in str(CreateIndex(index).compile(dialect=dialect))


def test_import_conflict_rolls_back_all_rows(db):
    from sqlalchemy import event
    row=dict(platform='amazon',country_code='US',month=202612,currency_code='USD',rate_to_usd=1,rate_to_cny=7)
    # Inject an actual conflicting insert at the same flush boundary as a competing transaction.
    def conflict(session, context, instances):
        session.add(MonthlyExchangeRate(**row))
    event.listen(db,'before_flush',conflict,once=True)
    with pytest.raises(ValueError,match='其他操作更新'):
        import_rates(db,[row],'a')
    assert db.query(MonthlyExchangeRate).count()==0


def test_all_affected_api_payloads_use_same_rates(client):
    from app.api import clean,match_api,rules_api
    from app.models.schemas import UploadFileRecord,CleanJobRecord,CleanedDataRecord,MatchResult,FilteredItem,Category,ModelRecord
    for router in (clean.router,match_api.router,rules_api.router):client.app.include_router(router)
    assert upload(client,[['亚马逊',202612,'DE',1.2,8],['虾皮',202611,'DE',1.3,9]]).status_code==200
    with client.Session() as db:
        db.add(Category(code='camera',name='相机'))
        up=UploadFileRecord(filename='fx.xlsx',platform='amazon',country_code='DE');db.add(up);db.flush()
        job=CleanJobRecord(file_ids=[up.id],category_code='camera',status='reviewing');db.add(job);db.flush()
        model=ModelRecord(brand_code='FX',category_code='camera',model_code='FX');db.add(model);db.flush()
        ids={}
        for state in ['pending','confirmed','filter_link','filter_archive']:
            raw=RawDataRecord(file_id=up.id,country_code='DE',platform='amazon',item_name=state,price=10,ref_price=20,sales_qty=10,sales_amount=100);db.add(raw);db.flush()
            if state.startswith('filter'):
                db.add(FilteredItem(clean_job_id=job.id,raw_data_id=raw.id,intervention_rule_id=999 if state=='filter_archive' else None))
            else:
                db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=raw.id,country_code='DE',platform='amazon',price=10,sales_amount=100))
                mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=model.id,match_status=state,adjusted_price=12);db.add(mr);db.flush();ids[state]=mr.id
        db.commit();job_id=job.id
    urls=[f'/api/clean/jobs/{job_id}/preview',f'/api/match/{job_id}/pending',f'/api/match/{job_id}/reviewed',f'/api/rules/filtered-items?clean_job_id={job_id}']
    urls += [f'/api/clean/jobs/{job_id}/matched?group={group}' for group in ['mapping','other','interference_link','interference_archive']]
    for url in urls:
        response=client.get(url);assert response.status_code==200,response.text
        assert response.json()['items'],url
        for row in response.json()['items']:
            assert row['price_cny']==80 and row['price_usd']==12,url
            assert row['sales_amount_cny']==800 and row['sales_amount_usd']==120,url
            assert row['exchange_rate_month']==202612,url
    detail=client.get(f'/api/match/items/{ids["confirmed"]}/review-detail')
    assert detail.status_code==200,detail.text
    assert detail.json()['adjusted_price_cny']==96 and detail.json()['adjusted_price_usd']==14.4
    result=client.patch(f'/api/match/{ids["confirmed"]}/coefficient',json={'coefficient':1.5})
    assert result.status_code==200,result.text
    assert result.json()['price_usd']==12 and result.json()['exchange_rate_month']==202612


@pytest.mark.parametrize('amount,rate,expected', [('1.005',1,1.01),('2.675',1,2.68),('-1.005',1,-1.01),(0,1,0),('NaN',1,None),('inf',1,None),('bad',1,None),(None,1,None),(10,None,None)])
def test_currency_rounding_and_invalid_values(amount,rate,expected):
    from app.services.currency_service import amount_to_cny
    assert amount_to_cny(amount,rate)==expected


def test_import_concurrent_response_is_retryable(client,monkeypatch):
    import app.services.monthly_exchange_rates as service
    def conflict(*args):raise service.RateImportConflict('汇率正被其他操作更新，请稍后重新上传')
    monkeypatch.setattr(service,'import_rates',conflict)
    assert upload(client,[['TK',202612,'US',1,7]]).status_code==409
    assert client.get('/api/monthly-exchange-rates').json()==[]


@pytest.mark.parametrize('code',[1205,1213])
def test_mysql_lock_conflict_rolls_back(db,monkeypatch,code):
    from sqlalchemy.exc import OperationalError
    from app.services.monthly_exchange_rates import RateImportConflict
    def conflict():raise OperationalError('commit',{},Exception(code,'lock conflict'))
    monkeypatch.setattr(db,'commit',conflict)
    with pytest.raises(RateImportConflict,match='重新上传'):
        import_rates(db,[dict(platform='amazon',country_code='US',month=202612,currency_code='USD',rate_to_usd=1,rate_to_cny=7)],'a')
    assert db.query(MonthlyExchangeRate).count()==0


def test_actual_ten_thousand_row_boundary(client):
    rows=[]
    for year in range(1900,2041):
        for month in range(1,13):
            for platform in ['amazon','shopee','tiktok']:
                for country in ['US','DE']:
                    rows.append([platform,year*100+month,country,1,7])
                    if len(rows)==10001:break
                if len(rows)==10001:break
            if len(rows)==10001:break
        if len(rows)==10001:break
    with client.Session() as db:
        assert len(parse_workbook(workbook(rows[:10000]),db))==10000
        with pytest.raises(ValueError,match='10000'):
            parse_workbook(workbook(rows),db)
    response=client.post('/api/monthly-exchange-rates/import',files={'file':('large.xlsx',b'x'*(MAX_BYTES+1))})
    assert response.status_code==400 and '5MB' in response.json()['detail']
    assert client.get('/api/monthly-exchange-rates').json()==[]


def test_migration_after_application_created_table_preserves_uploaded_rows(db):
    import_rates(db,[dict(platform='amazon',country_code='US',month=202612,currency_code='USD',rate_to_usd=1,rate_to_cny=7)],'a')
    db.commit()
    path=Path(__file__).parents[1]/'alembic/versions/p89a1b2c3d4e5_monthly_exchange_rates.py'
    spec=importlib.util.spec_from_file_location('monthly_fx_existing',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with db.get_bind().begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade();module.upgrade()
        assert connection.exec_driver_sql('SELECT COUNT(*) FROM monthly_exchange_rates').scalar_one()==1


def test_converted_payload_category_permissions_and_denied_coefficient_unchanged(client):
    from app.api import clean,match_api,rules_api
    from app.models.schemas import Category,UploadFileRecord,CleanJobRecord,MatchResult,FilteredItem,CleanedDataRecord
    for router in (clean.router,match_api.router,rules_api.router):client.app.include_router(router)
    with client.Session() as db:
        db.add_all([Category(code='camera',name='相机'),Category(code='tablet',name='平板')])
        up=UploadFileRecord(filename='permissions.xlsx');db.add(up);db.flush()
        jobs=[];matches=[]
        for category in ['camera','tablet']:
            job=CleanJobRecord(file_ids=[up.id],category_code=category,status='reviewing');db.add(job);db.flush();jobs.append(job.id)
            raw=RawDataRecord(file_id=up.id,country_code='DE',platform='amazon',price=10,sales_amount=100);db.add(raw);db.flush()
            mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,match_status='confirmed');db.add(mr);db.flush();matches.append(mr.id)
            db.add(FilteredItem(clean_job_id=job.id,raw_data_id=raw.id))
            db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=raw.id,country_code='DE',platform='amazon',price=10,sales_amount=100))
        db.commit()
    client.current_user.is_admin=0;client.current_user.category_permissions=['camera'];client.current_user.permissions=['processing_workbench']
    for job,match,expected in zip(jobs,matches,[200,404]):
        assert client.get(f'/api/match/items/{match}/review-detail').status_code==expected
        assert client.get(f'/api/match/{job}/reviewed').status_code==expected
        assert client.get(f'/api/match/{job}/pending').status_code==expected
        assert client.get(f'/api/clean/jobs/{job}/preview').status_code==expected
        assert client.patch(f'/api/match/{match}/coefficient',json={'coefficient':1.5}).status_code==expected
    assert client.get(f'/api/rules/filtered-items?clean_job_id={jobs[1]}').json()['total']==0
    all_items=client.get('/api/rules/filtered-items').json()['items']
    assert len(all_items)==1 and all_items[0]['clean_job_id']==jobs[0]
    with client.Session() as db:
        assert db.get(MatchResult,matches[1]).sales_coefficient is None


def test_filtered_recovery_shares_currency_read_permissions(client):
    from app.api import rules_api
    from app.models.schemas import Category,UploadFileRecord,CleanJobRecord,FilteredItem,CleanedDataRecord
    client.app.include_router(rules_api.router)
    with client.Session() as db:
        db.add_all([Category(code='camera',name='相机'),Category(code='tablet',name='平板')])
        up=UploadFileRecord(filename='recover.xlsx');db.add(up);db.flush();ids=[]
        for category in ['camera','tablet']:
            job=CleanJobRecord(file_ids=[up.id],category_code=category,status='reviewing');db.add(job);db.flush()
            raw=RawDataRecord(file_id=up.id,country_code='DE',platform='amazon',price=10,sales_amount=100);db.add(raw);db.flush()
            fi=FilteredItem(clean_job_id=job.id,raw_data_id=raw.id);db.add(fi);db.flush();ids.append(fi.id)
        db.commit()
    client.current_user.is_admin=0;client.current_user.category_permissions=['camera'];client.current_user.permissions=[]
    assert client.get('/api/rules/filtered-items').status_code==403
    assert client.post(f'/api/rules/filtered-items/{ids[0]}/recover').status_code==403
    assert client.post('/api/rules/filtered-items/recover-batch',json={'ids':ids}).status_code==403
    client.current_user.permissions=['processing_workbench']
    assert client.post(f'/api/rules/filtered-items/{ids[1]}/recover').status_code==404
    assert client.post('/api/rules/filtered-items/recover-batch',json={'ids':ids}).json()=={'recovered':1}
    assert client.post(f'/api/rules/filtered-items/{ids[0]}/recover').status_code==404
    with client.Session() as db:
        assert db.get(FilteredItem,ids[1]).is_recovered==0
        assert db.query(CleanedDataRecord).filter_by(is_recovered=1).count()==1
