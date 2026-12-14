"""The archive-only search field uses historical reason snapshots and shared terms."""
from types import SimpleNamespace
import pytest
from app.core.auth_deps import get_current_user
from app.models.schemas import FilteredItem
from tests.test_filtered_reason import reasons
from tests.test_filtered_items_sort import archive


@pytest.mark.parametrize('keyword,expected', [
    ('儿童1', [1, 0]), ('儿童1，干扰链接库', [2, 1, 0]),
    ('价格\n干扰链接库;不存在、价格', [2, 1]), ('100%_off', [2]), ('%', [2]),
    ('_', [2]), ('example.test/', [2]), ("' OR 1=1 --", []),
    ('', [3, 2, 1, 0]), ('   ', [3, 2, 1, 0]), ('x'*501, []),
])
def test_reason_search_field_literal_terms_and_legacy(reasons, keyword, expected):
    client, jobs, items = reasons
    r = client.get('/api/rules/filtered-items', params={'clean_job_id': jobs[0].id, 'search_by': 'matched_reason', 'keyword': keyword})
    assert r.status_code == 200
    assert r.json()['total'] == len(expected)
    assert [x['id'] for x in r.json()['items']] == [items[i].id for i in expected]


def test_top_reason_composes_with_independent_reason_sort_paging_and_no_writes(reasons, db):
    client, jobs, items = reasons
    before = [(i.id, i.matched_reason, i.is_recovered) for i in db.query(FilteredItem).order_by(FilteredItem.id)]
    params={'clean_job_id':jobs[0].id,'search_by':'matched_reason','keyword':'儿童1','sort_by':'item_name_asc','page_size':1}
    for page, index in [(1,1),(2,0)]:
        body=client.get('/api/rules/filtered-items',params={**params,'page':page}).json()
        assert body['total']==2 and body['items'][0]['id']==items[index].id
    body=client.get('/api/rules/filtered-items',params={**params,'reason_keyword':'价格'}).json()
    assert body['total']==1 and body['items'][0]['id']==items[1].id
    assert client.get('/api/rules/filtered-items',params={**params,'reason_keyword':'链接'}).json()['total']==0
    assert client.get('/api/rules/filtered-items',params={**params,'page':50}).json()['items']==[]
    assert client.get('/api/rules/filtered-items',params={**params,'search_by':'unknown','keyword':'B'}).json()['items'][0]['id']==items[0].id
    assert before==[(i.id,i.matched_reason,i.is_recovered) for i in db.query(FilteredItem).order_by(FilteredItem.id)]


def test_top_reason_scope_and_authorization(reasons, db):
    client,jobs,items=reasons
    # A matching reason in the private task and in a recovered archive must stay hidden.
    for fi in db.query(FilteredItem).filter(~FilteredItem.id.in_([x.id for x in items])):fi.matched_reason='儿童1'
    db.commit()
    user=SimpleNamespace(is_admin=0,category_permissions=['camera'],permissions=['processing_workbench'])
    client.app.dependency_overrides[get_current_user]=lambda:user
    params={'search_by':'matched_reason','keyword':'儿童1'}
    assert client.get('/api/rules/filtered-items',params=params).json()['total']==2
    assert client.get('/api/rules/filtered-items',params={**params,'clean_job_id':jobs[1].id}).json()['total']==0
    user.permissions=['product_management']
    assert client.get('/api/rules/filtered-items',params=params).status_code==403
    client.app.dependency_overrides.clear()
    assert client.get('/api/rules/filtered-items',params=params).status_code==401
