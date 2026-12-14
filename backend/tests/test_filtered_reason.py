"""Historical reason filtering composes with archive search, paging and ACLs."""
from types import SimpleNamespace
import pytest
from app.core.auth_deps import get_current_user
from app.models.schemas import Category, FilteredItem, RawDataRecord
from tests.test_filtered_items_sort import archive


@pytest.fixture
def reasons(archive, db):
    client, jobs, items = archive
    reasons = ['命中规则「儿童1」：商品名称不包含 [儿童]', '命中规则「儿童1」：价格 < 100',
               '命中干扰链接库：https://example.test/100%_off', None]
    for row, reason in zip(items, reasons):
        row.matched_reason = reason
    # Rule name/keyword are deliberately different from the reason snapshot.
    items[3].matched_keyword = '儿童1'
    items[3].intervention_rule_name = '儿童1'
    jobs[0].category_code = 'camera'; jobs[1].category_code = 'tablet'
    db.add_all([Category(code='camera', name='摄像头'), Category(code='tablet', name='平板')])
    db.commit()
    return client, jobs, items


@pytest.mark.parametrize('reason,expected', [
    ('儿童1', [1, 0]), ('  商品名称不包含  ', [0]), ('价格 < 100', [1]),
    ('100%_off', [2]), ('%', [2]), ('_', [2]), ('example.test/', [2]),
    ('儿童1 价格', []), ("' OR 1=1 --", []), ('不存在', []), ('', [3, 2, 1, 0]),
    ('   ', [3, 2, 1, 0]), ('x'*500, []),
])
def test_reason_literal_snapshot_and_legacy(reasons, reason, expected):
    client, jobs, items = reasons
    r = client.get('/api/rules/filtered-items', params={'clean_job_id': jobs[0].id, 'reason_keyword': reason})
    assert r.status_code == 200
    assert r.json()['total'] == len(expected)
    assert [x['id'] for x in r.json()['items']] == [items[i].id for i in expected]


def test_reason_composes_with_search_sort_page_and_validates_length(reasons, db):
    client, jobs, items = reasons
    params = {'clean_job_id': jobs[0].id, 'reason_keyword': '儿童1', 'sort_by': 'item_name_asc', 'page_size': 1}
    for page, index in [(1, 1), (2, 0)]:
        body = client.get('/api/rules/filtered-items', params={**params, 'page': page}).json()
        assert body['total'] == 2 and body['items'][0]['id'] == items[index].id
    assert client.get('/api/rules/filtered-items', params={**params, 'page': 3}).json()['items'] == []
    for field, keyword in [('item_name', 'B'), ('brand_raw', 'brand-B')]:
        body = client.get('/api/rules/filtered-items', params={**params, 'search_by': field, 'keyword': keyword}).json()
        assert body['total'] == 1 and body['items'][0]['id'] == items[0].id
    assert client.get('/api/rules/filtered-items', params={'reason_keyword': 'x'*501}).status_code == 422
    assert all(fi.is_recovered == 0 for fi in items)
    assert db.query(RawDataRecord).filter_by(item_name='B').one().sales_qty == 10


def test_reason_read_permissions_and_task_isolation(reasons):
    client, jobs, items = reasons
    user = SimpleNamespace(is_admin=0, category_permissions=['camera'], permissions=['processing_workbench'])
    client.app.dependency_overrides[get_current_user] = lambda: user
    for params in ({}, {'clean_job_id': jobs[1].id}):
        body = client.get('/api/rules/filtered-items', params={**params, 'reason_keyword': 'hidden'}).json()
        assert body['total'] == 0
    assert client.get('/api/rules/filtered-items', params={'reason_keyword': '儿童1'}).json()['total'] == 2
    user.permissions = ['product_management']
    assert client.get('/api/rules/filtered-items', params={'reason_keyword': '儿童1'}).status_code == 403
    client.app.dependency_overrides.clear()
    assert client.get('/api/rules/filtered-items', params={'reason_keyword': '儿童1'}).status_code == 401
