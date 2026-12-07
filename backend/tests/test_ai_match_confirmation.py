"""Model decisions, optimistic concurrency, permission and publish/export regression."""
import json
from types import SimpleNamespace
from io import BytesIO

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import match_api
from app.api.ai_match_api import router
from app.api.model_review_api import router as review_router
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.analytics_db import AnalyticsBase, PublishedItem
from app.models.schemas import (User, Category, BrandRecord, ModelRecord, ModelSpec, ModelAlias, MetadataSpec,
    RawDataRecord, UploadFileRecord, CleanJobRecord, MatchResult, MatchResultCandidate, ItemUrlMapping, MatchResultAttr,
    CleanTaskRun)
from app.services import ai_match_confirmation as service, llm_service
from app.services.publisher import run_publish
from app.services.exporter import export_match_job


@pytest.fixture
def h(db, monkeypatch, tmp_path):
    app = FastAPI()
    for r in [router, match_api.router, review_router]: app.include_router(r)
    user=User(username='ai_admin',hashed_password='unused',is_admin=1,is_active=1,permissions=[],category_permissions=[])
    db.add_all([user,Category(code='tablet',name='平板'),Category(code='projector',name='投影'),BrandRecord(brand_code='B',brand_name='验收品牌',status='active')])
    upload=UploadFileRecord(filename='ai.xlsx',status='done',platform='jd');db.add(upload);db.flush()
    job=CleanJobRecord(category_code='tablet',status='reviewing',file_ids=[upload.id],row_in=1,row_out=1)
    other=CleanJobRecord(category_code='projector',status='reviewing',file_ids=[upload.id])
    m1=ModelRecord(brand_code='B',category_code='tablet',model_code='K20 Pro 8+256',model_name='K20 Pro',status='active')
    m2=ModelRecord(brand_code='B',category_code='tablet',model_code='K20 8+128',model_name='K20',status='active')
    db.add_all([job,other,m1,m2]);db.flush()
    raw=RawDataRecord(file_id=upload.id,platform='jd',item_id='AI-1',item_name='验收品牌 K20 Pro 8+256 平板',brand_raw='验收品牌',month=202611,sales_qty=7,sales_amount=700,price=100,item_url='https://example.invalid/item/1')
    db.add(raw);db.flush()
    mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,match_status='pending',brand_identified=1)
    db.add(mr);db.flush()
    db.add_all([MatchResultCandidate(match_result_id=mr.id,model_id=m1.id,rank=1,score=95,match_source='s1'),MatchResultCandidate(match_result_id=mr.id,model_id=m2.id,rank=2,score=80,match_source='s1')]);db.commit()
    app.dependency_overrides[get_current_user]=lambda: user
    def database():
        try:yield db
        finally:db.rollback()
    app.dependency_overrides[get_db]=database
    monkeypatch.setattr(match_api,'audit_price',lambda *a,**kw:None)
    monkeypatch.setattr(llm_service.settings,'EXPORT_DIR',str(tmp_path))
    calls=[]
    decision={'decision':'confirm','model_id':m1.id,'confidence':0.99,'evidence':'K20 Pro 8+256','reason':'标题与候选型号及容量完全一致'}
    def call(messages,**kwargs):
        calls.append(messages)
        return llm_service.ChatResult(llm_service.MODEL,json.dumps(decision,ensure_ascii=False),{})
    monkeypatch.setattr(llm_service,'chat',call)
    return SimpleNamespace(db=db,client=TestClient(app),user=user,job=job.id,other=other.id,m1=m1.id,m2=m2.id,mr=mr.id,raw=raw.id,decision=decision,calls=calls,url=f'/api/match/ai/confirm/{mr.id}',provider=call)


def test_confirm_only_current_candidate_with_no_global_side_effect(h):
    r=h.client.post(h.url);assert r.status_code==200,r.text
    assert r.json()['outcome']=='ai_confirmed'
    mr=h.db.get(MatchResult,h.mr)
    assert (mr.match_status,mr.matched_by,mr.match_source,mr.model_id)==('ai_confirmed','llm','llm',h.m1)
    assert mr.prev_match_status=='pending' and mr.review_note and mr.reviewed_at
    assert h.db.query(ItemUrlMapping).count()==0
    sent=json.loads(h.calls[0][1]['content'])
    assert list(sent['product'])==['title','brand']
    assert not any(x in json.dumps(sent) for x in ['example.invalid','AI-1','sales_qty'])
    summary=h.client.get(f'/api/match/{h.job}/summary').json()
    assert summary['ai_confirmed']==1 and summary['confirmed']==0
    assert h.client.get(f'/api/match/{h.job}/pending',params={'status':'ai_confirmed'}).json()['total']==1
    reviewed=h.client.get('/api/match/reviewed',params={'tab':'ai_confirmed'}).json()
    assert reviewed['total']==1 and reviewed['counts']['confirmed']==0
    groups=h.client.get(f'/api/match/{h.job}/model-review',params={'status':'ai_confirmed'}).json()
    assert groups['items'][0]['status']=='ai_confirmed'


def test_repeat_is_not_billed_or_applied_twice(h):
    assert h.client.post(h.url).status_code==200
    assert h.client.post(h.url).status_code==409
    assert len(h.calls)==1


@pytest.mark.parametrize('change', ['manual','raw','candidate','spec','disabled','moved','queued','user_disabled','permission','category_permission','model_archived'])
def test_stale_response_never_overwrites_current_data(h,monkeypatch,change):
    h.user.is_admin=0;h.user.permissions=['processing_workbench'];h.user.category_permissions=['tablet'];h.db.commit()
    def racing(messages,**kw):
        row=h.db.get(MatchResult,h.mr)
        if change=='manual':row.match_status='confirmed';row.matched_by='manual';row.model_id=h.m2
        elif change=='raw':h.db.get(RawDataRecord,h.raw).item_name='已修改标题'
        elif change=='candidate':h.db.query(MatchResultCandidate).filter_by(model_id=h.m1).delete()
        elif change=='spec':h.db.add(ModelSpec(model_id=h.m1,spec_name='尺寸',spec_value='12'))
        elif change=='disabled':row.is_disabled=1
        elif change=='moved':row.clean_job_id=h.other
        elif change=='queued':h.db.add(CleanTaskRun(clean_job_id=h.job,state='queued',mode='full'))
        elif change=='user_disabled':h.user.is_active=0
        elif change=='permission':h.user.permissions=[]
        elif change=='category_permission':h.user.category_permissions=['projector']
        elif change=='model_archived':h.db.get(ModelRecord,h.m1).status='inactive'
        h.db.commit()
        return h.provider(messages,**kw)
    monkeypatch.setattr(llm_service,'chat',racing)
    r=h.client.post(h.url)
    assert r.status_code in (401,403,404,409),r.text
    row=h.db.get(MatchResult,h.mr)
    assert row.match_status!='ai_confirmed' and h.db.query(ItemUrlMapping).count()==0
    if change=='manual':assert row.model_id==h.m2 and row.matched_by=='manual'


@pytest.mark.parametrize('change,status',[('confirmed',409),('excluded',409),('ignored',409),('disabled',409),('missing_candidate',422),('other_category',422),('inactive',422),('placeholder',422),('no_title',422),('no_permission',403),('category_permission',404),('queued',409)])
def test_initial_invalid_conditions_do_not_call_model(h,change,status):
    row=h.db.get(MatchResult,h.mr)
    if change in ['confirmed','excluded','ignored']:row.match_status=change
    elif change=='disabled':row.is_disabled=1
    elif change=='missing_candidate':h.db.query(MatchResultCandidate).delete()
    elif change=='other_category':
        for m in h.db.query(ModelRecord):m.category_code='projector'
    elif change=='inactive':
        for m in h.db.query(ModelRecord):m.status='inactive'
    elif change=='placeholder':
        for m in h.db.query(ModelRecord):m.model_code='待补型号-X'
    elif change=='no_title':h.db.get(RawDataRecord,h.raw).item_name=' '
    elif change=='no_permission':h.user.is_admin=0;h.user.permissions=[]
    elif change=='category_permission':h.user.is_admin=0;h.user.permissions=['processing_workbench'];h.user.category_permissions=['projector']
    elif change=='queued':h.db.add(CleanTaskRun(clean_job_id=h.job,state='queued',mode='full'))
    h.db.commit()
    r=h.client.post(h.url);assert r.status_code==status,r.text;assert not h.calls


@pytest.mark.parametrize('update,expected',[({'decision':'uncertain','model_id':None,'confidence':0.4,'evidence':''},200),({'confidence':0.94},200),({'model_id':99999},502),({'model_id':True},502),({'evidence':'不存在的证据'},502),({'confidence':1.1},502),({'tool':'execute'},502),({'decision':'uncertain'},502)])
def test_uncertain_and_malformed_decisions_never_confirm(h,update,expected):
    h.decision.update(update);r=h.client.post(h.url);assert r.status_code==expected,r.text
    assert h.db.get(MatchResult,h.mr).match_status=='pending'
    assert h.db.get(MatchResult,h.mr).model_id is None


@pytest.mark.parametrize('code,status',[('timeout',504),('rate_limited',429),('quota_exhausted',503),('invalid_response',502),('not_configured',503),('disabled',503)])
def test_provider_failure_is_atomic(h,monkeypatch,code,status):
    def fail(*a,**kw):raise llm_service.LLMError(code,'安全错误提示',status)
    monkeypatch.setattr(llm_service,'chat',fail)
    r=h.client.post(h.url);assert r.status_code==status
    assert h.db.get(MatchResult,h.mr).match_status=='pending'


def test_missing_attributes_keeps_release_blocked(h):
    h.db.add(MetadataSpec(category_code='tablet',spec_name='尺寸',spec_type='数值型',required=1));h.db.commit()
    r=h.client.post(h.url);assert r.json()['outcome']=='attrs_pending'
    assert h.db.query(ItemUrlMapping).count()==0
    assert h.db.get(MatchResult,h.mr).matched_by=='llm'


def test_hook_failure_rolls_back_everything(h,monkeypatch):
    def fail(*a,**kw):raise RuntimeError('hook failed')
    monkeypatch.setattr(match_api,'_run_post_confirm_hooks',fail)
    with pytest.raises(RuntimeError):h.client.post(h.url)
    row=h.db.get(MatchResult,h.mr)
    assert row.match_status=='pending' and row.prev_match_status is None and row.model_id is None


def test_revert_and_manual_override(h):
    assert h.client.post(h.url).status_code==200
    r=h.client.post(f'/api/match/items/{h.mr}/revert');assert r.status_code==200,r.text
    assert h.db.get(MatchResult,h.mr).match_status=='pending'
    assert h.db.get(MatchResult,h.mr).model_id is None
    assert h.client.post(h.url).status_code==200
    r=h.client.put(f'/api/match/confirm/{h.mr}',json={'model_id':h.m2});assert r.status_code==200,r.text
    assert h.db.get(MatchResult,h.mr).match_status=='confirmed'
    assert h.db.get(MatchResult,h.mr).matched_by=='manual'


def test_publish_and_export_with_existing_flows(h,monkeypatch):
    assert h.client.post(h.url).status_code==200
    analytics=create_engine('sqlite://',poolclass=StaticPool)
    AnalyticsBase.metadata.create_all(analytics)
    from app.services import publisher
    monkeypatch.setattr(publisher,'analytics_engine',analytics)
    with sessionmaker(bind=analytics)() as target:
        result=run_publish(h.db,target,h.job)
        assert result['published_count']==1
        item=target.query(PublishedItem).one()
        assert item.model_code=='K20 Pro 8+256' and item.sales_qty==7
        assert run_publish(h.db,target,h.job)['published_count']==1
        assert target.query(PublishedItem).count()==1
    files=export_match_job(h.db,h.job)
    assert files
    from pathlib import Path
    paths=list(Path(llm_service.settings.EXPORT_DIR).glob('*.xlsx'));assert paths
    wb=load_workbook(paths[0],read_only=True,data_only=True)
    assert any('K20 Pro 8+256' in str(cell) for sheet in wb for row in sheet.values for cell in row)
    assert h.db.query(ItemUrlMapping).count()==0


def test_reclean_snapshot_preserves_ai_origin_without_global_mapping(h):
    from app.api.clean import _manual_review_snapshot,_restore_manual_reviews
    assert h.client.post(h.url).status_code==200
    saved=_manual_review_snapshot(h.db,h.job)
    row=h.db.get(MatchResult,h.mr);row.match_status='pending';row.model_id=None;row.matched_by='auto';h.db.commit()
    count,_,ids=_restore_manual_reviews(h.db,h.job,saved);h.db.commit()
    assert count==1 and ids==[h.mr]
    row=h.db.get(MatchResult,h.mr)
    assert row.match_status=='ai_confirmed' and row.matched_by=='llm'
    assert h.db.query(ItemUrlMapping).count()==0


@pytest.mark.parametrize('count,expected',[(20,200),(21,422)])
def test_candidate_limit_boundaries(h,count,expected):
    for i in range(count-2):
        model=ModelRecord(brand_code='B',category_code='tablet',model_code=f'boundary-{i}',status='active')
        h.db.add(model);h.db.flush();h.db.add(MatchResultCandidate(match_result_id=h.mr,model_id=model.id,rank=i+3,score=10,match_source='s1'))
    h.db.commit()
    assert h.client.post(h.url).status_code==expected
    assert len(h.calls)==(1 if expected==200 else 0)


def test_oversized_prompt_is_rejected_without_silent_truncation(h):
    h.db.get(RawDataRecord,h.raw).item_name='x'*28001;h.db.commit()
    assert h.client.post(h.url).status_code==422
    assert not h.calls and h.db.get(MatchResult,h.mr).match_status=='pending'


def test_non_json_response_is_not_a_confirmation(h,monkeypatch):
    monkeypatch.setattr(llm_service,'chat',lambda *a,**k:llm_service.ChatResult(llm_service.MODEL,'I choose the first model',{}))
    assert h.client.post(h.url).status_code==502
    assert h.db.get(MatchResult,h.mr).match_status=='pending'


def test_model_group_and_its_export_respect_category_visibility(h):
    assert h.client.post(h.url).status_code==200
    h.user.is_admin=0;h.user.permissions=['processing_workbench'];h.user.category_permissions=['projector'];h.db.commit()
    response=h.client.get('/api/match/reviewed',params={'tab':'ai_confirmed','clean_job_id':h.job})
    assert response.status_code==200 and response.json()['total']==0
    assert h.client.get('/api/match/reviewed/export',params={'tab':'ai_confirmed','clean_job_id':h.job}).status_code==400
    assert h.client.post(f'/api/match/items/{h.mr}/revert').status_code==404
    assert h.db.get(MatchResult,h.mr).match_status=='ai_confirmed'
    h.user.category_permissions=['tablet'];h.db.commit()
    assert h.client.get('/api/match/reviewed',params={'tab':'ai_confirmed'}).json()['total']==1
    exported=h.client.get('/api/match/reviewed/export',params={'tab':'ai_confirmed'})
    assert exported.status_code==200
    assert b'PK'==exported.content[:2]
