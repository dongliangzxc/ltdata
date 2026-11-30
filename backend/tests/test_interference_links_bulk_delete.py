"""Explicit selection deletion, legacy operations, permissions and cleaner cache."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.rules_api import router
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.schemas import Category, InterferenceLink, FilteredItem
from app.services import data_cleaner, rawdata_cache


@pytest.fixture
def client(db):
    db.add_all([Category(code='camera', name='监控摄像头'), Category(code='tv', name='电视')])
    db.commit()
    user = SimpleNamespace(username='qa_camera', is_admin=0, category_permissions=['camera'])
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as c:
        c.user = user
        yield c


def seed(db):
    time = datetime(2026, 11, 30, 6, 39, 7)
    rows = [InterferenceLink(url=f'https://qa.test/{i}', category_code=cat,
                             created_by=creator, created_at=time + timedelta(microseconds=offset))
            for i, (cat, creator, offset) in enumerate([
                ('camera', 'EEE-LMY', 0), ('camera', 'EEE-LMY', 999999),
                ('camera', 'EEE-LMY', 1000000), ('camera', 'other', 0), ('tv', 'EEE-LMY', 0)])]
    db.add_all(rows)
    db.commit()
    return [r.id for r in rows]


def test_list_filters_exact_creator_beijing_second_and_pagination(client, db):
    ids = seed(db)
    params = dict(category_code='camera', created_by=' EEE-LMY ', imported_at='2026-11-30 14:39:07', page_size=1)
    result = client.get('/api/rules/interference-links', params=params).json()
    assert result['total'] == 2
    assert [r['id'] for r in result['items']] == [ids[1]]
    assert result['items'][0]['created_at'] == '2026-11-30 14:39:07'
    result = client.get('/api/rules/interference-links', params={**params, 'page': 2}).json()
    assert [r['id'] for r in result['items']] == [ids[0]]
    assert client.get('/api/rules/interference-links').json()['total'] == 4
    assert client.get('/api/rules/interference-links', params={'category_code': 'tv'}).status_code == 403
    assert client.get('/api/rules/interference-links', params={'keyword': '/0'}).json()['total'] == 1
    assert client.get('/api/rules/interference-links', params={'created_by': 'EEE'}).json()['total'] == 0
    client.user.is_admin = 1
    assert client.get('/api/rules/interference-links').json()['total'] == 5


@pytest.mark.parametrize('time', ['bad', '2026-02-30 14:39:07', '2026-11-30T14:39:07', '2026-1-1 00:00:00'])
def test_invalid_time_never_falls_back_to_unfiltered_list(client, time):
    assert client.get('/api/rules/interference-links', params={'imported_at': time}).status_code == 422


def test_selected_delete_deduplicates_ids_preserves_everything_else(client, db):
    ids = seed(db)
    db.add(FilteredItem(raw_data_id=777, matched_reason='historic reason'))
    db.commit()
    response = client.post('/api/rules/interference-links/delete-selected', json={'ids': [ids[0], ids[1], ids[0]]})
    assert response.status_code == 200 and response.json() == {'deleted': 2}
    assert {row.id for row in db.query(InterferenceLink)} == set(ids[2:])
    assert db.query(FilteredItem).one().matched_reason == 'historic reason'


def test_forbidden_mixed_selection_is_atomic(client, db):
    ids = seed(db)
    assert client.post('/api/rules/interference-links/delete-selected', json={'ids': [ids[0], ids[4]]}).status_code == 403
    assert db.query(InterferenceLink).count() == 5
    assert client.delete(f'/api/rules/interference-links/{ids[4]}').status_code == 403
    assert client.post('/api/rules/interference-links/bulk-delete', json={'category_code': 'tv'}).status_code == 403
    assert client.get('/api/rules/interference-links/category-count', params={'category_code': 'tv'}).status_code == 403
    assert db.query(InterferenceLink).count() == 5


def test_stale_selection_is_atomic_and_repeat_is_conflict(client, db):
    ids = seed(db)
    assert client.post('/api/rules/interference-links/delete-selected', json={'ids': [ids[0], 999999]}).status_code == 409
    assert db.query(InterferenceLink).count() == 5
    assert client.post('/api/rules/interference-links/delete-selected', json={'ids': [ids[0]]}).status_code == 200
    assert client.post('/api/rules/interference-links/delete-selected', json={'ids': [ids[0]]}).status_code == 409
    assert db.query(InterferenceLink).count() == 4


@pytest.mark.parametrize('payload', [{}, {'ids': []}, {'ids': [0]}, {'ids': [-1]}, {'ids': [True]},
                                    {'ids': ['1']}, {'ids': [1.5]}, {'ids': [1], 'category_code': 'tv'},
                                    {'ids': list(range(1, 2002))}])
def test_invalid_selection_rejected_before_mutation(client, db, payload):
    seed(db)
    assert client.post('/api/rules/interference-links/delete-selected', json=payload).status_code == 422
    assert db.query(InterferenceLink).count() == 5


def test_admin_can_select_multiple_categories_and_limit_is_supported(client, db):
    client.user.is_admin = 1
    rows = [InterferenceLink(url=f'qa-{i}', category_code='camera' if i % 2 else 'tv') for i in range(2000)]
    db.add_all(rows); db.commit()
    res = client.post('/api/rules/interference-links/delete-selected', json={'ids': [r.id for r in rows]})
    assert res.status_code == 200 and res.json()['deleted'] == 2000
    assert db.query(InterferenceLink).count() == 0


def test_import_permission_preflight_then_legacy_delete_and_category_count(client, db):
    mixed = '链接,品类\nhttps://new.camera,camera\nhttps://new.tv,tv\n'
    res = client.post('/api/rules/interference-links/import', files={'file': ('mixed.csv', mixed.encode(), 'text/csv')})
    assert res.status_code == 403
    assert db.query(InterferenceLink).count() == 0
    csv = '链接,品类,备注\nhttps://new.camera,监控摄像头,ok\nhttps://new.camera,camera,duplicate\n'
    res = client.post('/api/rules/interference-links/import', files={'file': ('good.csv', csv.encode(), 'text/csv')})
    assert res.json() == {'imported': 1, 'skipped': 1, 'errors': []}
    assert client.get('/api/rules/interference-links/category-count', params={'category_code': 'camera'}).json()['count'] == 1
    id = db.query(InterferenceLink).one().id
    assert client.delete(f'/api/rules/interference-links/{id}').status_code == 204
    assert client.delete(f'/api/rules/interference-links/{id}').status_code == 404
    seed(db)
    assert client.post('/api/rules/interference-links/bulk-delete', json={'category_code': 'camera'}).json()['deleted'] == 4
    assert db.query(InterferenceLink).one().category_code == 'tv'


@pytest.mark.parametrize('operation', ['selected', 'single', 'category', 'import'])
def test_successful_write_invalidates_current_process_cleaner_cache(client, db, monkeypatch, operation):
    monkeypatch.setattr(rawdata_cache, '_enabled', True)
    rawdata_cache.invalidate_rawdata_cache()
    try:
        ids = seed(db)
        before = data_cleaner._load_interference_links(db, 'camera')['camera']
        if operation == 'selected':
            response = client.post('/api/rules/interference-links/delete-selected', json={'ids': ids[:2]})
            expected = 2
        elif operation == 'single':
            response = client.delete(f'/api/rules/interference-links/{ids[0]}')
            expected = 3
        elif operation == 'category':
            response = client.post('/api/rules/interference-links/bulk-delete', json={'category_code': 'camera'})
            expected = 0
        else:
            response = client.post('/api/rules/interference-links/import', files={'file': ('good.csv', '链接,品类\nhttps://new.camera,camera\n'.encode(), 'text/csv')})
            expected = 5
        assert response.status_code in (200, 204)
        after = data_cleaner._load_interference_links(db, 'camera').get('camera', {})
        assert len(before) == 4 and len(after) == expected
        assert data_cleaner._matches_interference_links(
            SimpleNamespace(item_url='https://qa.test/0'),
            data_cleaner._build_interference_link_index({'camera': after}, 'camera'),
        ) == (None if operation != 'import' else 'https://qa.test/0')
    finally:
        rawdata_cache.invalidate_rawdata_cache()
