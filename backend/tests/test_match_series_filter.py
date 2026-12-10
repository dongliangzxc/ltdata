"""Series filters must agree across queue, statistics, preview and batch mutations."""
import pytest
from tests.test_match_api import match_client, DummyUser, _seed_review_row
from app.models.schemas import (ModelRecord, UploadFileRecord, CleanJobRecord,
    MatchResult, MatchResultCandidate, DispatchItem, RawDataRecord, Category)
from app.api.match_api import _build_review_queue_query, _batch_status_filter_query

@pytest.fixture()
def series_rows(db):
    up = UploadFileRecord(filename='series-filter.xlsx', status='done')
    jobs = [CleanJobRecord(category_code=cat, dispatch_category_code=cat, file_ids=[], status='reviewing') for cat in ['camera', 'tablet']]
    models = [ModelRecord(brand_code='QA', category_code='camera', model_code='SAME', series=s) for s in ['Alpha系列', 'Beta系列', None]]
    db.add_all([up, *jobs, *models, Category(code='camera',name='摄像头'),Category(code='tablet',name='平板')]); db.flush()
    rows = []
    for status in ['pending', 'text_only', 'matched', 'url_matched', 'confirmed', 'disputed', 'model_pending', 'attrs_pending', 'ai_confirmed', 'excluded', 'ignored']:
        for i, model in enumerate([*models, None]):
            rows.append(_seed_review_row(db, clean_job_id=jobs[0].id, upload_id=up.id, model_id=model.id if model else None, status=status, item_name=f'Alpha系列标题-{status}-{i}'))
    # A candidate series is not the assigned series; a same-series row in another job is isolated.
    db.add(MatchResultCandidate(match_result_id=rows[3].id, model_id=models[0].id, rank=1, score=90, match_source='s1'))
    hidden = _seed_review_row(db, clean_job_id=jobs[1].id, upload_id=up.id, model_id=models[0].id, status='pending')
    db.commit()
    return jobs, models, rows, hidden

@pytest.mark.parametrize('status', ['pending','text_only','matched','confirmed','disputed','model_pending','attrs_pending','ai_confirmed','excluded','ignored','invalid_model'])
def test_series_queue_and_summary_statuses(db, match_client, series_rows, status):
    jobs, models, rows, hidden = series_rows
    params = dict(status=status, search_by='series', keyword=' alpha ')
    r = match_client.get(f'/api/match/{jobs[0].id}/pending', params=params)
    assert r.status_code == 200
    actual = r.json()
    expected = [x.id for x in rows if x.model_id == models[0].id and (x.match_status in ['matched','url_matched'] if status == 'matched' else x.match_status == status)]
    assert actual['total'] == len(expected)
    assert sorted(x['id'] for x in actual['items']) == sorted(expected)
    summary = match_client.get(f'/api/match/{jobs[0].id}/summary', params=dict(search_by='series', keyword=' alpha '))
    assert summary.status_code == 200
    assert summary.json()['total'] == 11
    assert all(x.model_id == models[0].id or x.id not in expected for x in rows)

@pytest.mark.parametrize('keyword,total', [('不存在',0), ('',44), ('   ',44), ('Alpha',11), ('系列',22), ("' OR 1=1 --",0)])
def test_series_empty_partial_and_hostile_keyword(db, match_client, series_rows, keyword, total):
    jobs, _, _, _ = series_rows
    r = match_client.get(f'/api/match/{jobs[0].id}/summary', params=dict(search_by='series',keyword=keyword))
    assert r.status_code == 200
    assert r.json()['total'] == total

@pytest.mark.parametrize('tab', ['pending','text_only'])
def test_series_batch_confirm_preview_and_filter_query(db, match_client, series_rows, tab):
    jobs, models, rows, _ = series_rows
    q = _build_review_queue_query(db, jobs[0].id, tab=tab, keyword='Alpha', search_by='series',category_name=None,sort_by='default',top_brands=None)
    ids = [mr.id for mr,_,_ in q.all()]
    assert ids == [x.id for x in rows if x.match_status == tab and x.model_id == models[0].id]
    r = match_client.get(f'/api/match/{jobs[0].id}/batch-confirm/preview',params=dict(tab=tab,search_by='series',keyword='Alpha'))
    assert r.status_code == 200
    assert r.json()['total_valid'] == 1

@pytest.mark.parametrize('action,tab,result', [('ignore','pending','ignored'),('exclude','pending','excluded'),('restore','ignored','pending')])
def test_series_batch_mutations_do_not_touch_other_series_or_jobs(db, match_client, series_rows, action, tab, result):
    jobs, models, rows, hidden = series_rows
    target = next(x for x in rows if x.match_status == tab and x.model_id == models[0].id)
    if action == 'restore':
        target.prev_match_status = 'pending'
        target.prev_model_id = models[0].id
        db.commit()
    before = {x.id:(x.model_id,x.match_status) for x in [*rows,hidden]}
    r = match_client.post(f'/api/match/{jobs[0].id}/batch-{action}',json=dict(mode='filter',filter=dict(tab=tab,search_by='series',keyword='Alpha')))
    assert r.status_code == 200, r.text
    assert r.json()['total'] == 1
    db.expire_all()
    assert db.get(MatchResult,target.id).match_status == result
    assert {x.id:(x.model_id,x.match_status) for x in [*rows,hidden] if x.id != target.id} == {k:v for k,v in before.items() if k != target.id}

@pytest.mark.parametrize('endpoint', ['pending','summary'])
def test_series_permission_and_unknown_job(db, match_client, series_rows, endpoint):
    jobs, _, _, _ = series_rows
    match_client.current_user['value'] = DummyUser(category_permissions=['camera'])
    params=dict(search_by='series',keyword='Alpha')
    assert match_client.get(f'/api/match/{jobs[0].id}/{endpoint}',params=params).status_code == 200
    assert match_client.get(f'/api/match/{jobs[1].id}/{endpoint}',params=params).status_code in [403,404]
    assert match_client.get(f'/api/match/999999/{endpoint}',params=params).status_code == 404


def test_series_pagination_sort_price_and_dispatch_duplicates(db, match_client, series_rows):
    jobs,models,rows,_ = series_rows
    job=jobs[0]; job.dispatch_batch_id=77
    target=rows[0]
    db.add_all([DispatchItem(batch_id=77,raw_data_id=target.raw_data_id,category_code=cat) for cat in ['camera','tablet']])
    db.get(RawDataRecord,target.raw_data_id).price=100
    db.commit()
    r=match_client.get(f'/api/match/{job.id}/pending',params=dict(status='pending',search_by='series',keyword='Alpha',category_name='camera',price_min=100,price_max=100,page=1,page_size=1,sort_by='item_name_asc'))
    assert r.status_code==200 and r.json()['total']==1
    assert [x['id'] for x in r.json()['items']]==[target.id]
    r=match_client.get(f'/api/match/{job.id}/pending',params=dict(status='pending',search_by='series',keyword='Alpha',category_name='camera',page=2,page_size=1))
    assert r.status_code==200 and r.json()['items']==[]
    assert _batch_status_filter_query(db,job.id,dict(search_by='series',keyword='Alpha'),{'pending'}).count()==1
