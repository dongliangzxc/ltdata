"""Monthly retention, out-of-order processing, per-link fallback and migration safety."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import IntegrityError
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models.schemas import ItemUrlMapping, RawDataRecord, CleanedDataRecord, MatchResult, Category
from app.services.url_mapping_importer import upsert_url_import_rows
from app.services.url_mapping_enablement import enabled_expression, is_mapping_enabled
from app.services import matcher
from tests.test_matcher_url_batches import _model, _job, enabled_cache
from tests.test_url_mapping_import_batches import confirm, row
from tests.test_url_mappings_api_permissions import client, seed_data
from tests.test_model_db_importer import tiny_excel
from tests.test_match_api import match_client


def version(db, model, month=None, item='123', platform='jd', **kw):
    r=ItemUrlMapping(platform=platform,item_id=item,model_id=model.id,brand_code=model.brand_code,
                     category_code=model.category_code, data_year=month//100 if month else None,
                     data_month=month%100 if month else None, **kw)
    db.add(r);db.flush();return r


def enabled(db, month):
    return {r.id for r in db.query(ItemUrlMapping).filter(enabled_expression(month))}


@pytest.mark.parametrize('months',[(202609,202606),(202606,202609),(202509,202609)])
def test_reimport_retains_distinct_months_and_same_month_manual_state(db,confirm,months):
    for month in months:
        r=confirm([row()],data_year=month//100,data_month=month%100)
        assert (r['inserted'],r['updated'])==(1,0)
    versions={r.data_period:r for r in db.query(ItemUrlMapping)}
    assert set(versions)==set(months)
    first=versions[months[0]];first.enablement_auto=0;first.is_enabled=0;db.commit()
    result=confirm([{**row(),'price':'201'}],data_year=months[1]//100,data_month=months[1]%100)
    assert (result['inserted'],result['updated'])==(0,1)
    db.expire_all();assert first.is_enabled==0 and first.enablement_auto==0
    assert float(versions[months[1]].price)==201


def test_undated_duplicate_is_unique_and_never_overwrites_dated(db,confirm):
    assert confirm([row()],data_year=2026,data_month=9)['inserted']==1
    assert confirm([row()])['inserted']==1
    assert confirm([row()])['updated']==1
    assert sorted(r.data_period for r in db.query(ItemUrlMapping))==[0,202609]
    db.add(ItemUrlMapping(platform='jd',item_id='100058161923'))
    with pytest.raises(IntegrityError):db.commit()
    db.rollback();assert db.query(ItemUrlMapping).count()==2


@pytest.mark.parametrize('single',[False,True])
@pytest.mark.parametrize('mapping_months,business_months',[((202609,202606),(202610,202607)),((202608,202605),(202609,202606))])
def test_process_september_then_june_selects_independent_prior_months(db,single,mapping_months,business_months):
    june=_model(db,code='JUNE9000');september=_model(db,code='SEPT9000')
    # Confirmed mapping months are June and September, business months July and October.
    version(db,september,mapping_months[0]);version(db,june,mapping_months[1]);db.commit()
    for business_month,expected in [(business_months[0],september.id),(business_months[1],june.id),(business_months[0],september.id)]:
        job,result_id=_job(db,item_url='https://item.jd.com/123.html')
        raw=db.get(RawDataRecord,db.get(MatchResult,result_id).raw_data_id);raw.month=business_month
        db.query(CleanedDataRecord).filter_by(raw_data_id=raw.id).update({'month':business_month});db.commit()
        if single:matcher.run_match_for_result(db,result_id)
        else:matcher.run_match(db,job)
        result=db.query(MatchResult).filter_by(clean_job_id=job).one()
        assert (result.match_status,result.model_id)==('url_matched',expected)
    assert db.query(ItemUrlMapping).count()==2


def test_per_link_fallback_and_disabled_previous_presence(db,enabled_cache):
    old=_model(db,code='OLD9000');new=_model(db,code='NEW9000')
    undated=version(db,old);other=version(db,old,item='other');db.commit()
    keys=[('jd','123'),('jd','other')]
    assert matcher._build_url_maps(db,{old.id,new.id},keys,202611)[0]=={('jd','123'):old.id,('jd','other'):old.id}
    dated=version(db,new,202610);db.commit()
    assert matcher._build_url_maps(db,{old.id,new.id},keys,202611)[0]=={('jd','123'):new.id,('jd','other'):old.id}
    assert not is_mapping_enabled(undated,202611) and is_mapping_enabled(other,202611)
    dated.enablement_auto=0;dated.is_enabled=0;db.commit()
    assert matcher._build_url_maps(db,{old.id,new.id},keys,202611)[0]=={('jd','other'):old.id}
    assert dated.id not in enabled(db,202611) and undated.id not in enabled(db,202611)
    db.delete(dated);db.commit()
    assert matcher._build_url_maps(db,{old.id,new.id},keys,202611)[0][('jd','123')]==old.id
    # A different platform and a different year are independent.
    version(db,new,202610,platform='tmall');version(db,new,202510);db.commit()
    assert matcher._build_url_maps(db,{old.id,new.id},keys,202611)[0][('jd','123')]==old.id


@pytest.mark.parametrize('month',[202611,202701])
def test_manual_exceptions_only_affect_the_selected_month_and_priority_is_stable(db,month):
    old=_model(db,code='OLD9000');new=_model(db,code='NEW9000')
    undated=version(db,old,enablement_auto=0);prior=202610 if month==202611 else 202612
    dated=version(db,new,prior);other=version(db,old,202609,enablement_auto=0);db.commit()
    assert matcher._build_url_maps(db,{old.id,new.id},[('jd','123')],month)[0]=={('jd','123'):new.id}
    dated.is_enabled=0;db.commit()
    assert matcher._build_url_maps(db,{old.id,new.id},[('jd','123')],month)[0]=={('jd','123'):old.id}
    undated.enablement_auto=1;db.commit()
    # Manual September is still explicitly available; undated automatic does not bypass prior disable.
    assert undated.id not in enabled(db,month) and other.id in enabled(db,month)


def test_list_count_bulk_delete_and_keyword_do_not_change_fallback_presence(client):
    with client.Session() as db:
        model,_=seed_data(db)
        db.query(ItemUrlMapping).update({'is_enabled':0,'enablement_auto':0})
        u=version(db,model,item='123');d=version(db,model,202610,item='123');o=version(db,model,item='456')
        ids=(u.id,d.id,o.id);db.commit()
    scope={'category_code':'TV','processing_month':202611}
    data=client.get('/api/url-mappings',params=scope).json()
    rows={r['id']:r for r in data['items']}
    assert not rows[ids[0]]['is_enabled'] and rows[ids[1]]['is_enabled'] and rows[ids[2]]['is_enabled']
    assert client.get('/api/url-mappings/category-count',params={**scope,'enabled':True}).json()['count']==2
    # A date filter can hide the prior row without turning its undated counterpart on.
    assert client.get('/api/url-mappings',params={**scope,'keyword':'123','enabled':True}).json()['total']==1
    r=client.post('/api/url-mappings/bulk-status',json={**scope,'include_ids':[ids[1]],'is_enabled':False})
    assert r.status_code==200
    assert client.get('/api/url-mappings',params={**scope,'keyword':'123','enabled':True}).json()['total']==0
    assert client.post('/api/url-mappings/bulk-delete',json={**scope,'include_ids':[ids[1]],'expected_count':1}).status_code==200
    assert client.get('/api/url-mappings',params={**scope,'keyword':'123','enabled':True}).json()['items'][0]['id']==ids[0]


def test_create_same_month_conflict_and_edit_collision_never_overwrite_other_month(client):
    with client.Session() as db:model,_=seed_data(db);model_id=model.id;db.commit()
    payload={'platform':'jd','item_id':'123','item_url':'https://item.jd.com/123.html','model_id':model_id,'data_year':2026,'data_month':9}
    september=client.post('/api/url-mappings',json=payload);assert september.status_code==200
    assert client.post('/api/url-mappings',json=payload).status_code==409
    june=client.post('/api/url-mappings',json={**payload,'data_month':6});assert june.status_code==200
    assert client.put('/api/url-mappings/'+str(june.json()['id']),json=payload).status_code==409
    with client.Session() as db:
        assert sorted(r.data_period for r in db.query(ItemUrlMapping).filter_by(item_id='123'))==[202606,202609]


@pytest.mark.parametrize('helper',['match','clean'])
def test_confirmation_backfill_creates_old_month_without_overwriting_new_month(db,helper):
    from app.api.match_api import _upsert_url_mapping_for_raw
    from app.api.clean import _upsert_url_mapping_from_match
    fn=_upsert_url_mapping_for_raw if helper=='match' else _upsert_url_mapping_from_match
    model=_model(db)
    raw=RawDataRecord(platform='jd',item_id='123',item_url='https://item.jd.com/123.html',month=202609)
    fn(db,raw,model);db.flush();sep=db.query(ItemUrlMapping).one();sep.enablement_auto=0;sep.is_enabled=0;db.commit()
    raw.month=202606;fn(db,raw,model);db.flush()
    assert (sep.data_period,sep.enablement_auto,sep.is_enabled)==(202609,0,0)
    june=db.query(ItemUrlMapping).filter_by(data_period=202606).one();assert june.enablement_auto==1
    fn(db,raw,model);db.flush();assert db.query(ItemUrlMapping).count()==2


def migration():
    p=Path(__file__).resolve().parents[1]/'alembic/versions/p92a1b2c3d4e5_mapping_month_versions.py'
    spec=importlib.util.spec_from_file_location('monthly_mapping_migration',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def test_migration_retains_original_rows_and_rejects_lossy_downgrade():
    engine=create_engine('sqlite:///:memory:')
    with engine.begin() as c:
        c.execute(text('CREATE TABLE item_url_mappings(id INTEGER PRIMARY KEY,platform VARCHAR(20) NOT NULL,item_id VARCHAR(100) NOT NULL,data_year SMALLINT,data_month SMALLINT,is_enabled SMALLINT,enablement_auto SMALLINT,CONSTRAINT uq_platform_item UNIQUE(platform,item_id))'))
        c.execute(text("INSERT INTO item_url_mappings VALUES(1,'jd','123',2026,9,0,0),(2,'jd','undated',NULL,NULL,1,1)"))
        m=migration();m.op=Operations(MigrationContext.configure(c));m.upgrade();m.upgrade()
        assert c.execute(text('SELECT id,data_period,is_enabled,enablement_auto FROM item_url_mappings ORDER BY id')).all()==[(1,202609,0,0),(2,0,1,1)]
        c.execute(text("INSERT INTO item_url_mappings VALUES(3,'jd','123',2026,6,1,1)"))
        with pytest.raises(RuntimeError,match='禁止降级'):m.downgrade()
        assert c.execute(text('SELECT COUNT(*) FROM item_url_mappings')).scalar()==3
        c.execute(text('DELETE FROM item_url_mappings WHERE id=3'));m.downgrade()
        assert 'data_period' not in {r['name'] for r in inspect(c).get_columns('item_url_mappings')}
        assert c.execute(text('SELECT COUNT(*) FROM item_url_mappings')).scalar()==2
        m.upgrade();assert c.execute(text('SELECT COUNT(*) FROM item_url_mappings')).scalar()==2


def test_batch_confirmation_uses_each_rows_month_and_preserves_other_versions(db):
    from tests.test_batch_review_confirm import _seed
    from app.services.batch_review_confirm import confirm_review_batches
    job,model_id,ids=_seed(db,2)
    rows=db.query(MatchResult).filter_by(clean_job_id=job).order_by(MatchResult.id).all()
    for row,month in zip(rows,[202609,202606]):
        raw=db.get(RawDataRecord,row.raw_data_id);raw.item_id='same';raw.item_url='https://item.jd.com/same.html';raw.month=month
    old=ItemUrlMapping(platform='jd',item_id='same',data_year=2026,data_month=9,enablement_auto=0,is_enabled=0)
    db.add(old);db.commit()
    ok,failures=confirm_review_batches(db,job,ids,model_id)
    assert ok==ids and not failures
    db.expire_all();versions={r.data_period:r for r in db.query(ItemUrlMapping)}
    assert set(versions)=={202609,202606}
    assert versions[202609].is_enabled==0 and versions[202609].enablement_auto==0
    assert versions[202606].model_id==model_id and versions[202606].enablement_auto==1


def test_monthless_model_database_import_does_not_overwrite_monthly_versions(db,tiny_excel):
    from app.services.model_db_importer import import_model_db
    db.add(Category(code='headphone',name='耳机'));db.commit()
    model=_model(db,code='DATED9000');dated=version(db,model,202609,item='12345');db.commit()
    import_model_db(tiny_excel,'headphone',db,dry_run=False);db.expire_all()
    assert dated.model_id==model.id and dated.data_period==202609
    assert db.query(ItemUrlMapping).filter_by(platform='jd',item_id='12345',data_period=0).count()==1
    import_model_db(tiny_excel,'headphone',db,dry_run=False)
    assert db.query(ItemUrlMapping).filter_by(item_id='12345').count()==2


def test_review_detail_uses_period_relevant_mapping_instead_of_first_inserted(db,match_client):
    model=_model(db);old=_model(db,code='OLDER9000')
    version(db,old,202605);expected=version(db,model,202608)
    job,match_id=_job(db,item_url='https://item.jd.com/123.html')
    raw=db.get(RawDataRecord,db.get(MatchResult,match_id).raw_data_id);raw.platform='jd';raw.item_id='123';raw.month=202609;db.commit()
    response=match_client.get('/api/match/items/'+str(match_id)+'/review-detail')
    assert response.status_code==200,response.text
    assert (response.json()['url_mapping']['id'],response.json()['url_mapping']['data_month'])==(expected.id,8)


@pytest.mark.parametrize('year,month',[(None,None),(2026,None),(None,6)])
def test_partial_or_missing_period_keys_do_not_allow_identical_duplicate_versions(db,year,month):
    db.add(ItemUrlMapping(platform='jd',item_id='partial',data_year=year,data_month=month));db.commit()
    db.add(ItemUrlMapping(platform='jd',item_id='partial',data_year=year,data_month=month))
    with pytest.raises(IntegrityError):db.commit()
    db.rollback();assert db.query(ItemUrlMapping).count()==1


def test_mysql_schema_and_upgrade_use_null_safe_period_uniqueness_without_rewriting_rows():
    from io import StringIO
    from sqlalchemy.schema import CreateTable
    from sqlalchemy.dialects import mysql
    ddl=str(CreateTable(ItemUrlMapping.__table__).compile(dialect=mysql.dialect()))
    assert 'GENERATED ALWAYS AS' in ddl and 'VIRTUAL' in ddl
    assert 'UNIQUE (platform, item_id, data_period)' in ddl
    stream=StringIO();m=migration();m.op=Operations(MigrationContext.configure(dialect_name='mysql',opts={'as_sql':True,'output_buffer':stream}))
    m.upgrade();sql=stream.getvalue()
    assert sql.index('ADD CONSTRAINT uq_platform_item_period')<sql.index('DROP INDEX uq_platform_item')
    assert 'UPDATE ' not in sql and 'DELETE ' not in sql and 'DROP TABLE' not in sql
