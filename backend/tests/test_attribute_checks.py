"""Business-month edits and category-wide checks, through the real FastAPI router."""
import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from openpyxl import load_workbook
from sqlalchemy import create_engine, text, inspect

from app.models.analytics_db import PublishedItemSpec
from app.models.schemas import (AttributeCheck, CleanJobRecord, CleanedDataRecord, HistoricalMapping,
                                ItemUrlMapping, MatchResult, MetadataSpec, ModelRecord, ModelSpec, RawDataRecord)
from app.services.exporter import export_match_job
from app.services.matcher import run_match, run_match_for_result
from app.services.publisher import run_publish
from tests.test_dispute_review import dispute
from tests.test_publisher_batches import analytics_db
from tests.test_exporter import export_dir

BC, AO, AP = "静脉", "指静脉开锁", "掌静脉开锁"
rule = dict(name="掌静脉检查", condition_field=BC, condition_value="掌静脉", requirements={AO: "不支持", AP: "支持"})


@pytest.fixture
def h(dispute):
    h = dispute
    h.raw.month, h.raw.country_code, h.raw.sales_qty = 202612, 'CN', 10
    h.raw.item_id, h.raw.item_url = '123', 'https://item.jd.com/123.html'
    for field, options in [(BC, '掌静脉,指静脉'), (AO, '支持,不支持'), (AP, '支持,不支持')]:
        h.db.add(MetadataSpec(category_code='camera', spec_name=field, spec_type='enum',
                             required=1, spec_values=options))
    for name, value in [(BC, '掌静脉'), (AO, '支持')]:
        h.db.add(ModelSpec(model_id=h.model.id, spec_name=name, spec_value=value))
    h.db.commit()
    h.base = f'/api/match/{h.job.id}'
    h.rules = h.base + '/attribute-checks'
    h.edit = f'/api/match/items/{h.row.id}/task-edit'
    h.detail = f'/api/match/items/{h.row.id}/review-detail'
    return h


def body(h, model=None, specs=None):
    mid = model or h.model.id
    r = h.client.get(h.edit, params={'model_id': mid})
    assert r.status_code == 200, r.text
    return dict(model_id=mid, specs=rule['requirements'] if specs is None else specs, version=r.json()['version'])


def count(h, n, **filters):
    summary = h.client.get(h.base + '/summary', params=filters).json()
    queue = h.client.get(h.base + '/pending', params=dict(status='checks', **filters)).json()
    assert summary['checks'] == queue['total'] == n
    assert queue['total_sales_qty'] == n * 10
    return queue


def test_rules_permissions_and_live_counts(h):
    count(h, 0)
    r = h.client.post(h.rules, json=rule)
    assert r.status_code == 200, r.text
    url = h.rules + '/' + str(r.json()['id'])
    assert h.client.post(h.rules, json=rule).status_code == 409
    assert h.client.post(h.rules, json=dict(rule, name='第二条')).status_code == 200
    assert len(h.client.get(h.detail).json()['check_errors']) == 4
    assert count(h, 1)['items'][0]['match_status'] == 'confirmed'
    count(h, 0, keyword='不存在')
    count(h, 1, keyword='争议商品')
    assert h.client.put(url, json=dict(rule, enabled=False, version=1)).status_code == 200
    assert h.client.put(url, json=dict(rule, version=1)).status_code == 409
    assert h.client.delete(url + '?version=1').status_code == 409
    assert h.client.delete(url + '?version=2').status_code == 200
    assert len(h.client.get(h.detail).json()['check_errors']) == 2
    h.db.query(ModelSpec).filter_by(spec_name=AO).update({'spec_value': '不支持'})
    h.db.commit()
    assert h.client.get(h.detail).json()['check_errors'][0]['actual'] == ''
    count(h, 1)
    h.db.query(ModelSpec).filter_by(spec_name=BC).update({'spec_value': '指静脉'})
    h.db.commit()
    count(h, 0)
    h.user.is_admin = 0
    h.user.category_permissions = ['tablet']
    for target in [h.rules, h.detail, h.edit + '?model_id=1']:
        assert h.client.get(target).status_code == 404
    assert h.client.post(h.rules, json=rule).status_code == 404
    assert h.db.query(AttributeCheck).count() == 1


@pytest.mark.parametrize('bad', [dict(name='  '), dict(requirements={}), dict(requirements={BC:'指静脉'}),
                                  dict(requirements={AO:'错误'}), dict(condition_field='跨品类'), dict(condition_value=' ')])
def test_bad_rule(h, bad):
    assert h.client.post(h.rules, json={**rule, **bad}).status_code == 422
    assert h.db.query(AttributeCheck).count() == 0


def test_local_save_no_shared_writes_and_undo(h, analytics_db, export_dir):
    assert h.client.post(h.rules, json=rule).status_code == 200
    original = ItemUrlMapping(platform='jd', item_id='123', data_year=2026, data_month=11)
    history = HistoricalMapping(platform='jd', item_id='123', item_name='旧', item_name_norm='旧',
                                year=2026, month_num=11, month='2026-11', raw_payload={}, match_key_type='item_id')
    h.db.add_all([original, history])
    h.db.commit()
    data = body(h)
    assert h.client.put(h.edit, json={**data, 'specs': {AO:'不支持'}}).status_code == 422
    assert h.client.put(h.edit, json={**data, 'specs': {AP:'非法'}}).status_code == 422
    assert h.client.put(h.edit, json=data).status_code == 200
    assert h.client.put(h.edit, json=data).status_code == 409
    count(h, 0)
    assert h.db.get(ModelSpec, 2).spec_value == '支持'
    assert history.model_id is None and original.data_month == 11 and original.model_id is None
    assert h.client.get(h.detail).json()['attributes_complete']
    path = export_match_job(h.db, h.job.id)[0]['path']
    sheet = load_workbook(path, read_only=True).worksheets[0]
    headers, row = list(sheet.values)[:2]
    assert row[headers.index(AO)] == '不支持' and row[headers.index(AP)] == '支持'
    run_publish(h.db, analytics_db, h.job.id)
    assert analytics_db.query(PublishedItemSpec).filter_by(spec_name=AO).one().spec_value == '不支持'
    assert h.client.put(h.url, json={'disputed': True}).status_code == 200
    assert h.client.get(h.detail).json()['task_specs'] == data['specs']
    assert h.client.post(f'/api/match/items/{h.row.id}/revert').status_code == 200
    assert h.client.get(h.detail).json()['task_specs'] == data['specs']


def test_undo_and_definition_conflict(h):
    data = body(h)
    h.db.query(MetadataSpec).filter_by(spec_name=AP).update({'required': 0})
    h.db.commit()
    assert h.client.put(h.edit, json=data).status_code == 409
    assert h.client.put(h.edit, json=body(h)).status_code == 200
    assert h.client.post(f'/api/match/items/{h.row.id}/revert').status_code == 200
    assert h.client.get(h.detail).json()['task_specs'] is None
    h.raw.month = None
    h.db.commit()
    assert h.client.put(h.edit, json=data).status_code == 422


@pytest.mark.parametrize("single", [True, False])
@pytest.mark.parametrize("month,country,platform,category,hit", [
    (202701, 'CN', 'jd', 'camera', True), (202702, 'CN', 'jd', 'camera', False),
    (202612, 'CN', 'jd', 'camera', False), (202701, 'US', 'jd', 'camera', False),
    (202701, 'CN', 'tmall', 'camera', False), (202701, 'CN', 'jd', 'tablet', False),
])
def test_prior_month_only(h, single, month, country, platform, category, hit):
    db = h.db
    m = ModelRecord(category_code='camera', model_code='B-002', brand_code='B')
    db.add(m)
    db.commit()
    data = body(h, m.id, {BC:'掌静脉', **rule['requirements']})
    assert h.client.put(h.edit, json=data).status_code == 200
    assert h.row.model_id == m.id
    job = CleanJobRecord(category_code=category, status='reviewing')
    values = dict(platform=platform, country_code=country, item_id='123', item_name='新品', month=month, week_of_month=1)
    raw = RawDataRecord(file_id=h.raw.file_id, **values)
    db.add_all([job, raw])
    db.flush()
    record = MatchResult(clean_job_id=job.id, raw_data_id=raw.id, match_status='pending')
    db.add_all([record, CleanedDataRecord(clean_job_id=job.id, raw_data_id=raw.id, **values)])
    db.commit()
    if single:
        result = run_match_for_result(db, record.id)
    else:
        db.expunge(record)
        run_match(db, job.id)
        result = db.query(MatchResult).filter_by(clean_job_id=job.id).one()
    assert (result.match_source == 'previous_edit') is hit
    assert result.task_specs == (data['specs'] if hit else None)
    assert result.model_id == (m.id if hit else None)
    assert db.query(ItemUrlMapping).count() == 0
    assert db.query(ModelSpec).filter_by(model_id=m.id).count() == 0


def test_migration_keeps_legacy_records():
    path = Path(__file__).resolve().parents[1]/'alembic/versions/attribute_checks_20261228.py'
    spec = importlib.util.spec_from_file_location('attribute_migration', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with create_engine('sqlite://').begin() as conn:
        conn.execute(text('CREATE TABLE match_results (id INTEGER PRIMARY KEY, match_source TEXT, match_status TEXT, raw_data_id INTEGER)'))
        conn.execute(text('INSERT INTO match_results(id) VALUES (1)'))
        module.op = Operations(MigrationContext.configure(conn))
        module.upgrade()
        module.upgrade()
        assert conn.execute(text('SELECT id, task_specs, prev_task_specs FROM match_results')).one() == (1, None, None)
        module.downgrade()
        assert not inspect(conn).has_table('attribute_checks')
        assert conn.execute(text('SELECT id FROM match_results')).one() == (1,)


@pytest.mark.parametrize('disputed', [True, False])
def test_reprocessing_preserves_local_values_without_url_writes(h, disputed):
    from app.api.clean import _manual_review_snapshot, _restore_manual_reviews
    assert h.client.put(h.edit, json=body(h)).status_code == 200
    if disputed:
        assert h.client.put(h.url, json={'disputed':True}).status_code == 200
    snapshot = _manual_review_snapshot(h.db, h.job.id)
    h.row.task_specs, h.row.model_id, h.row.match_status = None, None, 'pending'
    h.db.flush()
    _restore_manual_reviews(h.db, h.job.id, snapshot)
    h.db.commit()
    assert h.row.match_status == ('disputed' if disputed else 'confirmed')
    assert h.row.task_specs == rule['requirements']
    assert h.db.query(ItemUrlMapping).count() == 0
    run_match(h.db, h.job.id)
    assert h.db.query(MatchResult).one().task_specs == rule['requirements']


def test_foreign_model_hidden_and_busy_job_rejected(h):
    other = ModelRecord(category_code='tablet', brand_code='B', model_code='F')
    h.db.add(other)
    h.db.commit()
    assert h.client.get(h.edit, params={'model_id':other.id}).status_code == 422
    payload = body(h)
    h.job.status = 'queued'
    h.db.commit()
    assert h.client.put(h.edit, json=payload).status_code == 409
    assert h.client.post(h.rules, json=rule).status_code == 409
    h.job.status = 'reviewing'
    h.db.commit()
    h.user.is_admin = 0
    h.user.category_permissions = ['tablet']
    assert h.client.put(h.edit, json=payload).status_code == 404
    assert h.row.task_specs is None


def test_cross_task_isolation_and_post_save_check(h):
    assert h.client.post(h.rules, json=rule).status_code == 200
    other = CleanJobRecord(category_code='camera', status='reviewing')
    h.db.add(other)
    h.db.flush()
    peer = MatchResult(clean_job_id=other.id, raw_data_id=h.raw.id, model_id=h.model.id, match_status='confirmed')
    h.db.add(peer)
    h.db.commit()
    r = h.client.put(h.edit, json=body(h, specs={AP: '支持'}))
    assert [e['field'] for e in r.json()['check_errors']] == [AO]
    count(h, 1)
    assert h.client.put(h.edit, json=body(h, specs={AO:'不支持'})).status_code == 200
    count(h, 0)
    assert h.client.get(f'/api/match/{other.id}/summary').json()['checks'] == 1
    assert peer.task_specs is None
    assert h.client.put(h.edit, json=body(h, specs={AO:'支持'})).status_code == 200
    count(h, 1)


def test_lock_aliases_are_read_only_fallbacks(h):
    from app.models.schemas import Category
    h.db.add(Category(code='smart_lock', name='智能门锁'))
    h.job.category_code = h.model.category_code = 'smart_lock'
    for field in h.db.query(MetadataSpec):
        field.category_code = 'smart_lock'
        field.spec_name = field.spec_name.removesuffix('开锁')
    h.db.query(ModelSpec).filter_by(spec_name=AO).update({'spec_value': '不支持'})
    h.db.add(ModelSpec(model_id=h.model.id, spec_name=AP, spec_value='支持'))
    h.db.commit()
    needs = {'指静脉': '不支持', '掌静脉': '支持'}
    assert h.client.post(h.rules, json=dict(rule, requirements=needs)).status_code == 200
    count(h, 0)
    assert h.client.get(h.detail).json()['check_errors'] == []
    preview = h.client.get(h.edit, params={'model_id': h.model.id}).json()
    assert needs.items() <= preview['specs'].items()
    h.db.add(ModelSpec(model_id=h.model.id, spec_name='掌静脉', spec_value=''))
    h.db.commit()
    count(h, 1)
    assert h.client.get(h.detail).json()['check_errors'][0]['actual'] == ''
    assert h.client.put(h.edit, json=body(h, specs=needs)).status_code == 200
    count(h, 0)
    assert h.db.query(ModelSpec).filter_by(spec_name='掌静脉').one().spec_value == ''
