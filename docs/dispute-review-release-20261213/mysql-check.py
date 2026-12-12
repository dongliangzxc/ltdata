"""Real candidate API and strict MySQL, only in the disposable test network."""
import json
from types import SimpleNamespace
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.core.config import settings
from app.core.auth_deps import get_current_user
from app.models.database import Base,engine,SessionLocal,get_db
from app.models.schemas import Category,CleanJobRecord,UploadFileRecord,RawDataRecord,ModelRecord,MatchResult,MatchResultAttr,ItemUrlMapping,MetadataSpec
from app.api.match_api import router
assert '@dispute-review-mysql/' in settings.DATABASE_URL
Base.metadata.create_all(engine)
with engine.connect() as db:assert 'STRICT_TRANS_TABLES' in db.execute(text('SELECT @@sql_mode')).scalar()
app=FastAPI();app.include_router(router);user=SimpleNamespace(is_admin=1,permissions=['processing_workbench'],category_permissions=[])
app.dependency_overrides[get_current_user]=lambda:user
client=TestClient(app);checks=[]
with SessionLocal() as db:
 up=UploadFileRecord(filename='dispute-qa.csv',status='done');cat=Category(code='camera',name='监控摄像头');db.add_all([up,cat]);db.flush()
 job=CleanJobRecord(category_code='camera',status='reviewing',file_ids=[up.id]);model=ModelRecord(category_code='camera',brand_code='QA',model_code='D1',status='active');db.add_all([job,model]);db.flush()
 raw=RawDataRecord(file_id=up.id,platform='jd',item_id='DISPUTE-QA-1',item_name='Temporary QA');db.add(raw);db.flush()
 mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=model.id,match_status='confirmed',matched_by='manual');db.add(mr);db.flush();db.add(MatchResultAttr(match_result_id=mr.id,attr_name='existing',attr_value='keep'));db.commit();url=f'/api/match/confirm/{mr.id}'
 def database():
  try:yield db
  finally:db.rollback()
 app.dependency_overrides[get_db]=database
 for reason in ['', ' \n ',None,7,[],{},'争'*501]:
  response=client.put(url,json={'disputed':True,'reason':reason});assert response.status_code==400,response.text
  db.refresh(mr);assert mr.match_status=='confirmed' and mr.model_id==model.id
 checks.append('7 invalid payloads rejected before MySQL mutation')
 r=client.put(url,json={'disputed':True,'reason':'争'*500});assert r.status_code==200,r.text;db.refresh(mr);assert len(mr.dispute_reason)==500 and mr.match_status=='disputed' and mr.model_id==model.id;assert db.query(MatchResultAttr).one().attr_value=='keep';assert db.query(ItemUrlMapping).count()==0
 checks.append('500 Chinese characters persist; model and attributes retained; no mapping')
 assert client.post(f'/api/match/items/{mr.id}/revert').status_code==200;db.refresh(mr);assert mr.match_status=='confirmed' and mr.model_id==model.id
 checks.append('revert restores exact prior model/status')
 assert client.put(url,json={'disputed':True,'reason':'核对'}).status_code==200
 db.add(MetadataSpec(category_code='camera',spec_name='清晰度',spec_type='text',required=1));db.commit()
 r=client.put(url,json={'model_id':model.id});assert r.status_code==200 and r.json()['match_status']=='model_pending';db.refresh(mr);assert mr.dispute_reason is None
 checks.append('resolution uses existing attribute completeness flow')
 db.add(CleanJobRecord(category_code='tablet',status='reviewing'));db.flush();other=db.query(CleanJobRecord).filter_by(category_code='tablet').one();peer=MatchResult(clean_job_id=other.id,raw_data_id=raw.id,match_status='pending');db.add(peer);db.commit();user.is_admin=0;user.category_permissions=['camera']
 assert client.put(f'/api/match/confirm/{peer.id}',json={'disputed':True,'reason':'forbidden'}).status_code==404;db.refresh(peer);assert peer.match_status=='pending'
 checks.append('real category boundary rejects without mutation')
print(json.dumps({'status':'passed','strict_mysql':True,'checks':checks},ensure_ascii=False))
