"""Raw sales totals must follow the visible review or archive query before paging."""
import pytest

from app.models.schemas import (
    Category, CleanedDataRecord, DispatchItem, MatchResultAttr, MatchResultCandidate,
    RawDataRecord, User,
)
from tests.test_match_sales_amount_sort import scope


@pytest.mark.parametrize("archive", [False, True])
def test_sales_all_pages_zero_null_signed_and_access(db, scope, archive):
    client, jobs, matches, _, user = scope
    for match, qty in zip(matches, [12, 12, 0, None, -1, 7]):
        db.get(RawDataRecord, match.raw_data_id).sales_qty = qty
    db.commit()
    url = '/api/rules/filtered-items' if archive else f'/api/match/{jobs[0].id}/pending'
    params = dict(clean_job_id=jobs[0].id, page_size=2, sort_by='sales_amount_desc')
    for page in [1, 2, 3, 99]:
        data = client.get(url, params={**params, 'page': page}).json()
        assert (data['total'], data['total_sales_qty']) == (6, 30)
        assert len(data['items']) == (0 if page == 99 else 2)
    for term, expected in [('AMOUNT-0 AMOUNT-1', 24), ('AMOUNT-4', -1),
                           ('AMOUNT-3', 0), ('none', 0)]:
        assert client.get(url, params={**params, 'keyword': term}).json()['total_sales_qty'] == expected
    assert client.get(url, params={**params, 'page': 0}).status_code == 422
    user['value'] = User(is_admin=0, category_permissions=['other'], permissions=['processing_workbench'])
    response = client.get(url, params=params)
    if archive:
        assert response.json()['total_sales_qty'] == 0
    else:
        assert response.status_code == 404


def test_sales_status_subsets_and_mutation(db, scope):
    client, jobs, matches, _, _ = scope
    url = f'/api/match/{jobs[0].id}/pending'
    matches[0].brand_identified = 0
    matches[3].match_status = 'url_matched'
    matches[4].match_status = 'matched'
    matches[5].match_status = 'ignored'
    db.add(MatchResultCandidate(match_result_id=matches[1].id, model_id=1,
                                match_source='white_label', rank=1, score=10))
    for index, match in enumerate(matches):
        cleaned = db.query(CleanedDataRecord).filter_by(raw_data_id=match.raw_data_id).one()
        cleaned.brand_std = 'head' if index < 2 else 'tail'
        cleaned.sales_qty = 100 if index < 2 else 1
        cleaned.corrected_sales_qty = 500
    db.commit()
    for params, expected in [
        ({}, 297), ({'brand_identified': 0}, 100), ({'white_label': 1}, 99),
        ({'top_brands': 1}, 199), ({'sales_min': 98, 'price_max': 98}, 98),
        ({'status': 'matched'}, 193), ({'status': 'ignored'}, 95),
        ({'status': 'disputed'}, 0),
    ]:
        assert client.get(url, params=params).json()['total_sales_qty'] == expected
    assert client.put(f'/api/match/confirm/{matches[0].id}', json={'ignored': True}).status_code == 200
    assert client.get(url).json()['total_sales_qty'] == 197
    assert client.get(url, params={'status': 'ignored'}).json()['total_sales_qty'] == 195
    assert client.get(f'/api/match/{jobs[0].id}/summary').json()['total_sales_qty'] == 585


def test_sales_dispatch_categories_and_attributes_do_not_multiply_matches(db, scope):
    client, jobs, matches, _, _ = scope
    job, first = jobs[0], matches[0]
    job.dispatch_batch_id = 77
    job.dispatch_category_code = 'amount'
    db.add(Category(code='also', name='A'))
    for code in ('amount', 'also'):
        db.add(DispatchItem(batch_id=77, raw_data_id=first.raw_data_id, category_code=code))
        db.add(MatchResultAttr(match_result_id=first.id, attr_name=code, attr_value='x'))
    db.commit()
    url = f'/api/match/{job.id}/pending'
    data = client.get(url).json()
    assert (data['total'], data['total_sales_qty']) == (6, 585)
    row, = [r for r in data['items'] if r['id'] == first.id]
    assert row['category_name'] == '金额测试' and row['attr_count'] == 2
    subset = client.get(url, params={'category_name': 'also'}).json()
    assert (subset['total'], subset['total_sales_qty']) == (1, 100)
    assert subset['items'][0]['category_name'] == 'A'


def test_archive_sales_excludes_recovered_and_filters_reason(db, scope):
    client, jobs, _, archive, _ = scope
    archive[0].matched_reason = '旧_规则'
    archive[1].matched_reason = '旧X规则'
    db.commit()
    url = '/api/rules/filtered-items'
    params = dict(clean_job_id=jobs[0].id, reason_keyword='_', keyword='AMOUNT')
    assert client.get(url, params=params).json()['total_sales_qty'] == 100
    archive[0].is_recovered = 1
    db.commit()
    assert client.get(url, params=params).json()['total_sales_qty'] == 0


@pytest.mark.parametrize('sort_by,order', [
    ('sales_qty_asc', [4, 2, 0, 1, 5, 3]),
    ('sales_qty_desc', [5, 0, 1, 2, 4, 3]),
    ('price_asc', [5, 4, 3, 2, 1, 0]),
    ('price_desc', [0, 1, 2, 3, 4, 5]),
])
def test_sales_tied_rows_page_once_and_keep_full_sum(db, scope, sort_by, order):
    client, jobs, matches, _, _ = scope
    for match, qty in zip(matches, [12, 12, 0, None, -1, 100]):
        db.get(RawDataRecord, match.raw_data_id).sales_qty = qty
    db.commit()
    ids = []
    for page in (1, 2, 3):
        data = client.get(f'/api/match/{jobs[0].id}/pending', params={
            'sort_by': sort_by, 'page': page, 'page_size': 2,
        }).json()
        assert data['total_sales_qty'] == 123
        ids.extend(row['id'] for row in data['items'])
    assert ids == [matches[i].id for i in order]
