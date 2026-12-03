"""Published reprocessing uses the real clean/match/republish pipeline."""
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import clean
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.analytics_db import AnalyticsBase, PublishedItem
from app.models.schemas import (Category, UploadFileRecord, RawDataRecord, CleanJobRecord,
    CleanJobItemRecord, CleanedDataRecord, MatchResult, PublishJob, ModelRecord,
    InterventionRule, FilteredItem, ItemExclusion)
from app.services import publisher
from tests.test_clean_api import DummyUser, _make_client


@pytest.fixture
def adb(monkeypatch):
    engine = create_engine('sqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    AnalyticsBase.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    monkeypatch.setattr(publisher, '_ensure_analytics_tables', lambda: None)
    monkeypatch.setattr('app.services.price_auditor.AnalyticsSession', sessionmaker(bind=engine))
    yield session
    session.close()
    engine.dispose()


def seed(db, *, published=True, week=0):
    db.add_all([Category(code='headphone', name='耳机'), Category(code='speaker', name='音箱')])
    upload = UploadFileRecord(filename='rerun.csv', status='done')
    model = ModelRecord(brand_code='B', model_code='MODEL', category_code='headphone')
    job = CleanJobRecord(file_ids=[], category_code='headphone', status='reviewing',
                         week_of_month=week, rules={'dedup': True}, row_in=4, row_out=4)
    db.add_all([upload, model, job]); db.flush()
    job.file_ids = [upload.id]
    rows=[]
    for i, status in enumerate(['confirmed', 'excluded', 'ignored', 'matched']):
        raw = RawDataRecord(file_id=upload.id, platform='jd', country_code='CN',
            month=202611, week_of_month=week, item_id=f'rerun-{i}', item_name=f'商品-{i}',
            item_url=f'https://example.invalid/rerun/{i}', brand_raw='B', sales_qty=5, price=100)
        db.add(raw); db.flush()
        db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=raw.id, category_code='headphone'))
        db.add(CleanedDataRecord(clean_job_id=job.id, raw_data_id=raw.id, platform='jd',
                                item_id=raw.item_id, item_name=raw.item_name))
        mr=MatchResult(clean_job_id=job.id, raw_data_id=raw.id,
            match_status=status, model_id=model.id if status in ('confirmed','matched') else None,
            matched_by='manual' if status!='matched' else 'auto',
            review_note=f'人工备注-{i}', reviewed_at=datetime(2026,12,3,1,2,3),
            prev_match_status='pending', prev_matched_by='auto')
        db.add(mr); db.flush(); rows.append(raw.id)
    if published:
        db.add(PublishJob(clean_job_id=job.id, status='done', published_count=2))
    db.commit()
    return job, rows


@pytest.mark.parametrize('published', [False, True])
@pytest.mark.parametrize('week', [0, 2])
def test_rerun_filters_and_preserves_manual_decisions_then_republishes(db, adb, published, week):
    job, rows=seed(db, published=published, week=week)
    publisher.run_publish(db, adb, job.id)
    before=[(r.match_result_id,r.item_id,r.week_of_month) for r in adb.query(PublishedItem)]
    db.add(InterventionRule(name='过滤新配件', category_code='headphone', action='filter',
                            conditions={'item_name_contains_any':['商品-3']}, priority=1));db.commit()
    response=_make_client(db).post(f'/api/clean/tasks/{job.id}/rerun-with-current-rules')
    assert response.status_code==200, response.text
    assert response.json()['filtered_count']==1
    assert response.json()['restored_review_count']==3
    actual={r.raw_data_id:r for r in db.query(MatchResult).filter_by(clean_job_id=job.id)}
    for raw_id,status in zip(rows[:3],['confirmed','excluded','ignored']):
        mr=actual[raw_id]
        assert mr.match_status==status
        assert mr.prev_match_status=='pending'
        assert mr.review_note==f'人工备注-{rows.index(raw_id)}'
    assert db.query(FilteredItem).filter_by(clean_job_id=job.id,raw_data_id=rows[3]).count()==1
    assert db.query(ItemExclusion).count()==0  # no new cross-task exclusions
    assert [(r.match_result_id,r.item_id,r.week_of_month) for r in adb.query(PublishedItem)]==before
    assert db.query(PublishJob).count()==int(published)
    assert publisher.run_publish(db,adb,job.id)['published_count']==1
    assert adb.query(PublishedItem).one().item_id=='rerun-0'
    assert adb.query(PublishedItem).one().week_of_month==week


@pytest.mark.parametrize('stage', ['run_clean','run_match','_finalize_rerun_metadata'])
def test_rerun_failure_rolls_back_old_results_and_can_retry(db,adb,monkeypatch,stage):
    job, rows=seed(db)
    publisher.run_publish(db,adb,job.id)
    before=[(r.id,r.raw_data_id,r.match_status,r.review_note) for r in db.query(MatchResult)]
    original=getattr(clean,stage)
    def fail(*args,**kwargs): raise RuntimeError('test failure')
    monkeypatch.setattr(clean,stage,fail)
    response=_make_client(db).post(f'/api/clean/tasks/{job.id}/rerun-with-current-rules')
    assert response.status_code==500
    assert [(r.id,r.raw_data_id,r.match_status,r.review_note) for r in db.query(MatchResult)]==before
    assert db.query(CleanedDataRecord).count()==4
    assert adb.query(PublishedItem).count()==2
    assert db.query(PublishJob).count()==1
    monkeypatch.setattr(clean,stage,original)
    retry=_make_client(db).post(f'/api/clean/tasks/{job.id}/rerun-with-current-rules')
    assert retry.status_code==200, retry.text


def test_published_rerun_category_denial_preserves_data(db):
    job,_=seed(db)
    before=[(r.id,r.match_status) for r in db.query(MatchResult)]
    response=_make_client(db,current_user=DummyUser(category_permissions=['speaker'])).post(
        f'/api/clean/tasks/{job.id}/rerun-with-current-rules')
    assert response.status_code==404
    assert [(r.id,r.match_status) for r in db.query(MatchResult)]==before


@pytest.mark.parametrize('status',['queued','cleaning','matching'])
def test_published_rerun_busy_job_denial_preserves_data(db,status):
    job,_=seed(db);job.status=status;db.commit()
    response=_make_client(db).post(f'/api/clean/tasks/{job.id}/rerun-with-current-rules')
    assert response.status_code==409
    assert db.query(MatchResult).count()==4


def test_rerun_uses_latest_rules_even_with_warm_process_cache(db,adb,monkeypatch):
    from app.services import rawdata_cache
    monkeypatch.setattr(rawdata_cache,'_enabled',True)
    rawdata_cache.invalidate_rawdata_cache()
    job,_=seed(db,published=False)
    client=_make_client(db)
    url=f'/api/clean/tasks/{job.id}/rerun-with-current-rules'
    try:
        assert client.post(url).json()['filtered_count']==0
        rule=InterventionRule(name='刚保存的新规则',category_code='headphone',action='filter',
            conditions={'item_name_contains_any':['商品-3']},priority=1)
        db.add(rule);db.commit()
        response=client.post(url)
        assert response.status_code==200,response.text
        assert response.json()['filtered_count']==1
        db.delete(rule);db.commit()
        response=client.post(url)
        assert response.status_code==200,response.text
        assert response.json()['filtered_count']==0
        assert db.query(MatchResult).filter_by(clean_job_id=job.id).count()==4
    finally:
        rawdata_cache.invalidate_rawdata_cache()


def test_published_rerun_all_filtered_keeps_snapshot_until_empty_republish(db,adb):
    job,_=seed(db)
    publisher.run_publish(db,adb,job.id)
    db.add(InterventionRule(name='全部归档',category_code='headphone',action='filter',
        conditions={'item_name_contains_any':['商品-']},priority=1));db.commit()
    response=_make_client(db).post(f'/api/clean/tasks/{job.id}/rerun-with-current-rules')
    assert response.status_code==200,response.text
    assert response.json()['row_out']==0
    assert response.json()['filtered_count']==4
    assert db.query(MatchResult).filter_by(clean_job_id=job.id).count()==0
    assert adb.query(PublishedItem).count()==2
    assert db.query(PublishJob).count()==1
    assert publisher.run_publish(db,adb,job.id)['published_count']==0
    assert adb.query(PublishedItem).count()==0
