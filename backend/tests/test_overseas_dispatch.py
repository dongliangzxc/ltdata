# coding: utf-8
"""Legacy overseas filenames, zero-match visibility, coverage and grouped redispatch."""
import pytest
from app.api import dispatch_api
from app.models.schemas import Country, Category, DispatchRule, DispatchBatch, DispatchItem, RawDataRecord, UploadFileRecord, DispatchRedispatchJobItem
from tests.test_dispatch_api import client_and_db, _set_dispatch_user


def seed(db, *, platform='shopee', name='202609_shopee_VN_[空气净化器].xlsx', key=None, week=0, source=None):
    if not db.query(Country).filter_by(code='VN').first():
        db.add(Country(code='VN', name_cn='越南', currency_code='VND', region='overseas', is_active=1))
    f = UploadFileRecord(filename=name, platform=platform.upper(), row_count=2, status='done', batch_key=key)
    db.add(f); db.flush()
    rows = [RawDataRecord(file_id=f.id, platform=platform, month=202609, week_of_month=week,
                         item_id=f'{f.id}-{i}', item_name=f'普通商品{i}', source_category_name=source) for i in range(2)]
    db.add_all(rows); db.commit()
    return f, rows


def rule(db, code='airpurifier', platform='shopee', value='空气净化器', **kwargs):
    r = DispatchRule(category_code=code, platform=platform, field='source_category_name',
                     match_type='equals', value=value, priority=1, is_active=1, **kwargs)
    db.add(r); db.commit(); return r


@pytest.mark.parametrize('platform', ['shopee', 'amazon'])
def test_legacy_upload_before_category_creation_is_dispatchable(client_and_db, platform):
    client, db = client_and_db
    f, rows = seed(db, platform=platform, name=f'202609_{platform}_VN_[空气净化器].xlsx')
    db.add(Category(code='airpurifier', name='空气净化器')); db.commit()
    r = rule(db, platform=platform)
    result = client.post('/api/dispatch/run', json={'file_id': f.id}).json()
    assert result['dispatched_rows'] == 2 and result['unmatched_rows'] == 0
    assert {i.raw_data_id for i in db.query(DispatchItem).filter_by(batch_id=result['id'])} == {v.id for v in rows}
    stats = client.get(f"/api/dispatch/batches/{result['id']}/stats").json()
    assert stats['rules'][0]['assigned_count'] == 2
    assert dispatch_api._count_rule_matches_for_batch(db, db.get(DispatchBatch, result['id']), [r.id]) == {r.id: 2}
    assert db.query(RawDataRecord).filter(RawDataRecord.source_category_name.isnot(None)).count() == 0
    coverage = client.get('/api/dispatch/rule-coverage', params={'months':202609, 'platforms':platform}).json()
    assert coverage['rows'][0]['rule_id'] == r.id and coverage['rows'][0]['assigned_count'] == 2


@pytest.mark.parametrize('filename,source,expected', [
    ('202609_shopee_VN_[空气净化器].xlsx', '别的来源', 0),
    ('202609_shopee_VN_[空气净化器]_[音箱].xlsx', None, 0),
    ('202609_shopee_VN_空气净化器_额外描述.xlsx', None, 0),
    ('202609_shopee_VN_airpurifier.xlsx', None, 2),
    ('202609_shopee_VN_[不存在].xlsx', None, 0),
])
def test_filename_fallback_is_exact_and_preserves_recorded_sources(client_and_db, filename, source, expected):
    client, db = client_and_db
    db.add_all([Category(code='airpurifier', name='空气净化器'), Category(code='speaker', name='音箱')]); db.commit()
    f, _ = seed(db, name=filename, source=source); rule(db)
    data = client.post('/api/dispatch/run', json={'file_id':f.id}).json()
    assert data['dispatched_rows'] == expected and data['unmatched_rows'] == 2-expected


def test_zero_batch_visible_to_restricted_user_but_other_categories_remain_hidden(client_and_db):
    client, db = client_and_db
    db.add_all([Category(code='airpurifier',name='空气净化器'), Category(code='speaker',name='音箱')]); db.commit()
    f, rows = seed(db, name='unresolved.xlsx'); r = rule(db)
    zero = client.post('/api/dispatch/run',json={'file_id':f.id}).json()
    other = DispatchBatch(file_id=f.id,status='done',total_rows=2,dispatched_rows=1,unmatched_rows=1)
    db.add(other); db.flush(); db.add(DispatchItem(batch_id=other.id,raw_data_id=rows[0].id,category_code='speaker')); db.commit()
    _set_dispatch_user(client, category_permissions=['airpurifier'])
    assert [b['id'] for b in client.get('/api/dispatch/batches').json()] == [zero['id']]
    assert client.get(f"/api/dispatch/batches/{zero['id']}/unmatched").json()['total'] == 2
    assert client.get(f'/api/dispatch/batches/{other.id}/unmatched').status_code == 403
    # Explicit category filter must never bypass the user's allowed codes.
    assert client.get('/api/dispatch/rule-coverage',params={'months':202609,'category_codes':'speaker'}).json()['total'] == 0


@pytest.mark.parametrize('week,period', [(0,'month'),(5,'week')])
def test_coverage_includes_unexecuted_and_zero_match_platforms(client_and_db, week, period):
    client, db = client_and_db
    db.add(Category(code='airpurifier',name='空气净化器')); db.commit()
    f, _ = seed(db, name='unknown.xlsx',week=week); r = rule(db)
    params={'months':202609,'platforms':'shopee','period_type':period}
    if week: params['weeks']=week
    for executed in [False,True]:
        if executed: assert client.post('/api/dispatch/run',json={'file_id':f.id}).status_code == 200
        data=client.get('/api/dispatch/rule-coverage',params=params).json()
        assert data['total'] == data['empty_count'] == 1
        assert data['rows'][0]['rule_id'] == r.id and data['rows'][0]['assigned_count'] == 0
        assert data['rows'][0]['week_of_month'] == week
    assert client.get('/api/dispatch/rule-coverage',params={**params,'platforms':'amazon'}).json()['total'] == 0
    assert client.get('/api/dispatch/rule-coverage',params={**params,'months':202613}).status_code == 400
    r.is_active=0; db.commit()
    assert client.get('/api/dispatch/rule-coverage',params=params).json()['total'] == 0


def test_group_redispatch_keeps_all_files_latest_other_results_and_skip(client_and_db, monkeypatch):
    client, db = client_and_db
    db.add_all([Category(code='airpurifier',name='空气净化器'),Category(code='speaker',name='音箱')]); db.commit()
    f1, rows1=seed(db,key='overseas-group'); f2, rows2=seed(db,key='overseas-group')
    air=rule(db); speaker=rule(db,code='speaker')
    original=client.post('/api/dispatch/run',json={'batch_key':'overseas-group'}).json()
    assert original['dispatched_rows']==8
    # Full rerun after disabling speaker must not resurrect that old result.
    speaker.is_active=0; db.commit()
    latest=client.post('/api/dispatch/run',json={'batch_key':'overseas-group'}).json()
    assert latest['dispatched_rows']==4
    class InlineThread:
        def __init__(self,target,args,**kw):self.target,self.args=target,args
        def start(self):self.target(*self.args)
    monkeypatch.setattr(dispatch_api.threading,'Thread',InlineThread)
    for skip in [False,True]:
        result=client.post('/api/dispatch/redispatch',json={'batch_ids':[latest['id']], 'category_code':'airpurifier','skip_contained':skip})
        assert result.status_code==202,result.text
        item=db.query(DispatchRedispatchJobItem).filter_by(job_id=result.json()['job_id']).one();db.refresh(item)
        assert item.status==('skipped' if skip else 'done')
        if not skip:
            batch=db.get(DispatchBatch,item.new_batch_id)
            assert batch.batch_key=='overseas-group' and batch.total_rows==4 and batch.dispatched_rows==4
            assert {i.raw_data_id for i in db.query(DispatchItem).filter_by(batch_id=batch.id)}=={v.id for v in rows1+rows2}
            assert db.query(DispatchItem).filter_by(batch_id=batch.id,category_code='speaker').count()==0
    coverage=client.get('/api/dispatch/rule-coverage',params={'months':202609}).json()
    assert coverage['rows'][0]['assigned_count']==4
    assert db.query(DispatchItem).filter_by(batch_id=original['id']).count()==8


def test_group_redispatch_preserves_other_categories_and_true_unmatched_count(client_and_db,monkeypatch):
    client,db=client_and_db
    db.add_all([Category(code='airpurifier',name='空气净化器'),Category(code='speaker',name='音箱')]);db.commit()
    f,rows=seed(db,key='two-categories',source='空气净化器')
    rows[1].source_category_name='未分类';db.commit()
    rule(db);rule(db,code='speaker')
    first=client.post('/api/dispatch/run',json={'batch_key':'two-categories'}).json()
    result=client.post('/api/dispatch/run',json={'batch_key':'two-categories','category_code':'airpurifier'}).json()
    assert result['dispatched_rows']==2 and result['unmatched_rows']==1
    assert {i.category_code for i in db.query(DispatchItem).filter_by(batch_id=result['id'])}=={'airpurifier','speaker'}


def test_group_preflight_accepts_rule_for_nonfirst_platform(client_and_db, monkeypatch):
    from tests.test_dispatch_api import _enable_sync_threads
    client, db = client_and_db
    db.add(Category(code='airpurifier', name='空气净化器')); db.commit()
    first, _ = seed(db, key='mixed-preflight')
    second, rows = seed(db, platform='amazon', name='202609_amazon_VN_[空气净化器].xlsx', key='mixed-preflight')
    zero = client.post('/api/dispatch/run', json={'batch_key':'mixed-preflight'}).json()
    rule(db, platform='amazon')
    _enable_sync_threads(monkeypatch)
    response = client.post('/api/dispatch/redispatch', json={'batch_ids':[zero['id']], 'category_code':'airpurifier'})
    assert response.status_code == 202, response.text
    item = db.query(DispatchRedispatchJobItem).filter_by(job_id=response.json()['job_id']).one(); db.refresh(item)
    assert item.status == 'done'
    batch = db.get(DispatchBatch, item.new_batch_id)
    assert batch.total_rows == 4 and batch.dispatched_rows == batch.unmatched_rows == 2
    assert {i.raw_data_id for i in db.query(DispatchItem).filter_by(batch_id=batch.id)} == {r.id for r in rows}
    _set_dispatch_user(client, category_permissions=['no-valid-category'])
    assert client.get('/api/dispatch/batches').json() == []
    assert client.get(f"/api/dispatch/batches/{zero['id']}/unmatched").status_code == 403


@pytest.mark.parametrize('explicit_category', [False, True])
def test_coverage_count_query_excludes_unrelated_category_pools(client_and_db, explicit_category):
    from sqlalchemy import event
    client, db = client_and_db
    db.add_all([Category(code='airpurifier', name='空气净化器'), Category(code='speaker', name='音箱')]); db.commit()
    seed(db, name='unresolved.xlsx')
    air = rule(db)
    rule(db, code='speaker', platform='jd')
    captured = []
    def capture(conn, cursor, statement, parameters, context, executemany):
        if 'count(dispatch_items.id)' in statement and 'dispatch_items.matched_rule_id AS rule_id' in statement:
            captured.append((statement, parameters))
    event.listen(db.bind, 'before_cursor_execute', capture)
    try:
        params = {'months':202609, 'platforms':'shopee'}
        if explicit_category:params['category_codes']='airpurifier'
        result = client.get('/api/dispatch/rule-coverage', params=params)
    finally:
        event.remove(db.bind, 'before_cursor_execute', capture)
    assert result.status_code == 200
    assert result.json()['total'] == 1 and result.json()['rows'][0]['rule_id'] == air.id
    assert len(captured) == 1
    sql, bindings = captured[0]
    assert 'dispatch_items.category_code IN' in sql
    assert 'airpurifier' in bindings and 'speaker' not in bindings
