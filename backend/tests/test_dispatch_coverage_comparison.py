"""Rule coverage comparisons: real SQL/API, isolated SQLite fixtures."""
import pytest
from tests.test_dispatch_api import client_and_db, _set_dispatch_user
from app.models.schemas import Category, DispatchRule, DispatchBatch, DispatchItem, RawDataRecord, UploadFileRecord
from app.services.dispatch_coverage import previous_month, change_ratio, monthly_summaries


def seed(db, month, sales=(10, 20), *, platform='JD', week=0, category='headphone', rule=None, status='done'):
    upload = UploadFileRecord(filename=f'{month}-{platform}-{week}.xlsx', platform=platform, status='done')
    db.add(upload); db.flush()
    batch = DispatchBatch(file_id=upload.id, status=status)
    db.add(batch); db.flush()
    for idx, qty in enumerate(sales):
        raw = RawDataRecord(file_id=upload.id, month=month, platform=platform, week_of_month=week,
                            item_id=f'{upload.id}-{idx}', sales_qty=qty, item_name='耳机')
        db.add(raw); db.flush()
        db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code=category, matched_rule_id=rule))
    db.commit()
    return batch


def rules(db):
    db.add_all([Category(code='headphone', name='耳机'), Category(code='speaker', name='音箱')])
    rule = DispatchRule(category_code='headphone', platform=None, field='item_name', match_type='contains', value='耳机', is_active=1)
    empty = DispatchRule(category_code='headphone', platform=None, field='item_name', match_type='contains', value='无命中', is_active=1)
    db.add_all([rule, empty]); db.commit()
    return rule, empty


def get(client, **params):
    response = client.get('/api/dispatch/rule-coverage', params={'months': [202601], **params})
    assert response.status_code == 200, response.text
    return response.json()


def test_summary_history_year_boundary_filters_and_zero_toggle_data(client_and_db):
    client, db = client_and_db; rule, empty = rules(db)
    for month, sales in [(202509, (10,)), (202510, (10,)), (202511, (10, 20)), (202512, (20, 30, 50)), (202601, (None, 10, 20, 30))]:
        seed(db, month, sales, rule=rule.id)
    seed(db, 202601, (1000,), platform='tmall', rule=rule.id)
    seed(db, 202601, (9000,), category='speaker')
    seed(db, 202601, (8000,), week=1, rule=rule.id)
    body = get(client, category_codes=['headphone'], platforms=['jd'])
    assert body['total'] == 2
    row = next(r for r in body['rows'] if r['rule_id'] == rule.id)
    assert row['assigned_count'] == 4
    assert row['previous_month_counts'] == [dict(month=m, assigned_count=c) for m, c in [(202512, 3), (202511, 2), (202510, 1)]]
    summary = {r['month']: r for r in body['monthly_summary']}
    assert list(summary) == [202601, 202512, 202511, 202510]
    assert summary[202601]['sales_qty'] == 60
    assert summary[202601]['count_change_ratio'] == pytest.approx(1/3)
    assert summary[202601]['sales_change_ratio'] == -.4
    assert summary[202601]['count_large_change'] and summary[202601]['sales_large_change']
    assert summary[202510]['previous_assigned_count'] == 1  # extra baseline fetched
    assert [r['month'] for r in summary.values() if r['is_selected']] == [202601]
    assert next(r for r in body['rows'] if r['rule_id'] == empty.id)['previous_month_counts'][0]['assigned_count'] == 0
    multi = get(client, months=[202512, 202601, 202601], category_codes=['headphone'], platforms=['jd'])
    assert multi['total'] == 4 and multi['months'] == [202512, 202601]
    assert len(multi['monthly_summary']) == 5


def test_latest_done_and_historical_disabled_or_no_rule_results(client_and_db):
    client, db = client_and_db; rule, _ = rules(db)
    original = seed(db, 202601, (50,), rule=rule.id)
    raw = db.query(RawDataRecord).filter_by(file_id=original.file_id).one()
    newer = DispatchBatch(file_id=original.file_id, status='done')
    db.add(newer); db.flush()
    db.add(DispatchItem(batch_id=newer.id, raw_data_id=raw.id, category_code='headphone', matched_rule_id=rule.id))
    db.add(DispatchItem(batch_id=newer.id, raw_data_id=raw.id, category_code='speaker'))
    db.add(DispatchBatch(file_id=original.file_id, status='error')); db.commit()
    seed(db, 202601, (None,), rule=987654)  # deleted rule
    seed(db, 202601, (20,), status='running', rule=rule.id)
    body = get(client)
    assert body['monthly_summary'][0]['assigned_count'] == 3
    assert body['monthly_summary'][0]['sales_qty'] == 100  # each category counts once
    assert next(r for r in body['rows'] if r['rule_id'] == rule.id)['assigned_count'] == 1
    rule.is_active = 0; db.commit()
    body = get(client)
    assert rule.id not in {r['rule_id'] for r in body['rows']}
    assert body['monthly_summary'][0]['assigned_count'] == 3
    assert body['monthly_summary'][0]['sales_qty'] == 100


def test_missing_source_zero_baseline_and_negative_sales(client_and_db):
    client, db = client_and_db; rule, _ = rules(db)
    seed(db, 202512, (), rule=rule.id)  # no raw source
    seed(db, 202511, (0,), rule=rule.id, status='running')  # source exists, not done
    seed(db, 202601, (-10,), rule=rule.id)
    body = get(client)
    hist = body['rows'][0]['previous_month_counts']
    assert hist == [dict(month=202512, assigned_count=None), dict(month=202511, assigned_count=0), dict(month=202510, assigned_count=None)]
    summaries = {r['month']: r for r in body['monthly_summary']}
    assert summaries[202601]['sales_qty'] == -10
    assert summaries[202601]['sales_change_ratio'] is None and not summaries[202601]['sales_large_change']
    assert not summaries[202512]['has_source']
    seed(db, 202512, (0,), rule=rule.id, status='error')
    body = get(client)
    assert body['monthly_summary'][0]['count_large_change']
    assert body['monthly_summary'][0]['sales_large_change']
    assert body['monthly_summary'][0]['count_change_ratio'] is None


def test_weekly_aggregate_and_explicit_week_filter(client_and_db):
    client, db = client_and_db; rule, _ = rules(db)
    for month in [202512, 202601]:
        seed(db, month, (90,), rule=rule.id)
        seed(db, month, (10,), rule=rule.id, week=1)
        seed(db, month, (20,), rule=rule.id, week=2)
    body = get(client, period_type='week')
    assert body['total'] == 4  # two rules x two weeks
    assert body['monthly_summary'][0]['sales_qty'] == 30
    assert all(r['previous_month_counts'][0]['assigned_count'] == (2 if r['rule_id'] == rule.id else 0) for r in body['rows'])
    single = get(client, period_type='week', weeks=['1'])
    assert single['monthly_summary'][0]['sales_qty'] == 10
    assert single['rows'][0]['previous_month_counts'][0]['assigned_count'] in (0, 1)


def test_category_permissions_history_summary_and_direct_dispatch(client_and_db):
    client, db = client_and_db; rule, _ = rules(db)
    for month in [202512, 202601]:
        seed(db, month, (10,), rule=rule.id)
        seed(db, month, (999,), category='speaker')
    _set_dispatch_user(client, category_permissions=['headphone'])
    body = get(client)
    assert body['monthly_summary'][0]['sales_qty'] == 10
    assert {r['category_code'] for r in body['rows']} == {'headphone'}
    denied = get(client, category_codes=['speaker'])
    assert not denied['rows'] and all(r['assigned_count'] == r['sales_qty'] == 0 for r in denied['monthly_summary'])
    _set_dispatch_user(client, category_permissions=['not-a-category'])
    assert all(r['sales_qty'] == 0 for r in get(client)['monthly_summary'])
    _set_dispatch_user(client, is_admin=1)
    direct = get(client, category_codes=['speaker'])
    assert not direct['rows'] and direct['monthly_summary'][0]['sales_qty'] == 999


@pytest.mark.parametrize('params,status', [({'months': []},422), ({'months': [202613]},400), ({'months': [99999]},400), ({'period_type':'day'},422), ({'weeks':['0'], 'period_type':'week'},422), ({'weeks':['1']},422)])
def test_invalid_filters(client_and_db, params, status):
    client, _ = client_and_db
    assert client.get('/api/dispatch/rule-coverage', params={'months':[202601], **params}).status_code == status


def test_threshold_boundary_and_calendar_helpers():
    assert previous_month(202601, 3) == 202510
    assert change_ratio(0, 10) == -1
    assert change_ratio(10, -10) == 2
    assert change_ratio(3, 0) is None
    rows = monthly_summaries([202601], [202601], {202512, 202601}, {202512:(10,100),202601:(13,71)})
    assert rows[0]['count_large_change'] and not rows[0]['sales_large_change']


def test_no_current_source_does_not_report_artificial_drop():
    row = monthly_summaries([202601], [202601], {202512}, {202512:(10,100)})[0]
    assert row['count_change_ratio'] is None and row['sales_change_ratio'] is None
    assert not row['count_large_change'] and not row['sales_large_change']
