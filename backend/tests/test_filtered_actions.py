"""Workbench filtered exclusions and bounded, task-scoped batch recovery."""
from types import SimpleNamespace
import pytest
from app.api import match_api
from app.core.auth_deps import get_current_user
from app.models.schemas import FilteredItem, MatchResult, CleanedDataRecord, ItemExclusion, PublishJob, RawDataRecord
from tests.test_filtered_recovery import recovery


def test_exclude_is_atomic_visible_revertible_and_keeps_raw(recovery, db):
    client, jobs, items, model = recovery
    client.app.include_router(match_api.router)
    fi = items[0]
    raw = db.get(RawDataRecord, fi.raw_data_id)
    original = (raw.sales_qty, raw.sales_amount, raw.price, raw.week)
    result = client.post(f'/api/rules/filtered-items/{fi.id}/exclude')
    assert result.status_code == 200 and result.json() == {'excluded': 1}
    mr = db.query(MatchResult).filter_by(clean_job_id=jobs[0].id, raw_data_id=raw.id).one()
    assert (mr.match_status, mr.model_id, mr.matched_by) == ('excluded', None, 'manual')
    assert mr.prev_match_status == 'matched' and mr.prev_model_id == model.id
    assert db.query(ItemExclusion).one().category_code == 'camera'
    assert (jobs[0].row_filtered, jobs[0].row_out) == (4, 1)
    assert fi.is_recovered == 1 and db.query(PublishJob).count() == 0
    assert client.get(f'/api/match/{jobs[0].id}/pending?status=excluded').json()['total'] == 1
    assert client.post(f'/api/rules/filtered-items/{fi.id}/exclude').status_code == 404
    assert client.post(f'/api/match/items/{mr.id}/revert').status_code == 200
    assert mr.match_status == 'matched' and mr.model_id == model.id
    assert db.query(ItemExclusion).count() == 0
    assert (raw.sales_qty, raw.sales_amount, raw.price, raw.week) == original


@pytest.mark.parametrize('index', [1, 3, 4])
def test_exclude_unknown_zero_missing_values(recovery, db, index):
    client, jobs, items, _ = recovery
    fi = items[index]
    assert client.post(f'/api/rules/filtered-items/{fi.id}/exclude').status_code == 200
    assert db.query(MatchResult).one().match_status == 'excluded'
    assert db.query(CleanedDataRecord).one().sales_qty == db.get(RawDataRecord, fi.raw_data_id).sales_qty


def test_exclude_duplicate_archives_and_existing_excluded_snapshot(recovery, db):
    client, jobs, items, model = recovery
    fi = items[0]
    duplicate = FilteredItem(clean_job_id=jobs[0].id, raw_data_id=fi.raw_data_id)
    db.add_all([duplicate, MatchResult(clean_job_id=jobs[0].id, raw_data_id=fi.raw_data_id,
        match_status='excluded', prev_match_status='confirmed', prev_model_id=model.id, review_note='keep')])
    db.commit()
    assert client.post(f'/api/rules/filtered-items/{fi.id}/exclude').status_code == 200
    assert duplicate.is_recovered == 1
    mr = db.query(MatchResult).one()
    assert (mr.prev_match_status, mr.prev_model_id, mr.review_note) == ('confirmed', model.id, 'keep')
    assert db.query(CleanedDataRecord).count() == 1
    assert jobs[0].row_filtered == 4


@pytest.mark.parametrize('state', ['queued', 'cleaning', 'matching', 'failed'])
def test_exclude_rejects_busy(recovery, db, state):
    client, jobs, items, _ = recovery
    jobs[0].status = state; db.commit()
    assert client.post(f'/api/rules/filtered-items/{items[0].id}/exclude').status_code == 409
    assert items[0].is_recovered == 0 and db.query(MatchResult).count() == 0


def test_exclude_broken_reference_and_missing(recovery, db):
    client, jobs, items, _ = recovery
    items[0].raw_data_id = 999999; db.commit()
    for target in [items[0].id, 999999]:
        assert client.post(f'/api/rules/filtered-items/{target}/exclude').status_code == 404
    assert items[0].is_recovered == 0


def test_exclude_store_failure_rolls_back_all(recovery, db, monkeypatch):
    client, jobs, items, _ = recovery
    def fail(*args, **kwargs):
        raise RuntimeError('exclude store failure')
    monkeypatch.setattr('app.services.exclusion_store.upsert_exclusion_for_raw', fail)
    with pytest.raises(RuntimeError, match='exclude store failure'):
        client.post(f'/api/rules/filtered-items/{items[0].id}/exclude')
    db.expire_all()
    assert items[0].is_recovered == 0 and jobs[0].row_out == 0
    assert db.query(CleanedDataRecord).count() == db.query(MatchResult).count() == db.query(ItemExclusion).count() == 0


def test_exclusion_permissions_and_other_task_isolation(recovery, db):
    client, jobs, items, _ = recovery
    user = SimpleNamespace(is_admin=0, category_permissions=['camera'], permissions=['processing_workbench'])
    client.app.dependency_overrides[get_current_user] = lambda: user
    assert client.post(f'/api/rules/filtered-items/{items[5].id}/exclude').status_code == 404
    assert items[5].is_recovered == 0
    user.permissions = ['product_management']
    assert client.post(f'/api/rules/filtered-items/{items[0].id}/exclude').status_code == 403
    assert items[0].is_recovered == 0
    client.app.dependency_overrides.pop(get_current_user)
    assert client.post(f'/api/rules/filtered-items/{items[0].id}/exclude').status_code == 401


def test_batch_task_scope_skips_foreign_repeated_missing_and_empty(recovery, db):
    client, jobs, items, _ = recovery
    url = '/api/rules/filtered-items/recover-batch'
    payload = {'ids': [items[0].id, items[0].id, items[5].id, 999999], 'clean_job_id': jobs[0].id}
    assert client.post(url, json=payload).json() == {'recovered': 1}
    assert items[5].is_recovered == 0
    assert client.post(url, json=payload).json() == {'recovered': 0}
    assert client.post(url, json={'ids': [], 'clean_job_id': jobs[0].id}).json() == {'recovered': 0}
    assert client.post(url, json={'ids': [items[1].id] * 500, 'clean_job_id': jobs[0].id}).json() == {'recovered': 1}


@pytest.mark.parametrize('payload', [{'ids':[1]*501}, {'ids':[0]}, {'ids':[-1]}, {'ids':['1']}, {'ids':[True]}, {'ids':[], 'clean_job_id':0}])
def test_batch_validation_does_not_write(recovery, db, payload):
    client, jobs, items, _ = recovery
    assert client.post('/api/rules/filtered-items/recover-batch', json=payload).status_code == 422
    assert db.query(CleanedDataRecord).count() == 0
    assert all(fi.is_recovered == 0 for fi in items)
