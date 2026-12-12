"""Review OR search contracts: lists, counters, batch scope and filtered archive."""
import pytest

from tests.test_match_api import match_client, DummyUser, _seed_review_row
from tests.test_intervention_rules_api import _make_client
from app.models.schemas import (UploadFileRecord, CleanJobRecord, ModelRecord, RawDataRecord,
    MatchResult, MatchResultCandidate, BrandRecord, Category, FilteredItem, DispatchItem, CleanedDataRecord)
from app.services.review_search import search_terms
from app.api.match_api import _build_review_queue_query, _batch_status_filter_query

STATUSES = ['pending', 'text_only', 'matched', 'url_matched', 'confirmed', 'disputed',
            'model_pending', 'attrs_pending', 'ai_confirmed', 'excluded', 'ignored']
FIELDS = [('item_id', '00123456789012345678 3640809532231421489'), ('brand_raw', '华为 小米'),
          ('brand_code', 'huawei 米牌'), ('item_name', '眼镜 平板'), ('shop_name', '甲店 乙店'),
          ('model_code', 'A01 B02'), ('series', 'Alpha Beta')]


@pytest.fixture
def multi_rows(db):
    up = UploadFileRecord(filename='multi.csv', status='done')
    jobs = [CleanJobRecord(category_code=c, dispatch_category_code=c, file_ids=[], status='reviewing') for c in ['camera', 'tablet']]
    models = [ModelRecord(brand_code=b, category_code='camera', model_code=code, series=series, status='active')
              for b, code, series in [('HUAWEI', 'A01', 'Alpha'), ('MI', 'B02', 'Beta'), ('OTHER', 'C03', None)]]
    db.add_all([up, *jobs, *models, Category(code='camera', name='摄像头'), Category(code='tablet', name='平板'),
                BrandRecord(brand_code='HUAWEI', brand_name='华牌'), BrandRecord(brand_code='MI', brand_name='米牌')])
    db.flush()
    rows = []
    for status in STATUSES:
        for i in range(4):
            row = _seed_review_row(db, clean_job_id=jobs[0].id, upload_id=up.id,
                                   model_id=models[i].id if i < 3 else None, status=status,
                                   item_name=['眼镜', '平板', '普通商品', '旧商品'][i])
            raw = db.get(RawDataRecord, row.raw_data_id)
            raw.item_id = ['00123456789012345678', '3640809532231421489', 'OTHER%_ID', None][i]
            raw.brand_raw = ['Huawei/华为', 'Xiaomi/小米', '其他', None][i]
            raw.shop_name = ['甲店', '乙店', '丙店', None][i]
            raw.price = [100, 200, 300, None][i]
            db.add(CleanedDataRecord(clean_job_id=jobs[0].id, raw_data_id=raw.id,
                                     brand_std=['HUAWEI', 'MI', 'OTHER', None][i], sales_qty=[100, 50, 1, 0][i]))
            if status in ['pending', 'text_only']:
                db.add(MatchResultCandidate(match_result_id=row.id, model_id=models[0].id, rank=1, score=99, match_source='s1'))
            rows.append(row)
    hidden = _seed_review_row(db, clean_job_id=jobs[1].id, upload_id=up.id, status='pending', item_name='眼镜')
    db.get(RawDataRecord, hidden.raw_data_id).item_id = '00123456789012345678'
    db.commit()
    return jobs, models, rows, hidden


@pytest.mark.parametrize('separator', [' ', '  ', '\n', '\t', ',', '，', ';', '；', '、', ' ,；\n'])
def test_split_separator_and_duplicates(separator):
    assert search_terms(separator + '00123' + separator + '华为' + separator + '00123' + separator) == ['00123', '华为']
    assert search_terms(separator) == []


@pytest.mark.parametrize('field,keyword', FIELDS)
@pytest.mark.parametrize('status', [*STATUSES, 'invalid_model'])
def test_all_fields_and_statuses_agree_with_summary(db, match_client, multi_rows, field, keyword, status):
    jobs, _, rows, _ = multi_rows
    params = dict(search_by=field, keyword=keyword, status=status)
    r = match_client.get(f'/api/match/{jobs[0].id}/pending', params=params)
    assert r.status_code == 200, r.text
    wanted = [row.id for i, row in enumerate(rows) if i % 4 in [0, 1] and
              (row.match_status in ['matched', 'url_matched'] if status == 'matched' else row.match_status == status)]
    assert r.json()['total'] == len(wanted)
    assert sorted(x['id'] for x in r.json()['items']) == sorted(wanted)
    summary = match_client.get(f'/api/match/{jobs[0].id}/summary', params=params)
    assert summary.status_code == 200, summary.text
    assert summary.json()['total'] == 22
    for state in STATUSES:
        assert summary.json()[state] == 2


@pytest.mark.parametrize('keyword,total', [('', 44), ('  ,；、\n', 44), ('不存在', 0),
    ('00123456789012345678 00123456789012345678 00123', 11), ('00123,不存在', 11),
    ('3640809532231421489', 11), ('%_', 11), ('%', 11), ('_', 11), ("' OR 1=1 --", 0)])
def test_empty_overlap_partial_literal_and_hostile(db, match_client, multi_rows, keyword, total):
    jobs, _, _, _ = multi_rows
    r = match_client.get(f'/api/match/{jobs[0].id}/summary', params=dict(search_by='item_id', keyword=keyword))
    assert r.status_code == 200 and r.json()['total'] == total


@pytest.mark.parametrize('field,keyword', FIELDS)
def test_batch_preview_and_both_query_builders_use_same_or_scope(db, match_client, multi_rows, field, keyword):
    jobs, _, rows, _ = multi_rows
    expected = [rows[0].id, rows[1].id]
    q = _build_review_queue_query(db, jobs[0].id, 'pending', keyword, field, None, 'default')
    assert [mr.id for mr, *_ in q.all()] == expected
    q = _batch_status_filter_query(db, jobs[0].id, dict(search_by=field, keyword=keyword), {'pending'})
    assert [mr.id for mr in q.all()] == expected
    r = match_client.get(f'/api/match/{jobs[0].id}/batch-confirm/preview', params=dict(tab='pending', search_by=field, keyword=keyword))
    assert r.status_code == 200 and r.json()['total_valid'] == 2


@pytest.mark.parametrize('action,tab,result', [('ignore', 'pending', 'ignored'), ('exclude', 'pending', 'excluded'), ('restore', 'ignored', 'pending')])
def test_batch_or_mutations_only_touch_matching_rows(db, match_client, multi_rows, action, tab, result):
    jobs, models, rows, hidden = multi_rows
    targets = [r for i, r in enumerate(rows) if i % 4 < 2 and r.match_status == tab]
    for r in targets:
        r.prev_match_status = 'pending'
        r.prev_model_id = models[0].id
    db.commit()
    before = {r.id: (r.match_status, r.model_id) for r in [*rows, hidden]}
    params = dict(search_by='item_id', keyword=FIELDS[0][1])
    r = match_client.post(f'/api/match/{jobs[0].id}/batch-{action}', json=dict(mode='filter', filter=dict(tab=tab, **params)))
    assert r.status_code == 200 and r.json()['total'] == 2, r.text
    db.expire_all()
    assert all(db.get(MatchResult, r.id).match_status == result for r in targets)
    assert all((r.match_status, r.model_id) == before[r.id] for r in [*rows, hidden] if r not in targets)
    assert match_client.get(f'/api/match/{jobs[0].id}/summary', params=params).json()['total'] == 22


def test_pagination_sort_advanced_top_brand_and_category_are_and_constraints(db, match_client, multi_rows):
    jobs, _, rows, _ = multi_rows
    params = dict(search_by='brand_raw', keyword='华为 小米', status='pending', page_size=1, sort_by='item_name_asc')
    url = f'/api/match/{jobs[0].id}/pending'
    assert match_client.get(url, params=params).json()['items'][0]['id'] == rows[1].id
    assert match_client.get(url, params=dict(params, page=2)).json()['items'][0]['id'] == rows[0].id
    assert match_client.get(url, params=dict(params, page=3)).json()['items'] == []
    for limits in [dict(price_min=100, price_max=100, sales_min=10, sales_max=10), dict(top_brands=1)]:
        body = match_client.get(url, params=dict(params, **limits)).json()
        assert body['total'] == 1 and body['items'][0]['id'] == rows[0].id
        assert match_client.get(f'/api/match/{jobs[0].id}/summary', params=dict(params, **limits)).json()['total'] == 11
    jobs[0].dispatch_batch_id = 88
    db.add_all([DispatchItem(batch_id=88, raw_data_id=rows[0].raw_data_id, category_code=c) for c in ['camera', 'tablet']])
    db.commit()
    assert match_client.get(url, params=dict(params, category_name='camera')).json()['total'] == 1


@pytest.mark.parametrize('endpoint', ['pending', 'summary'])
def test_id_search_permissions_and_unknown_field(db, match_client, multi_rows, endpoint):
    jobs, _, _, _ = multi_rows
    match_client.current_user['value'] = DummyUser(category_permissions=['camera'])
    params = dict(search_by='item_id', keyword=FIELDS[0][1])
    assert match_client.get(f'/api/match/{jobs[0].id}/{endpoint}', params=params).status_code == 200
    assert match_client.get(f'/api/match/{jobs[1].id}/{endpoint}', params=params).status_code == 404
    assert match_client.get(f'/api/match/999999/{endpoint}', params=params).status_code == 404
    body = match_client.get(f'/api/match/{jobs[0].id}/{endpoint}', params=dict(search_by='unknown', keyword='眼镜 平板')).json()
    assert body['total'] == (2 if endpoint == 'pending' else 22)


def test_filtered_archive_same_rules_and_recovered_isolation(db, multi_rows):
    jobs, _, rows, hidden = multi_rows
    for r in [*rows[:4], hidden]:
        db.add(FilteredItem(clean_job_id=r.clean_job_id, raw_data_id=r.raw_data_id))
    db.add(FilteredItem(clean_job_id=jobs[0].id, raw_data_id=rows[4].raw_data_id, is_recovered=1))
    db.commit()
    client = _make_client(db)
    for field, keyword in FIELDS[:2] + [FIELDS[3]]:
        params = dict(clean_job_id=jobs[0].id, search_by=field, keyword=keyword, page_size=1)
        a = client.get('/api/rules/filtered-items', params=params).json()
        b = client.get('/api/rules/filtered-items', params=dict(params, page=2)).json()
        assert a['total'] == b['total'] == 2
        assert {a['items'][0]['raw_data_id'], b['items'][0]['raw_data_id']} == {r.raw_data_id for r in rows[:2]}
    assert client.get('/api/rules/filtered-items', params=dict(clean_job_id=jobs[0].id, keyword=' ,；')).json()['total'] == 4
