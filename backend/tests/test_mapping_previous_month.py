"""Default month rolling, manual exceptions, isolation and migration regression."""
import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app.models.schemas import ItemUrlMapping, MatchResult, RawDataRecord, CleanedDataRecord
from app.services import matcher
from app.services.url_mapping_enablement import previous_month, is_mapping_enabled
from tests.test_url_mappings_api_permissions import client, seed_data
from tests.test_url_mapping_import_batches import confirm
from tests.test_matcher_url_batches import _model, _job, enabled_cache


@pytest.mark.parametrize('month,expected', [(202611,202610),(202612,202611),(202701,202612),(202402,202401),(101,None)])
def test_previous_natural_month(month, expected):
    assert previous_month(month) == expected


def seed_months(db):
    tv, ac = seed_data(db)
    db.query(ItemUrlMapping).update({"is_enabled":0,"enablement_auto":0})
    for key, year, month in [('sep',2026,9),('oct',2026,10),('nov',2026,11),('dec',2026,12),('old',2025,10),('undated',None,None)]:
        db.add(ItemUrlMapping(platform='jd', item_id=key, model_id=tv.id, brand_code='SONY', category_code='TV',data_year=year,data_month=month,is_enabled=0 if month is None else 1,enablement_auto=0 if month is None else 1))
    db.commit()


def listing(client, month, **kw):
    response=client.get('/api/url-mappings',params={'category_code':'TV','processing_month':month,**kw})
    assert response.status_code==200, response.text
    return response.json()


@pytest.mark.parametrize('month,expected',[(202611,'oct'),(202612,'nov'),(202701,'dec')])
def test_list_count_filters_and_missing_dates_agree(client,month,expected):
    with client.Session() as db: seed_months(db)
    items=listing(client,month)['items']
    assert {x['item_id'] for x in items if x['is_enabled']}=={expected}
    assert listing(client,month,enabled=True)['total']==1
    assert listing(client,month,enabled=False)['total']==len(items)-1
    scope={'category_code':'TV','processing_month':month,'enabled':False}
    assert client.get('/api/url-mappings/category-count',params=scope).json()['count']==len(items)-1
    # Viewing another month is read-only; prior effective state is retained.
    listing(client,202701)
    assert listing(client,month,enabled=True)['items'][0]['item_id']==expected


def test_manual_enable_cannot_bypass_month_and_restore_auto(client):
    with client.Session() as db: seed_months(db)
    rows={r['item_id']:r for r in listing(client,202611)['items']}
    scope={'category_code':'TV','processing_month':202611,'include_ids':[rows['sep']['id']]}
    result=client.post('/api/url-mappings/bulk-status',json={**scope,'is_enabled':True})
    assert result.status_code==200 and result.json()['updated']==1
    assert {x['item_id'] for x in listing(client,202611,enabled=True)['items']}=={'oct'}
    assert {x['item_id'] for x in listing(client,202612,enabled=True)['items']}=={'nov'}
    assert client.post('/api/url-mappings/bulk-status',json={**scope,'is_enabled':True}).json()['updated']==0
    off={**scope,'include_ids':[rows['oct']['id']],'is_enabled':False}
    assert client.post('/api/url-mappings/bulk-status',json=off).json()['updated']==1
    assert {x['item_id'] for x in listing(client,202611,enabled=True)['items']}==set()
    assert client.post('/api/url-mappings/bulk-status',json={**scope,'is_enabled':None}).json()['updated']==1
    assert listing(client,202611,enabled=True)['total']==0
    assert client.post('/api/url-mappings/bulk-status',json={**off,'is_enabled':None}).json()['updated']==1
    assert listing(client,202611,enabled=True)['items'][0]['item_id']=='oct'


@pytest.mark.parametrize('month',[202600,202613,0,1000000])
def test_invalid_month_has_no_mutation(client,month):
    with client.Session() as db:
        seed_months(db)
        before=[(r.id,r.enablement_auto,r.is_enabled) for r in db.query(ItemUrlMapping).order_by(ItemUrlMapping.id)]
    assert client.get('/api/url-mappings',params={'processing_month':month}).status_code==422
    assert client.get('/api/url-mappings/category-count',params={'category_code':'TV','processing_month':month}).status_code==422
    assert client.post('/api/url-mappings/bulk-status',json={'category_code':'TV','processing_month':month,'is_enabled':True}).status_code==422
    with client.Session() as db: assert [(r.id,r.enablement_auto,r.is_enabled) for r in db.query(ItemUrlMapping).order_by(ItemUrlMapping.id)]==before


def test_permission_conflict_empty_selection_and_delete_scope(client):
    with client.Session() as db: seed_months(db)
    assert client.post('/api/url-mappings/bulk-status',json={'category_code':'AC','is_enabled':None}).status_code==403
    scope={'category_code':'TV','processing_month':202611,'enabled':True}
    assert client.post('/api/url-mappings/bulk-status',json={**scope,'expected_count':2,'is_enabled':False}).status_code==409
    assert client.post('/api/url-mappings/bulk-status',json={**scope,'include_ids':[],'is_enabled':None}).json()['updated']==0
    assert listing(client,202611,enabled=True)['total']==1
    assert client.post('/api/url-mappings/bulk-delete',json={**scope,'expected_count':1}).json()['deleted']==1
    assert listing(client,202611,enabled=True)['total']==0
    assert listing(client,202612,enabled=True)['items'][0]['item_id']=='nov'


@pytest.mark.parametrize('single',[False,True])
@pytest.mark.parametrize('raw_month,mapping_month,auto,enabled,hit',[
    (202611,202610,1,1,True),(202612,202610,1,1,False),(202701,202612,1,1,True),
    (202611,None,1,1,False),(202611,202609,0,1,False),(202611,202610,0,0,False),
])
def test_actual_month_applies_to_both_matching_paths(db,single,raw_month,mapping_month,auto,enabled,hit):
    model=_model(db)
    db.add(ItemUrlMapping(platform='jd',item_id='123',model_id=model.id,brand_code='SONY',
                          data_year=mapping_month//100 if mapping_month else None,
                          data_month=mapping_month%100 if mapping_month else None,
                          enablement_auto=auto,is_enabled=enabled))
    job_id,result_id=_job(db,item_url='https://item.jd.com/123.html')
    db.query(RawDataRecord).update({'month':raw_month})
    db.query(CleanedDataRecord).update({'month':raw_month})
    db.commit()
    if single: result=matcher.run_match_for_result(db,result_id,commit=False)
    else:
        matcher.run_match(db,job_id,commit=False)
        result=db.query(MatchResult).filter_by(clean_job_id=job_id).one()
    assert (result.match_status=='url_matched') is hit
    assert result.model_id==(model.id if hit else None)


def test_warm_cache_month_and_status_changes_are_live(db,enabled_cache):
    model=_model(db)
    mapping=ItemUrlMapping(platform='jd',item_id='123',model_id=model.id,data_year=2026,data_month=10)
    db.add(mapping); db.commit()
    keys=[('jd','123')]
    assert matcher._build_url_maps(db,{model.id},keys,202611)[0]
    assert not matcher._build_url_maps(db,{model.id},keys,202612)[0]
    mapping.data_month=11; db.commit()
    assert not matcher._build_url_maps(db,{model.id},keys,202611)[0]
    assert matcher._build_url_maps(db,{model.id},keys,202612)[0]
    mapping.enablement_auto=0; db.commit()
    assert not matcher._build_url_maps(db,{model.id},keys,202611)[0]


def test_migration_preserves_disabled_and_defaults_old_and_new_to_auto():
    path=Path(__file__).resolve().parents[1]/'alembic/versions/p91a1b2c3d4e5_mapping_previous_month.py'
    spec=importlib.util.spec_from_file_location('rolling_migration',path);migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    engine=create_engine('sqlite:///:memory:')
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE item_url_mappings (id INTEGER PRIMARY KEY, is_enabled SMALLINT NOT NULL DEFAULT 1)'))
        conn.execute(text('INSERT INTO item_url_mappings (is_enabled) VALUES (1),(0)'))
        migration.op=Operations(MigrationContext.configure(conn));migration.upgrade();migration.upgrade()
        conn.execute(text('INSERT INTO item_url_mappings DEFAULT VALUES'))
        assert conn.execute(text('SELECT is_enabled,enablement_auto FROM item_url_mappings ORDER BY id')).all()==[(1,1),(0,0),(1,1)]
        migration.downgrade()
        assert 'enablement_auto' not in {x['name'] for x in inspect(conn).get_columns('item_url_mappings')}
        assert conn.execute(text('SELECT count(*) FROM item_url_mappings')).scalar_one()==3


def test_multi_month_and_week_rows_with_same_url_are_isolated(db):
    model=_model(db)
    db.add(ItemUrlMapping(platform='jd',item_id='123',model_id=model.id,data_year=2026,data_month=10))
    job1,_=_job(db,item_url='https://item.jd.com/123.html')
    job2,_=_job(db,item_url='https://item.jd.com/123.html')
    raw=db.query(RawDataRecord).order_by(RawDataRecord.id).all()
    cleaned=db.query(CleanedDataRecord).order_by(CleanedDataRecord.id).all()
    for row,c,month,week in zip(raw,cleaned,[202611,202612],[0,202649]):
        row.month=c.month=month;row.week_of_month=c.week_of_month=week;c.clean_job_id=job1
    db.commit()
    matcher.run_match(db,job1,commit=False)
    result={r.raw_data_id:r for r in db.query(MatchResult).filter_by(clean_job_id=job1)}
    assert result[raw[0].id].match_status=='url_matched'
    assert result[raw[1].id].match_status=='pending'
    assert db.query(MatchResult).filter_by(clean_job_id=job2).one().match_status=='pending'


def test_import_duplicate_preserves_manual_and_new_mapping_is_auto(db,confirm):
    from tests.test_url_mapping_import_batches import row
    confirm([row()],data_year=2026,data_month=10)
    mapping=db.query(ItemUrlMapping).one()
    assert mapping.enablement_auto==1 and is_mapping_enabled(mapping,202611)
    assert not is_mapping_enabled(mapping,202612)
    mapping.enablement_auto=0;mapping.is_enabled=1;db.commit()
    confirm([row()],data_year=2026,data_month=9)
    db.expire_all();versions={r.data_month:r for r in db.query(ItemUrlMapping)}
    assert set(versions)=={9,10}
    assert versions[10].enablement_auto==0 and not is_mapping_enabled(versions[10],202612)
    assert versions[9].enablement_auto==1 and not is_mapping_enabled(versions[9],202612)


@pytest.mark.parametrize('helper', ['match','clean'])
def test_confirmation_records_business_month_and_preserves_manual_state(db, helper):
    from app.api.match_api import _upsert_url_mapping_for_raw
    from app.api.clean import _upsert_url_mapping_from_match
    func=_upsert_url_mapping_for_raw if helper=='match' else _upsert_url_mapping_from_match
    model=_model(db)
    raw=RawDataRecord(platform='jd',item_id='123',item_url='https://item.jd.com/123.html',month=202610)
    assert func(db,raw,model)
    db.flush();mapping=db.query(ItemUrlMapping).one()
    assert (mapping.data_year,mapping.data_month,mapping.enablement_auto)==(2026,10,1)
    assert is_mapping_enabled(mapping,202611)
    mapping.enablement_auto=0;mapping.is_enabled=0;raw.month=202611
    func(db,raw,model);db.flush()
    assert (mapping.data_year,mapping.data_month,mapping.enablement_auto,mapping.is_enabled)==(2026,10,0,0)
    latest=db.query(ItemUrlMapping).filter_by(data_month=11).one()
    assert (latest.enablement_auto,latest.is_enabled)==(1,1)


@pytest.mark.parametrize('single',[False,True])
def test_missing_business_month_does_not_guess_current_month(db,single):
    from app.services.url_mapping_enablement import previous_month, processing_month
    prior=previous_month(processing_month())
    model=_model(db)
    db.add(ItemUrlMapping(platform='jd',item_id='123',model_id=model.id,data_year=prior//100,data_month=prior%100))
    job,result_id=_job(db,item_url='https://item.jd.com/123.html')
    if single:result=matcher.run_match_for_result(db,result_id,commit=False)
    else:
        matcher.run_match(db,job,commit=False)
        result=db.query(MatchResult).filter_by(clean_job_id=job).one()
    assert result.match_status=='pending' and result.model_id is None
