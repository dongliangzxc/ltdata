"""Strict MySQL persistence through real API handlers; HTTP flows run in isolated Playwright."""
import json
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import text
from app.core.config import settings
from app.models.database import Base,engine,SessionLocal
from app.models.schemas import Category,CleanJobRecord,UploadFileRecord,RawDataRecord,ModelRecord,MatchResult,MatchResultAttr,ItemUrlMapping,MetadataSpec
from app.api.match_api import confirm_match,revert_match
assert '@dispute-review-mysql/' in settings.DATABASE_URL
Base.metadata.create_all(engine)
with engine.connect() as db:assert 'STRICT_TRANS_TABLES' in db.execute(text('SELECT @@sql_mode')).scalar()
user=SimpleNamespace(is_admin=1,permissions=['processing_workbench'],category_permissions=[]);checks=[]
with SessionLocal() as db:
 up=UploadFileRecord(filename='dispute-qa.csv',status='done');db.add_all([up,Category(code='camera',name='监控摄像头')]);db.flush()
 job=CleanJobRecord(category_code='camera',status='reviewing',file_ids=[up.id]);model=ModelRecord(category_code='camera',brand_code='QA',model_code='D1',status='active');db.add_all([job,model]);db.flush()
 raw=RawDataRecord(file_id=up.id,platform='jd',item_id='DISPUTE-QA-1',item_name='Temporary QA');db.add(raw);db.flush()
 mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=model.id,match_status='confirmed',matched_by='manual');db.add(mr);db.flush();db.add(MatchResultAttr(match_result_id=mr.id,attr_name='existing',attr_value='keep'));db.commit()
 def confirm(payload):return confirm_match(mr.id,payload,db,current_user=user)
 for reason in ['', ' \n ',None,7,[],{},'争'*501]:
  try:confirm({'disputed':True,'reason':reason})
  except HTTPException as error:assert error.status_code==400;db.rollback()
  else:raise AssertionError('invalid reason accepted')
  db.refresh(mr);assert mr.match_status=='confirmed' and mr.model_id==model.id
 checks.append('7 invalid payloads rejected before MySQL mutation')
 r=confirm({'disputed':True,'reason':'争'*500});db.refresh(mr);assert len(mr.dispute_reason)==500 and mr.match_status=='disputed' and mr.model_id==model.id;assert db.query(MatchResultAttr).one().attr_value=='keep';assert db.query(ItemUrlMapping).count()==0
 checks.append('500 Chinese characters persist; model and attributes retained; no mapping')
 revert_match(mr.id,db,current_user=user);db.refresh(mr);assert mr.match_status=='confirmed' and mr.model_id==model.id
 checks.append('revert restores exact prior model/status')
 confirm({'disputed':True,'reason':'核对'});db.add(MetadataSpec(category_code='camera',spec_name='清晰度',spec_type='text',required=1));db.commit()
 assert confirm({'model_id':model.id}).match_status=='model_pending';db.refresh(mr);assert mr.dispute_reason is None
 checks.append('resolution uses existing attribute completeness flow')
 other=CleanJobRecord(category_code='tablet',status='reviewing');db.add(other);db.flush();peer=MatchResult(clean_job_id=other.id,raw_data_id=raw.id,match_status='pending');db.add(peer);db.commit();user.is_admin=0;user.category_permissions=['camera']
 try:confirm_match(peer.id,{'disputed':True,'reason':'forbidden'},db,current_user=user)
 except HTTPException as error:assert error.status_code==404;db.rollback()
 else:raise AssertionError('cross-category action accepted')
 db.refresh(peer);assert peer.match_status=='pending';checks.append('real category boundary rejects without mutation')
print(json.dumps({'status':'passed','strict_mysql':True,'checks':checks},ensure_ascii=False))
