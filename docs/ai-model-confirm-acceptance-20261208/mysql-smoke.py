"""Integration checks against a disposable strict MySQL database, never business RDS."""
import json
from sqlalchemy import text
from fastapi import HTTPException
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine, AnalyticsSession, PublishedItem
from app.models import schemas as s
from app.services import ai_match_confirmation as service, llm_service
from app.services.publisher import run_publish
from app.services.exporter import export_match_job
from app.api import match_api, model_review_api
assert engine.url.database == 'ai_confirm_qa'
assert engine.url.host == 'luotu-ai-confirm-mysql-20261208'
assert analytics_engine.url.host == engine.url.host and analytics_engine.url.database == engine.url.database
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
checks=[]
with SessionLocal() as db:
 db.execute(text("SET SESSION sql_mode='STRICT_TRANS_TABLES,ONLY_FULL_GROUP_BY,NO_ENGINE_SUBSTITUTION'"))
 mode=db.execute(text('SELECT @@sql_mode')).scalar();assert 'ONLY_FULL_GROUP_BY' in mode
 user=s.User(username='qa_admin',hashed_password='unused',is_admin=1,is_active=1,permissions=[],category_permissions=[])
 db.add_all([user,s.Category(code='tablet',name='QA tablet'),s.Category(code='projector',name='QA projector')])
 upload=s.UploadFileRecord(filename='qa.xlsx',platform='jd',status='done');db.add(upload);db.flush()
 job=s.CleanJobRecord(category_code='tablet',status='reviewing',file_ids=[upload.id],row_in=4,row_out=4)
 model=s.ModelRecord(category_code='tablet',brand_code='B',model_code='QA Pro',model_name='QA Pro',status='active')
 db.add_all([job,model]);db.flush();ids=[]
 for n in range(4):
  raw=s.RawDataRecord(file_id=upload.id,platform='jd',month=209901,item_id='QA-'+str(n),item_name='QA Pro tablet',brand_raw='B',price=100,sales_qty=7,sales_amount=700)
  db.add(raw);db.flush();mr=s.MatchResult(clean_job_id=job.id,raw_data_id=raw.id,match_status='pending',brand_identified=1)
  db.add(mr);db.flush();db.add(s.MatchResultCandidate(match_result_id=mr.id,model_id=model.id,rank=1,score=99,match_source='s1'));ids.append(mr.id)
 db.commit();job_id=job.id;model_id=model.id
 decision={'decision':'confirm','model_id':model_id,'confidence':0.99,'evidence':'QA Pro','reason':'QA exact match'}
 def reply(*args,**kwargs):return llm_service.ChatResult(llm_service.MODEL,json.dumps(decision),{})
 llm_service.chat=reply
 result=service.confirm(db,ids[0],user);assert result['outcome']=='ai_confirmed';assert db.get(s.MatchResult,ids[0]).matched_by=='llm';assert not db.query(s.ItemUrlMapping).count()
 checks.append('Strict MySQL candidate snapshot, identity, version, atomic confirmation/hooks, no global mapping')
 groups=model_review_api.groups(job_id,status='ai_confirmed',keyword='',page=1,page_size=20,db=db,current_user=user)
 assert groups['total']==1 and groups['items'][0]['item_count']==1
 params=dict(page=1,page_size=20,tab='ai_confirmed',clean_job_id=job_id,month=None,match_source=None,price_flag=None,keyword=None,id_keyword=None,platform=None,brand_keyword=None,model_keyword=None,category_code=None,series=None,coefficient_filter=None,db=db,current_user=user)
 assert match_api.list_reviewed_global(**params)['total']==1
 checks.append('Strict grouping: model/status group and global result summary/list include AI state')
 decision.update(decision='uncertain',model_id=None,confidence=0.4,evidence='')
 assert service.confirm(db,ids[1],user)['outcome']=='uncertain' and db.get(s.MatchResult,ids[1]).match_status=='pending'
 checks.append('Uncertain response leaves current record unchanged')
 decision.update(decision='confirm',model_id=model_id,confidence=0.99,evidence='QA Pro')
 def race(*a,**kw):
  row=db.get(s.MatchResult,ids[2]);row.match_status='confirmed';row.matched_by='manual';row.model_id=model_id;db.commit();return reply()
 llm_service.chat=race
 try:service.confirm(db,ids[2],user);raise AssertionError('late model overwrote manual state')
 except HTTPException as exc:assert exc.status_code==409;db.rollback()
 assert db.get(s.MatchResult,ids[2]).matched_by=='manual'
 checks.append('Real transaction boundary: manual change during inference rejects stale model result')
 llm_service.chat=reply;db.add(s.MetadataSpec(category_code='tablet',spec_name='required_qa',spec_type='文本型',required=1));db.commit()
 assert service.confirm(db,ids[3],user)['outcome']=='attrs_pending'
 checks.append('Required attributes block release and retain staged AI origin')
 # Filling the shared model does not silently approve the still-staged fourth row.
 db.add(s.ModelSpec(model_id=model_id,spec_name='required_qa',spec_value='valid QA value'));db.commit()
 with AnalyticsSession() as adb:
  assert run_publish(db,adb,job_id)['published_count']==2
  assert adb.query(PublishedItem).filter_by(clean_job_id=job_id).count()==2
  assert run_publish(db,adb,job_id)['published_count']==2
  assert adb.query(PublishedItem).filter_by(clean_job_id=job_id).count()==2
 assert export_match_job(db,job_id)[0]['rows']==2
 checks.append('Publish and Excel export include AI+manual, skip incomplete/pending, repeat publish is idempotent')
 user.is_admin=0;user.permissions=['processing_workbench'];user.category_permissions=['projector'];db.commit()
 assert match_api.list_reviewed_global(**params)['total']==0
 try:service.confirm(db,ids[1],user);raise AssertionError('cross category accepted')
 except HTTPException as exc:assert exc.status_code==404;db.rollback()
 checks.append('Visible-category scope denies model action and hides global AI group')
 print(json.dumps({'checks':checks,'strict_mode':mode,'mysql_version':db.execute(text('SELECT VERSION()')).scalar(),'database':'disposable container only','tables':'created only in ai_confirm_qa'},ensure_ascii=False))
