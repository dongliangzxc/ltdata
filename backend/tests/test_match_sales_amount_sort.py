"""Sales amount sort across review, archive, batch filters and legacy rows."""
from decimal import Decimal
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.schemas import (UploadFileRecord, CleanJobRecord, RawDataRecord,
    MatchResult, FilteredItem, CleanedDataRecord, Category, User)
from app.api import match_api, rules_api


@pytest.fixture
def scope(db):
    db.add(Category(code='amount', name='金额测试'))
    upload = UploadFileRecord(filename='amount.csv', platform='jd')
    db.add(upload); db.flush()
    jobs = [CleanJobRecord(file_ids=[upload.id], category_code='amount', status='reviewing') for _ in range(2)]
    db.add_all(jobs); db.flush()
    matches, archives = [], []
    # Contradict price*qty and cleaned correction to prove original amount is used.
    for i, amount in enumerate(['100.12', '0', '100.12', None, '-2.50', '999999999999.99']):
        raw = RawDataRecord(file_id=upload.id, item_name=f'AMOUNT-{i}', brand_raw='QA',
            sales_amount=Decimal(amount) if amount is not None else None,
            sales_qty=100-i, price=100-i)
        db.add(raw); db.flush()
        mr = MatchResult(clean_job_id=jobs[0].id, raw_data_id=raw.id,
            match_status='pending', brand_identified=1)
        fi = FilteredItem(clean_job_id=jobs[0].id, raw_data_id=raw.id)
        db.add_all([mr, fi, CleanedDataRecord(clean_job_id=jobs[0].id, raw_data_id=raw.id,
            corrected_sales_amount=10000-i)])
        db.flush(); matches.append(mr); archives.append(fi)
    other = RawDataRecord(file_id=upload.id, item_name='OTHER', sales_amount=100000)
    db.add(other); db.flush()
    db.add_all([MatchResult(clean_job_id=jobs[1].id, raw_data_id=other.id, match_status='pending'),
        FilteredItem(clean_job_id=jobs[1].id, raw_data_id=other.id),
        FilteredItem(clean_job_id=jobs[0].id, raw_data_id=other.id, is_recovered=1)])
    db.commit()
    user = {'value': User(is_admin=1)}
    app = FastAPI(); app.include_router(match_api.router); app.include_router(rules_api.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user['value']
    return TestClient(app), jobs, matches, archives, user


@pytest.mark.parametrize('direction,review,archive', [
    ('desc', [5,0,2,1,4,3], [5,2,0,1,4,3]),
    ('asc', [4,1,0,2,5,3], [4,1,2,0,5,3]),
])
def test_sort_full_result_stable_nulls_last(scope, direction, review, archive):
    client, jobs, matches, archives, _ = scope
    for endpoint, key, expected in [
        (f'/api/match/{jobs[0].id}/pending', matches, review),
        ('/api/rules/filtered-items', archives, archive),
    ]:
        result = []
        for page in (1,2,3):
            response = client.get(endpoint, params=dict(clean_job_id=jobs[0].id,
                status='pending', sort_by=f'sales_amount_{direction}', page=page, page_size=2))
            assert response.status_code == 200, response.text
            assert response.json()['total'] == 6
            result += [x['id'] for x in response.json()['items']]
        assert result == [key[i].id for i in expected]


@pytest.mark.parametrize('direction,expected', [('desc',[5,0,2,1,4,3]), ('asc',[4,1,0,2,5,3])])
def test_batch_filters_match_queue_before_limit(scope, db, direction, expected):
    _, jobs, matches, _, _ = scope
    sort = f'sales_amount_{direction}'
    query = match_api._build_review_queue_query(db, jobs[0].id, 'pending', None, 'item_name', None, sort)
    assert [r[0].id for r in query.limit(3).all()] == [matches[i].id for i in expected[:3]]
    query = match_api._batch_status_filter_query(db, jobs[0].id,
        {'sort_by':sort, 'keyword':'AMOUNT', 'search_by':'item_name'}, {'pending'})
    assert [r.id for r in query.all()] == [matches[i].id for i in expected]


@pytest.mark.parametrize('status', ['pending','text_only','disputed','matched','url_matched','confirmed','ai_confirmed','excluded','ignored','model_pending','attrs_pending'])
def test_status_search_and_sort_do_not_write(scope, db, status):
    client, jobs, matches, _, _ = scope
    for mr in matches: mr.match_status=status
    db.commit()
    before = [(r.id, r.sales_amount, r.price, r.sales_qty) for r in db.query(RawDataRecord).all()]
    response = client.get(f'/api/match/{jobs[0].id}/pending', params={
        'status':status, 'keyword':'AMOUNT-0 AMOUNT-2', 'sort_by':'sales_amount_desc'})
    assert response.status_code == 200
    assert [x['id'] for x in response.json()['items']] == [matches[0].id,matches[2].id]
    assert [(r.id, r.sales_amount, r.price, r.sales_qty) for r in db.query(RawDataRecord).all()] == before
    assert [m.match_status for m in db.query(MatchResult).filter_by(clean_job_id=jobs[0].id)] == [status]*6


def test_search_invalid_boundary_and_permissions(scope):
    client, jobs, matches, _, user = scope
    endpoint=f'/api/match/{jobs[0].id}/pending'
    for extra, total in [({'keyword':'no-result'},0), ({'sales_min':99},2)]:
        response=client.get(endpoint,params={'sort_by':'sales_amount_asc',**extra})
        assert response.status_code==200 and response.json()['total']==total
    assert client.get(endpoint,params={'sort_by':'sales_amount_desc','page':99}).json()['items']==[]
    for bad in [{'page':0},{'page_size':101}]:
        assert client.get(endpoint,params={'sort_by':'sales_amount_desc',**bad}).status_code==422
    user['value']=User(is_admin=0,category_permissions=['other'],permissions=['processing_workbench'])
    assert client.get(endpoint,params={'sort_by':'sales_amount_desc'}).status_code==404
    assert client.get('/api/rules/filtered-items',params={'clean_job_id':jobs[0].id,'sort_by':'sales_amount_desc'}).json()['total']==0


@pytest.mark.parametrize('direction,expected', [('desc',[5,0,2,1,4,3]), ('asc',[4,1,0,2,5,3])])
def test_missing_attrs_legacy_sort(scope, db, direction, expected):
    client,jobs,matches,_,_=scope
    for mr in matches:mr.match_status='matched'
    db.commit()
    body=client.get(f'/api/match/{jobs[0].id}/missing-attrs',params={'sort_by':f'sales_amount_{direction}'}).json()
    assert [r['id'] for r in body['items']]==[matches[i].id for i in expected]


def test_batch_amount_mysql_ordering_after_deduplication(scope, db):
    from sqlalchemy.dialects import mysql
    from app.models.schemas import DispatchBatch, DispatchItem
    _,jobs,matches,_,_=scope
    batch=DispatchBatch(file_id=jobs[0].file_ids[0], status='done');db.add(batch);db.flush()
    jobs[0].dispatch_batch_id=batch.id
    for category in ['amount','other']:db.add(DispatchItem(batch_id=batch.id,raw_data_id=matches[5].raw_data_id,category_code=category))
    db.commit()
    query=match_api._batch_status_filter_query(db,jobs[0].id,{'sort_by':'sales_amount_desc'}, {'pending'})
    assert query.count()==6
    assert [m.id for m in query.limit(2)]==[matches[5].id,matches[0].id]
    sql=str(query.statement.compile(dialect=mysql.dialect()))
    assert not sql.startswith('SELECT DISTINCT ')
    assert 'SELECT DISTINCT match_results.id' in sql
    assert 'ORDER BY raw_data.sales_amount IS NULL ASC, raw_data.sales_amount DESC, match_results.id ASC' in sql
