"""Full-result sorting, legacy archive compatibility and recovery invariants."""
from datetime import datetime, timedelta
import pytest
from tests.test_intervention_rules_api import _make_client
from app.models.schemas import CleanJobRecord, FilteredItem, RawDataRecord, CleanedDataRecord, UploadFileRecord


@pytest.fixture
def archive(db):
    upload = UploadFileRecord(filename='archive.csv', platform='jd')
    db.add(upload)
    db.flush()
    jobs = [CleanJobRecord(file_ids=[upload.id], status='done') for _ in range(2)]
    db.add_all(jobs)
    db.flush()
    items = []
    for i, (name, qty, price) in enumerate([('B', 10, 20), ('A', 0, 50), ('C', 10, 10), ('D', None, None)]):
        raw = RawDataRecord(file_id=upload.id, item_name=name, brand_raw='brand-'+name, sales_qty=qty, price=price)
        db.add(raw)
        db.flush()
        fi = FilteredItem(raw_data_id=raw.id, clean_job_id=jobs[0].id, created_at=datetime(2026, 12, 1)+timedelta(days=i), matched_keyword=None, matched_reason=None)
        db.add(fi)
        db.flush()
        items.append(fi)
    for job, recovered in [(jobs[0], 1), (jobs[1], 0)]:
        raw = RawDataRecord(file_id=upload.id, item_name='hidden', sales_qty=99999)
        db.add(raw)
        db.flush()
        db.add(FilteredItem(raw_data_id=raw.id, clean_job_id=job.id, is_recovered=recovered))
    db.commit()
    return _make_client(db), jobs, items


@pytest.mark.parametrize('sort_by,expected', [
    ('default', [3, 2, 1, 0]), ('unknown', [3, 2, 1, 0]),
    ('item_name_asc', [1, 0, 2, 3]), ('item_name_desc', [3, 2, 0, 1]),
    ('sales_qty_desc', [2, 0, 1, 3]), ('sales_qty_asc', [1, 2, 0, 3]),
    ('price_desc', [1, 0, 2, 3]), ('price_asc', [2, 0, 1, 3]),
    ('updated_at_desc', [3, 2, 1, 0]), ('updated_at_asc', [0, 1, 2, 3]),
])
def test_sort_before_pagination_and_isolate_job(archive, sort_by, expected):
    client, jobs, items = archive
    ids = []
    for page in (1, 2):
        r = client.get('/api/rules/filtered-items', params={'clean_job_id': jobs[0].id, 'sort_by': sort_by, 'page': page, 'page_size': 2})
        assert r.status_code == 200
        body = r.json()
        assert body['total'] == 4
        ids.extend(x['id'] for x in body['items'])
    assert ids == [items[i].id for i in expected]


def test_search_empty_legacy_and_invalid_page(archive):
    client, jobs, items = archive
    params = {'clean_job_id': jobs[0].id, 'sort_by': 'sales_qty_desc'}
    for field, keyword in [('item_name', 'A'), ('brand_raw', 'brand-A')]:
        body = client.get('/api/rules/filtered-items', params={**params, 'search_by': field, 'keyword': keyword}).json()
        assert body['total'] == 1
        assert body['items'][0]['sales_qty'] == 0
        assert body['items'][0]['matched_reason'] is None
    assert client.get('/api/rules/filtered-items', params={**params, 'keyword': 'absent'}).json()['total'] == 0
    assert client.get('/api/rules/filtered-items', params={**params, 'page': 50}).json()['items'] == []
    for bad in [{'page': 0}, {'page_size': 101}]:
        assert client.get('/api/rules/filtered-items', params=bad).status_code == 422


def test_recover_once_preserves_data_and_archive_default(archive, db):
    client, jobs, items = archive
    fi = items[0]
    assert client.post(f'/api/rules/filtered-items/{fi.id}/recover').json() == {'recovered': 1}
    assert client.post(f'/api/rules/filtered-items/{fi.id}/recover').status_code == 404
    assert client.post('/api/rules/filtered-items/recover-batch', json={'ids': [fi.id, items[1].id, 999999]}).json() == {'recovered': 1}
    clean = db.query(CleanedDataRecord).filter_by(raw_data_id=fi.raw_data_id).one()
    assert clean.sales_qty == 10 and clean.price == 20 and clean.is_recovered == 1
    assert db.get(FilteredItem, fi.id).is_recovered == 1
    default = client.get('/api/rules/filtered-items', params={'clean_job_id': jobs[0].id}).json()
    assert [x['id'] for x in default['items']] == [items[3].id, items[2].id]


def test_sort_keeps_current_production_permissions(archive, db):
    from types import SimpleNamespace
    from app.core.auth_deps import get_current_user
    from app.models.schemas import Category
    client, jobs, items = archive
    db.add_all([Category(code="camera", name="Camera"), Category(code="tablet", name="Tablet")])
    jobs[0].category_code = jobs[0].dispatch_category_code = "camera"
    jobs[1].category_code = jobs[1].dispatch_category_code = "tablet"
    db.commit()
    client.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(is_admin=0, permissions=["processing_workbench"], category_permissions=["camera"], username="limited")
    for order in ["default", "item_name_asc", "item_name_desc", "sales_qty_asc", "sales_qty_desc", "price_asc", "price_desc", "updated_at_asc", "updated_at_desc"]:
        own = client.get("/api/rules/filtered-items", params={"clean_job_id": jobs[0].id, "sort_by": order}).json()
        hidden = client.get("/api/rules/filtered-items", params={"clean_job_id": jobs[1].id, "sort_by": order}).json()
        assert own["total"] == 4 and hidden["total"] == 0
    client.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(is_admin=0, permissions=[], category_permissions=["camera"], username="denied")
    assert client.get("/api/rules/filtered-items", params={"sort_by": "sales_qty_desc"}).status_code == 403
