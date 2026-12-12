"""Real mutation/summary contracts behind the review workbench counter refresh."""
import pytest
from tests.test_match_api import match_client, DummyUser, _seed_review_row
from app.models.schemas import UploadFileRecord, CleanJobRecord, ModelRecord, RawDataRecord, MatchResult

@pytest.fixture()
def count_rows(db):
    upload = UploadFileRecord(filename='counts.xlsx', status='done')
    jobs = [CleanJobRecord(category_code=c, dispatch_category_code=c, file_ids=[], status='reviewing') for c in ['camera', 'tablet']]
    models = [ModelRecord(brand_code='QA', category_code='camera', model_code=c, series=s, status='active') for c, s in [('A', 'Alpha'), ('B', 'Beta')]]
    from app.models.schemas import Category
    db.add_all([upload, *jobs, *models, Category(code='camera',name='摄像头'), Category(code='tablet',name='平板')]); db.flush()
    rows = [_seed_review_row(db, clean_job_id=j.id, upload_id=upload.id, model_id=models[0].id, status='text_only', item_name=n) for j,n in [(jobs[0],'雷鸟商品'),(jobs[0],'其他商品'),(jobs[1],'雷鸟商品')]]
    for row in rows:
        raw = db.get(RawDataRecord, row.raw_data_id)
        raw.price = 0
        raw.shop_name = '雷鸟店铺'
    db.commit()
    return jobs, models, rows

@pytest.mark.parametrize('params', [
    {'keyword':'雷鸟', 'search_by':'item_name'}, {'keyword':'Sony', 'search_by':'brand_raw'},
    {'keyword':'雷鸟', 'search_by':'shop_name'}, {'keyword':'QA', 'search_by':'brand_code'},
    {'keyword':'A', 'search_by':'model_code'}, {'keyword':'Alpha', 'search_by':'series'},
    {'price_min':0,'price_max':0,'sales_min':10,'sales_max':10},
])
@pytest.mark.parametrize('action,status', [('ignored','ignored'),('excluded','excluded'),('model_id','confirmed')])
def test_filtered_counters_follow_mutation_and_revert(db, match_client, count_rows, params, action, status):
    jobs, models, rows = count_rows
    url = f'/api/match/{jobs[0].id}/summary'
    before = match_client.get(url, params=params).json()
    other = {r.id:(r.match_status,r.model_id) for r in rows[1:]}
    payload = {action:models[0].id if action=='model_id' else True}
    response = match_client.put(f'/api/match/confirm/{rows[0].id}', json=payload)
    assert response.status_code == 200, response.text
    assert response.json()['match_status'] == status
    after = match_client.get(url, params=params).json()
    leaves_scope = params.get('search_by') in ['brand_code','model_code','series'] and action != 'model_id'
    assert after['total'] == before['total'] - int(leaves_scope)
    assert after['text_only'] == before['text_only'] - 1
    assert after[status] == before[status] + int(not leaves_scope)
    result = match_client.post(f'/api/match/items/{rows[0].id}/revert')
    assert result.status_code == 200, result.text
    restored = match_client.get(url, params=params).json()
    for key in ['total','text_only','confirmed','ignored','excluded']:
        assert restored[key] == before[key], (key, restored, before)
    db.expire_all()
    assert {r.id:(r.match_status,r.model_id) for r in rows[1:]} == other


def test_series_model_change_leaves_search_scope(db, match_client, count_rows):
    jobs, models, rows = count_rows
    params = {'keyword':'Alpha','search_by':'series'}
    url = f'/api/match/{jobs[0].id}/summary'
    before = match_client.get(url,params=params).json()
    r = match_client.put(f'/api/match/confirm/{rows[0].id}',json={'model_id':models[1].id})
    assert r.status_code == 200, r.text
    after = match_client.get(url,params=params).json()
    assert after['total'] == before['total'] - 1
    assert after['text_only'] == before['text_only'] - 1
    assert after['confirmed'] == 0
    assert match_client.get(url).json()['confirmed'] == 1


def test_rejected_mutation_and_unknown_search_preserve_counters(db, match_client, count_rows):
    jobs, models, rows = count_rows
    url = f'/api/match/{jobs[0].id}/summary'
    params = {'keyword':'雷鸟'}
    before = match_client.get(url,params=params).json()
    assert match_client.put(f'/api/match/confirm/{rows[0].id}',json={'model_id':9999999}).status_code == 404
    assert match_client.get(url,params=params).json() == before
    assert match_client.get(url,params={'keyword':'不存在'}).json()['total'] == 0
    match_client.current_user['value'] = DummyUser(category_permissions=['camera'])
    assert match_client.get(url,params=params).status_code == 200
    assert match_client.get(f'/api/match/{jobs[1].id}/summary',params=params).status_code == 404
    assert match_client.put(f'/api/match/confirm/{rows[2].id}',json={'ignored':True}).status_code == 404
    db.expire_all()
    assert db.get(MatchResult, rows[2].id).match_status == 'text_only'
