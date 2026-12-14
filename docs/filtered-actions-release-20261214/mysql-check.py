"""Isolated MySQL 8 checks: concurrency, rollback and recovered-row counting."""
import json,threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from sqlalchemy import text
from fastapi import FastAPI
from fastapi.responses import JSONResponse
import urllib.request,urllib.error,socket,time,uvicorn
from app.models.database import engine,SessionLocal,Base,get_db
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import *
from app.api import rules_api
from app.core.auth_deps import get_current_user
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
app=FastAPI();app.include_router(rules_api.router)
app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(is_admin=1,category_permissions=None)
@app.exception_handler(Exception)
async def error_handler(request,exc):
 return JSONResponse(status_code=500,content={'error':type(exc).__name__,'lock_timeout':'Lock wait timeout' in str(exc),'qa_failure':str(exc)=='qa matching failure'})
with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='critical',access_log=False))
threading.Thread(target=server.run,daemon=True).start()
for _ in range(100):
 if server.started:break
 time.sleep(.05)
assert server.started
class Client:
 def post(self,path,json=None):
  req=urllib.request.Request(f'http://127.0.0.1:{port}'+path,data=__import__('json').dumps(json).encode(),headers={'Content-Type':'application/json'},method='POST')
  try:r=urllib.request.urlopen(req,timeout=20)
  except urllib.error.HTTPError as exc:r=exc
  payload=__import__('json').loads(r.read())
  return SimpleNamespace(status_code=r.status,json=lambda:payload)
client=Client();checks=[]
def check(name,condition,details=None):
 assert condition,(name,details);checks.append({'name':name,'passed':True,'details':details})
with SessionLocal() as db:
 db.add(Category(code='camera',name='Camera'))
 up=UploadFileRecord(filename='mysql-qa.csv',platform='jd');db.add(up);db.flush()
 job=CleanJobRecord(file_ids=[up.id],category_code='camera',platform='jd',source_scope={'months':[202612]},status='reviewing',row_in=4,row_out=0,row_filtered=4);db.add(job);db.flush();jid=job.id
 model=ModelRecord(brand_code='QA',brand_name='QA',category_code='camera',model_code='R100',status='active');db.add(model);db.flush()
 db.add(MatchRule(keyword='MYSQL-RESTORE',model_id=model.id,match_type='contains',priority=1,is_active=1));fis=[]
 for i in range(4):
  raw=RawDataRecord(file_id=up.id,platform='jd',month=202612,week='2026-W50',week_of_month=2,category_lv0='QA',item_id=f'mysql-{i}',item_name=f'MYSQL-RESTORE-{i}',sales_qty=10,sales_amount=200,price=20);db.add(raw);db.flush()
  fi=FilteredItem(clean_job_id=jid,raw_data_id=raw.id);db.add(fi);db.flush();fis.append(fi.id)
 db.commit()
barrier=threading.Barrier(2)
def recover():
 barrier.wait();return client.post(f'/api/rules/filtered-items/{fis[0]}/recover').status_code
with ThreadPoolExecutor(max_workers=2) as pool:statuses=sorted(pool.map(lambda _:recover(),range(2)))
check('two_concurrent_recoveries_200_and_404',statuses==[200,404],statuses)
with SessionLocal() as db:
 check('one_clean_and_one_match_after_concurrency',db.query(CleanedDataRecord).count()==db.query(MatchResult).count()==1)
 cleaned=db.query(CleanedDataRecord).one();check('week_category_and_amounts_preserved',(cleaned.week_of_month,cleaned.category_lv0,cleaned.corrected_sales_qty,float(cleaned.corrected_sales_amount))==(2,'QA',10,200))
 mr=db.query(MatchResult).one();check('real_mysql_matching_and_audit',mr.match_status=='matched' and mr.price_flag=='no_history')
 job=db.get(CleanJobRecord,jid);check('counts_agree_after_recovery',(job.row_out,job.row_filtered)==(1,3))
# A second transaction holding the task lock causes a timeout, never a partial restore.
with SessionLocal() as holder:
 holder.execute(text('SELECT id FROM clean_jobs WHERE id=:id FOR UPDATE'),{'id':jid})
 from sqlalchemy import event
 @event.listens_for(engine,'checkout')
 def timeout(connection,*args):
  cursor=connection.cursor();cursor.execute('SET SESSION innodb_lock_wait_timeout=1');cursor.close()
 try:
  r=client.post(f'/api/rules/filtered-items/{fis[1]}/recover');check('real_lock_conflict_rejected',r.status_code==500 and r.json()['lock_timeout'])
 finally:holder.rollback();event.remove(engine,'checkout',timeout)
with SessionLocal() as db:
 check('lock_timeout_left_archive_and_outputs_unchanged',db.get(FilteredItem,fis[1]).is_recovered==0 and db.query(CleanedDataRecord).count()==1)
# Successful batch and retry are task scoped, idempotent and transactional.
r=client.post('/api/rules/filtered-items/recover-batch',json={'ids':[fis[1],fis[2],fis[1],999999]});check('batch_restores_only_two',r.status_code==200 and r.json()=={'recovered':2},r.json())
check('batch_retry_restores_zero',client.post('/api/rules/filtered-items/recover-batch',json={'ids':fis[:3]}).json()=={'recovered':0})
original=rules_api.run_match
def fail(*args,**kwargs):raise RuntimeError('qa matching failure')
rules_api.run_match=fail
try:
 r=client.post(f'/api/rules/filtered-items/{fis[3]}/recover');check('match_error_raised',r.status_code==500 and r.json()['qa_failure'])
finally:rules_api.run_match=original
with SessionLocal() as db:
 check('mysql_match_failure_rolls_back_all',db.get(FilteredItem,fis[3]).is_recovered==0 and db.query(CleanedDataRecord).count()==3 and db.query(MatchResult).count()==3)
 job=db.get(CleanJobRecord,jid);check('final_task_counts',(job.row_out,job.row_filtered)==(3,1))


# New exclusion path: races share the same task row lock and transaction.
from app.api import match_api
from app.services import exclusion_store
app.include_router(match_api.router)
with SessionLocal() as db:
 job=db.get(CleanJobRecord,jid);up=db.get(UploadFileRecord,job.file_ids[0]);extra=[]
 for i in range(4,8):
  raw=RawDataRecord(file_id=up.id,platform='jd',month=202612,week='2026-W50',week_of_month=2,item_id=f'mysql-{i}',item_name=f'MYSQL-RESTORE-{i}',sales_qty=10,sales_amount=200,price=20);db.add(raw);db.flush()
  fi=FilteredItem(clean_job_id=jid,raw_data_id=raw.id);db.add(fi);db.flush();extra.append(fi.id)
 hidden=CleanJobRecord(file_ids=[up.id],category_code='tablet',status='reviewing',row_in=1,row_out=0,row_filtered=1);db.add(hidden);db.flush();hidden_job=hidden.id
 raw=RawDataRecord(file_id=up.id,platform='jd',month=202612,item_name='PRIVATE-MYSQL',sales_qty=0);db.add(raw);db.flush();fi=FilteredItem(clean_job_id=hidden.id,raw_data_id=raw.id);db.add(fi);db.flush();hidden_id=fi.id
 job.row_in=8;job.row_filtered=5;db.commit()
barrier=threading.Barrier(2)
def exclude():
 barrier.wait();return client.post(f'/api/rules/filtered-items/{extra[0]}/exclude').status_code
with ThreadPoolExecutor(max_workers=2) as pool:statuses=sorted(pool.map(lambda _:exclude(),range(2)))
check('concurrent_exclude_200_404',statuses==[200,404],statuses)
with SessionLocal() as db:
 fi=db.get(FilteredItem,extra[0]);mr=db.query(MatchResult).filter_by(clean_job_id=jid,raw_data_id=fi.raw_data_id).one();mid=mr.id
 check('exclusion_snapshot_and_store',(mr.match_status,mr.prev_match_status,mr.model_id)==('excluded','matched',None) and db.query(ItemExclusion).count()==1)
 check('concurrent_exclusion_unique_outputs',db.query(CleanedDataRecord).filter_by(clean_job_id=jid,raw_data_id=fi.raw_data_id).count()==1)
check('mysql_revert_exclusion',client.post(f'/api/match/items/{mid}/revert').status_code==200)
with SessionLocal() as db:
 check('mysql_revert_restores_model_and_removes_store',db.get(MatchResult,mid).match_status=='matched' and db.get(MatchResult,mid).model_id is not None and db.query(ItemExclusion).count()==0)
# Failure after the actual match must undo archive, clean, result and store together.
original_store=exclusion_store.upsert_exclusion_for_raw
exclusion_store.upsert_exclusion_for_raw=fail
try:
 r=client.post(f'/api/rules/filtered-items/{extra[1]}/exclude');check('exclude_store_error_raised',r.status_code==500 and r.json()['qa_failure'])
finally:exclusion_store.upsert_exclusion_for_raw=original_store
with SessionLocal() as db:
 fi=db.get(FilteredItem,extra[1]);check('exclude_store_failure_rolls_back_all',fi.is_recovered==0 and db.query(CleanedDataRecord).filter_by(clean_job_id=jid,raw_data_id=fi.raw_data_id).count()==0 and db.query(MatchResult).filter_by(clean_job_id=jid,raw_data_id=fi.raw_data_id).count()==0 and db.query(ItemExclusion).count()==0)
with SessionLocal() as holder:
 holder.execute(text('SELECT id FROM clean_jobs WHERE id=:id FOR UPDATE'),{'id':jid})
 event.listen(engine,'checkout',timeout)
 try:
  r=client.post(f'/api/rules/filtered-items/{extra[1]}/exclude');check('exclusion_real_lock_conflict',r.status_code==500 and r.json()['lock_timeout'])
 finally:holder.rollback();event.remove(engine,'checkout',timeout)
r=client.post('/api/rules/filtered-items/recover-batch',json={'ids':[extra[1],extra[1],hidden_id,999999],'clean_job_id':jid});check('mysql_batch_current_task_scope',r.status_code==200 and r.json()=={'recovered':1})
check('mysql_batch_empty_zero',client.post('/api/rules/filtered-items/recover-batch',json={'ids':[],'clean_job_id':jid}).json()=={'recovered':0})
check('mysql_batch_501_rejected',client.post('/api/rules/filtered-items/recover-batch',json={'ids':[extra[2]]*501,'clean_job_id':jid}).status_code==422)
check('mysql_batch_500_deduplicated',client.post('/api/rules/filtered-items/recover-batch',json={'ids':[extra[2]]*500,'clean_job_id':jid}).json()=={'recovered':1})
barrier=threading.Barrier(2)
def mixed(action):
 barrier.wait();return client.post(f'/api/rules/filtered-items/{extra[3]}/{action}').status_code
with ThreadPoolExecutor(max_workers=2) as pool:statuses=sorted(pool.map(mixed,['recover','exclude']))
check('recovery_exclusion_race_200_404',statuses==[200,404],statuses)
with SessionLocal() as db:
 fi=db.get(FilteredItem,extra[3]);mr=db.query(MatchResult).filter_by(clean_job_id=jid,raw_data_id=fi.raw_data_id).one();job=db.get(CleanJobRecord,jid)
 check('mixed_race_unique_output',fi.is_recovered==1 and mr.match_status in ['matched','excluded'] and db.query(CleanedDataRecord).filter_by(clean_job_id=jid,raw_data_id=fi.raw_data_id).count()==1)
 check('final_counts_and_hidden_untouched',(job.row_out,job.row_filtered)==(7,1) and db.get(FilteredItem,hidden_id).is_recovered==0 and db.get(CleanJobRecord,hidden_job).row_out==0)
print(json.dumps({'status':'passed','checks':checks},ensure_ascii=False,default=str))
