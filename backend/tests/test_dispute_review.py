"""Dispute entry preserves a supplemented model; state, boundary and permission regression."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.match_api import router
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.schemas import (Category, CleanJobRecord, UploadFileRecord, RawDataRecord,
                               ModelRecord, MatchResult, MatchResultAttr, ItemUrlMapping, MetadataSpec)


@pytest.fixture()
def dispute(db):
    app = FastAPI(); app.include_router(router)
    user = SimpleNamespace(is_admin=1, permissions=['processing_workbench'], category_permissions=[])
    def database():
        try: yield db
        finally: db.rollback()
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: user
    upload = UploadFileRecord(filename='dispute.csv', status='done')
    db.add_all([upload, Category(code='camera', name='监控摄像头'), Category(code='tablet', name='平板')]); db.flush()
    job = CleanJobRecord(category_code='camera', status='reviewing', file_ids=[upload.id])
    model = ModelRecord(category_code='camera', brand_code='B', model_code='C1', status='active')
    db.add_all([job, model]); db.flush()
    raw = RawDataRecord(file_id=upload.id, item_id='D1', platform='jd', item_name='争议商品', item_url='https://item.jd.com/D1.html')
    db.add(raw); db.flush()
    row = MatchResult(clean_job_id=job.id, raw_data_id=raw.id, model_id=model.id, match_status='confirmed', matched_by='manual', match_source='manual')
    db.add(row); db.flush()
    db.add(MatchResultAttr(match_result_id=row.id, attr_name='原有属性', attr_value='保留'))
    db.commit()
    return SimpleNamespace(db=db, client=TestClient(app), user=user, row=row, model=model, job=job, raw=raw,
                           url=f'/api/match/confirm/{row.id}')


@pytest.mark.parametrize('status', ['pending','text_only','matched','url_matched','confirmed','ai_confirmed','model_pending','attrs_pending'])
def test_dispute_preserves_model_attrs_and_revert_snapshot(dispute, status):
    h=dispute; h.row.match_status=status; h.db.commit()
    r=h.client.put(h.url,json={'disputed':True,'reason':'  标题与配置冲突\n需要核实  '})
    assert r.status_code==200,r.text
    assert r.json()['match_status']=='disputed' and r.json()['model_id']==h.model.id
    h.db.refresh(h.row)
    assert h.row.dispute_reason=='标题与配置冲突\n需要核实'
    assert h.row.prev_match_status==status and h.row.prev_model_id==h.model.id
    assert h.db.query(MatchResultAttr).one().attr_value=='保留'
    assert h.db.query(ItemUrlMapping).count()==0
    summary=h.client.get(f'/api/match/{h.job.id}/summary').json()
    assert summary['disputed']==1
    queue=h.client.get(f'/api/match/{h.job.id}/pending',params={'status':'disputed'}).json()
    assert queue['total']==1 and queue['items'][0]['dispute_reason']==h.row.dispute_reason
    assert h.client.post(f'/api/match/items/{h.row.id}/revert').status_code==200
    h.db.refresh(h.row)
    assert h.row.match_status==status and h.row.model_id==h.model.id and h.row.dispute_reason is None


@pytest.mark.parametrize('reason', ['争'*501, 1, [], {}])
def test_invalid_reason_is_rejected_without_mutation(dispute, reason):
    h=dispute
    r=h.client.put(h.url,json={'disputed':True,'reason':reason})
    assert r.status_code==400,r.text
    h.db.refresh(h.row)
    assert h.row.match_status=='confirmed' and h.row.dispute_reason is None
    assert h.row.prev_match_status is None


def test_boundary_legacy_empty_model_and_resolution(dispute):
    h=dispute; h.row.model_id=None; h.row.match_status='pending'; h.db.commit()
    r=h.client.put(h.url,json={'disputed':True,'reason':'争'*500})
    assert r.status_code==200 and r.json()['model_id'] is None
    assert h.client.put(h.url,json={'model_id':h.model.id}).json()['match_status']=='confirmed'
    h.db.refresh(h.row); assert h.row.dispute_reason is None
    mapping=h.db.query(ItemUrlMapping).one(); assert mapping.model_id==h.model.id
    assert h.client.put(h.url,json={'disputed':True,'reason':'再核实'}).status_code==200
    assert h.db.query(ItemUrlMapping).one().id==mapping.id
    assert h.client.put(h.url,json={'excluded':True}).json()['match_status']=='excluded'


def test_dispute_resolution_with_incomplete_specs(dispute):
    h=dispute; h.db.add(MetadataSpec(category_code='camera',spec_name='清晰度',spec_type='text',required=1)); h.db.commit()
    assert h.client.put(h.url,json={'disputed':True,'reason':'配置不明确'}).status_code==200
    r=h.client.put(h.url,json={'model_id':h.model.id})
    assert r.status_code==200 and r.json()['match_status']=='model_pending'
    h.db.refresh(h.row); assert h.row.dispute_reason is None
    assert h.db.query(ItemUrlMapping).count()==0


def test_dispute_category_permissions_and_task_isolation(dispute):
    h=dispute
    other=CleanJobRecord(category_code='tablet',status='reviewing'); h.db.add(other);h.db.flush()
    peer=MatchResult(clean_job_id=other.id,raw_data_id=h.raw.id,model_id=h.model.id,match_status='pending');h.db.add(peer);h.db.commit()
    h.user.is_admin=0;h.user.category_permissions=['camera']
    assert h.client.put(f'/api/match/confirm/{peer.id}',json={'disputed':True,'reason':'无权'}).status_code==404
    assert h.client.put(h.url,json={'disputed':True,'reason':'授权可处理'}).status_code==200
    h.db.refresh(peer); assert peer.match_status=='pending' and peer.dispute_reason is None


@pytest.mark.parametrize('payload', [{}, {'reason': None}, {'reason': ''}, {'reason': '  \n'}])
def test_optional_reason(dispute, payload):
    h = dispute
    r = h.client.put(h.url, json={'disputed': True, **payload})
    assert r.status_code == 200
    h.db.refresh(h.row)
    assert h.row.match_status == 'disputed'
    assert h.row.dispute_reason is None and h.row.review_note is None
    assert h.row.model_id == h.model.id
