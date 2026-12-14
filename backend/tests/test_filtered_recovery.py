"""Recovery must leave a visible review result, atomically and within its task."""
from types import SimpleNamespace
from datetime import datetime
import pytest
from app.models.schemas import (
    Category, UploadFileRecord, RawDataRecord, CleanJobRecord, CleanedDataRecord,
    FilteredItem, ModelRecord, MatchRule, MatchResult, MatchResultAttr,
    MatchResultExtraValue, CleanTaskRun, BrandAlias, PublishJob,
)
from app.api import rules_api
from app.core.auth_deps import get_current_user
from tests.test_intervention_rules_api import _make_client


@pytest.fixture
def recovery(db, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.models.analytics_db import AnalyticsBase
    analytics_engine = create_engine('sqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    AnalyticsBase.metadata.create_all(analytics_engine)
    monkeypatch.setattr('app.services.price_auditor.AnalyticsSession', sessionmaker(bind=analytics_engine))
    db.add_all([Category(code='camera', name='摄像头'), Category(code='tablet', name='平板')])
    upload = UploadFileRecord(filename='recovery.csv', platform='jd')
    db.add(upload); db.flush()
    jobs = [CleanJobRecord(file_ids=[upload.id], category_code=cat, status='reviewing',
                          row_in=5, row_out=0, row_filtered=5, row_duplicated=0)
            for cat in ['camera', 'tablet']]
    db.add_all(jobs); db.flush()
    model = ModelRecord(brand_code='QA', brand_name='QA', model_code='R100', category_code='camera', status='active')
    db.add(model); db.flush()
    db.add(MatchRule(keyword='RESTORE-MATCH', model_id=model.id, match_type='contains', priority=1, is_active=1))
    db.add(BrandAlias(alias_name='old-brand', brand_code='QA'))
    items = []
    for i in range(6):
        raw = RawDataRecord(file_id=upload.id, platform='jd', month=202612,
            week='2026-W50', week_of_month=2, country_code='CN', category_lv0='数码',
            item_id=f'recovery-{i}', item_name='RESTORE-MATCH' if i%2==0 else '未知商品',
            brand_raw='old-brand' if i%2==0 else None, sales_qty=0 if i==3 else None if i==4 else 10,
            sales_amount=None if i==4 else 201, price=None if i==4 else 20)
        db.add(raw); db.flush()
        fi=FilteredItem(clean_job_id=jobs[1 if i==5 else 0].id, raw_data_id=raw.id,
                        matched_keyword='原规则', matched_reason='原过滤原因')
        db.add(fi); db.flush(); items.append(fi)
    db.commit()
    return _make_client(db), jobs, items, model


def test_single_recovery_matches_updates_counts_and_keeps_period(recovery, db):
    client, jobs, items, model = recovery
    fi = items[0]
    assert client.post(f'/api/rules/filtered-items/{fi.id}/recover').json() == {'recovered': 1}
    mr = db.query(MatchResult).filter_by(clean_job_id=jobs[0].id, raw_data_id=fi.raw_data_id).one()
    assert mr.model_id == model.id and mr.match_status == 'matched'
    clean = db.query(CleanedDataRecord).filter_by(clean_job_id=jobs[0].id, raw_data_id=fi.raw_data_id).one()
    assert (clean.week, clean.week_of_month, clean.category_lv0, clean.brand_std) == ('2026-W50', 2, '数码', 'QA')
    assert float(clean.calc_price) == 20.1
    assert clean.corrected_sales_qty == 10 and float(clean.corrected_sales_amount) == 201
    assert (jobs[0].row_out, jobs[0].row_filtered, jobs[0].row_in) == (1, 4, 5)
    assert (fi.matched_keyword, fi.matched_reason) == ('原规则', '原过滤原因')
    assert client.post(f'/api/rules/filtered-items/{fi.id}/recover').status_code == 404
    assert db.query(PublishJob).count() == 0


@pytest.mark.parametrize('index', [1, 3, 4])
def test_unknown_zero_and_missing_values_still_have_review_result(recovery, db, index):
    client, jobs, items, model = recovery
    fi = items[index]
    assert client.post(f'/api/rules/filtered-items/{fi.id}/recover').status_code == 200
    mr=db.query(MatchResult).filter_by(clean_job_id=jobs[0].id, raw_data_id=fi.raw_data_id).one()
    assert mr.match_status in {'pending', 'matched', 'disputed', 'attrs_pending'}
    clean=db.query(CleanedDataRecord).filter_by(clean_job_id=jobs[0].id, raw_data_id=fi.raw_data_id).one()
    raw=db.get(RawDataRecord, fi.raw_data_id)
    assert (clean.sales_qty, clean.price, clean.corrected_sales_qty) == (raw.sales_qty, raw.price, raw.sales_qty)
    if not raw.sales_qty: assert clean.calc_price is None


def test_existing_manual_result_and_other_task_are_untouched(recovery, db):
    client, jobs, items, model = recovery
    fi=items[0]
    clean=CleanedDataRecord(clean_job_id=jobs[0].id, raw_data_id=fi.raw_data_id, corrected_sales_qty=123)
    db.add(clean)
    saved=[]
    for job, raw_id, status in [(jobs[0], fi.raw_data_id, 'confirmed'), (jobs[0], items[1].raw_data_id, 'ignored'), (jobs[1], fi.raw_data_id, 'excluded')]:
        mr=MatchResult(clean_job_id=job.id,raw_data_id=raw_id,match_status=status,model_id=model.id,matched_by='manual',review_note='retain')
        db.add(mr); db.flush()
        db.add_all([MatchResultAttr(match_result_id=mr.id,attr_name='人工属性',attr_value='保留'),MatchResultExtraValue(match_result_id=mr.id,field_key='flag',field_value='保留',source='manual')])
        saved.append((mr.id, job.id, raw_id, status))
    db.commit()
    assert client.post(f'/api/rules/filtered-items/{fi.id}/recover').status_code == 200
    assert db.query(CleanedDataRecord).filter_by(clean_job_id=jobs[0].id,raw_data_id=fi.raw_data_id).count()==1
    assert clean.corrected_sales_qty==123
    for mid,jid,rid,status in saved:
        db.refresh(db.get(MatchResult,mid));mr=db.get(MatchResult,mid)
        assert (mr.clean_job_id,mr.raw_data_id,mr.match_status,mr.review_note)==(jid,rid,status,'retain')
    assert db.query(MatchResultAttr).count()==3 and db.query(MatchResultExtraValue).count()==3


def test_batch_duplicate_archive_and_existing_clean_gap_are_reused(recovery, db):
    client,jobs,items,model=recovery
    db.add(CleanedDataRecord(clean_job_id=jobs[0].id,raw_data_id=items[0].raw_data_id,corrected_sales_qty=22))
    duplicate=FilteredItem(clean_job_id=jobs[0].id,raw_data_id=items[0].raw_data_id)
    db.add(duplicate);db.commit()
    res=client.post('/api/rules/filtered-items/recover-batch',json={'ids':[items[0].id,items[0].id,duplicate.id,items[1].id,999999]})
    assert res.json()=={'recovered':3}
    assert db.query(CleanedDataRecord).count()==2 and db.query(MatchResult).count()==2
    assert client.post('/api/rules/filtered-items/recover-batch',json={'ids':[]}).json()=={'recovered':0}
    assert client.post('/api/rules/filtered-items/recover-batch',json={'ids':[items[0].id]}).json()=={'recovered':0}


@pytest.mark.parametrize('batch', [False,True])
def test_match_failure_rolls_back_entire_recovery(recovery,db,monkeypatch,batch):
    client,jobs,items,model=recovery
    def fail(*args,**kwargs):
        raise RuntimeError('injected matching failure')
    monkeypatch.setattr(rules_api,'run_match',fail)
    with pytest.raises(RuntimeError,match='injected'):
        if batch:client.post('/api/rules/filtered-items/recover-batch',json={'ids':[items[0].id,items[5].id]})
        else:client.post(f'/api/rules/filtered-items/{items[0].id}/recover')
    db.expire_all()
    assert all(db.get(FilteredItem,x.id).is_recovered==0 for x in items)
    assert db.query(CleanedDataRecord).count()==0 and db.query(MatchResult).count()==0
    assert jobs[0].row_out==0


@pytest.mark.parametrize('state', ['queued','cleaning','matching','failed','running'])
def test_busy_or_failed_task_rejects_restore(recovery,db,state):
    client,jobs,items,model=recovery
    if state=='running':db.add(CleanTaskRun(clean_job_id=jobs[0].id,state='running'))
    else:jobs[0].status=state
    db.commit()
    assert client.post(f'/api/rules/filtered-items/{items[0].id}/recover').status_code==409
    assert db.get(FilteredItem,items[0].id).is_recovered==0
    assert db.query(CleanedDataRecord).count()==0


def test_permissions_limit_batch_and_reject_single(recovery,db):
    client,jobs,items,model=recovery
    user=SimpleNamespace(is_admin=0,category_permissions=['camera'],permissions=['processing_workbench'])
    client.app.dependency_overrides[get_current_user]=lambda:user
    assert client.post(f'/api/rules/filtered-items/{items[5].id}/recover').status_code==404
    assert client.post('/api/rules/filtered-items/recover-batch',json={'ids':[items[0].id,items[5].id]}).json()=={'recovered':1}
    assert db.get(FilteredItem,items[5].id).is_recovered==0
    user.permissions=[]
    assert client.post(f'/api/rules/filtered-items/{items[1].id}/recover').status_code==403
    assert client.post('/api/rules/filtered-items/recover-batch',json={'ids':[items[1].id]}).status_code==403


@pytest.mark.parametrize('missing', ['raw','job'])
def test_broken_legacy_archive_cannot_disappear(recovery,db,missing):
    client,jobs,items,model=recovery
    fi=items[0]
    if missing=='raw':fi.raw_data_id=999999
    else:fi.clean_job_id=None
    db.commit()
    assert client.post(f'/api/rules/filtered-items/{fi.id}/recover').status_code==404
    assert db.get(FilteredItem,fi.id).is_recovered==0


def test_second_task_failure_rolls_back_first_task_matched_outputs(recovery,db,monkeypatch):
    client,jobs,items,model=recovery
    original=rules_api.run_match
    calls=[]
    def fail_second(*args,**kwargs):
        calls.append(args[1])
        if len(calls)==2:raise RuntimeError('second task failed')
        return original(*args,**kwargs)
    monkeypatch.setattr(rules_api,'run_match',fail_second)
    with pytest.raises(RuntimeError,match='second task'):
        client.post('/api/rules/filtered-items/recover-batch',json={'ids':[items[0].id,items[5].id]})
    assert calls==[jobs[0].id,jobs[1].id]
    assert db.query(CleanedDataRecord).count()==0 and db.query(MatchResult).count()==0
    assert db.get(FilteredItem,items[0].id).is_recovered==0
    assert jobs[0].row_out==0 and jobs[0].row_filtered==5


def test_attribute_stage_failure_does_not_leave_partial_result(recovery,db,monkeypatch):
    client,jobs,items,model=recovery
    def fail(*args,**kwargs):raise RuntimeError('attribute matching failed')
    monkeypatch.setattr('app.services.matcher.run_attribute_matching',fail)
    with pytest.raises(RuntimeError,match='attribute matching'):
        client.post(f'/api/rules/filtered-items/{items[0].id}/recover')
    assert db.query(CleanedDataRecord).count()==0 and db.query(MatchResult).count()==0
    assert db.get(FilteredItem,items[0].id).is_recovered==0
