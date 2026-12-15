"""Real app HTTP against a disposable strict MySQL database; never production data."""
import json
from decimal import Decimal
from passlib.context import CryptContext
from app.core import security
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import *
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
import urllib.request,urllib.error,urllib.parse,socket,time,threading,uvicorn
from types import SimpleNamespace
from sqlalchemy import text
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
checks=[]
def check(name,ok):
 checks.append({'name':name,'passed':bool(ok)});assert ok,name
with SessionLocal() as db:
 db.add_all([User(username='amount_mysql_admin',hashed_password=security.hash_password('DisposableQAOnly123!'),is_active=1,is_admin=1,permissions=['processing_workbench']),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic'),Category(code='amount',name='销额'),Category(code='other',name='其他'),BrandRecord(brand_code='QA',brand_name='QA',status='active')])
 up=UploadFileRecord(filename='mysql-amount.csv',platform='jd',country_code='CN',status='done');db.add(up);db.flush()
 jobs=[CleanJobRecord(file_ids=[up.id],category_code='amount',dispatch_category_code='amount',status='reviewing',platform='jd') for _ in range(2)];db.add_all(jobs)
 model=ModelRecord(brand_code='QA',model_code='AMOUNT',category_code='amount',status='active');db.add(model);db.flush();model_id=model.id;job=jobs[0].id
 raw_ids=[];matches=[];archives=[]
 for i,amount in enumerate(['100.12','0','100.12',None,'-2.50','999999999999.99']):
  raw=RawDataRecord(file_id=up.id,platform='jd',country_code='CN',month=202612,item_id=str(i),item_name=f'AMOUNT-{i}',brand_raw='QA',price=100-i,sales_qty=100-i,sales_amount=Decimal(amount) if amount else None);db.add(raw);db.flush();raw_ids.append(raw.id)
  db.add(CleanedDataRecord(clean_job_id=job,raw_data_id=raw.id,item_name=raw.item_name,sales_amount=raw.sales_amount,corrected_sales_amount=10000-i,brand_std='QA',price=raw.price,sales_qty=raw.sales_qty))
  mr=MatchResult(clean_job_id=job,raw_data_id=raw.id,model_id=model.id,match_status='pending',brand_identified=1);fi=FilteredItem(clean_job_id=job,raw_data_id=raw.id);db.add_all([mr,fi]);db.flush();matches.append(mr.id);archives.append(fi.id)
 other=RawDataRecord(file_id=up.id,item_name='HIDDEN',sales_amount=100000);db.add(other);db.flush();db.add_all([MatchResult(clean_job_id=jobs[1].id,raw_data_id=other.id,match_status='pending'),FilteredItem(clean_job_id=jobs[1].id,raw_data_id=other.id)]);db.commit();upload_id=up.id;hidden_job=jobs[1].id
 before=[tuple(r) for r in db.execute(text('SELECT id,price,sales_qty,sales_amount FROM raw_data ORDER BY id'))]
 mode=db.execute(text('SELECT @@sql_mode')).scalar();check('MySQL strict mode', 'ONLY_FULL_GROUP_BY' in mode and 'STRICT_TRANS_TABLES' in mode)
class Client:
 def __init__(self):self.headers={}
 def __enter__(self):
  with socket.socket() as sock:sock.bind(('127.0.0.1',0));self.port=sock.getsockname()[1]
  self.server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=self.port,log_level='critical',access_log=False));self.thread=threading.Thread(target=self.server.run,daemon=True);self.thread.start()
  for _ in range(100):
   if self.server.started:return self
   time.sleep(.05)
  raise RuntimeError('QA HTTP server not ready')
 def __exit__(self,*args):self.server.should_exit=True;self.thread.join(timeout=5)
 def request(self,path,method='GET',params=None,json=None):
  if params:path+='?'+urllib.parse.urlencode(params)
  body=__import__('json').dumps(json).encode() if json is not None else None
  req=urllib.request.Request(f'http://127.0.0.1:{self.port}'+path,data=body,headers={**self.headers,'Content-Type':'application/json'},method=method)
  try:r=urllib.request.urlopen(req,timeout=30)
  except urllib.error.HTTPError as e:r=e
  content=r.read();return SimpleNamespace(status_code=r.status,json=lambda:__import__('json').loads(content))
 def get(self,path,params=None):return self.request(path,params=params)
 def post(self,path,json=None):return self.request(path,method='POST',json=json)
with Client() as c:
 login=c.post('/api/auth/login',json={'username':'amount_mysql_admin','password':'DisposableQAOnly123!'});check('Real login',login.status_code==200)
 data=login.json();token=data.get('token') or data.get('access_token') or data.get('data',{}).get('access_token') or data.get('data',{}).get('token');assert token, list(data)
 c.headers.update(Authorization='Bearer '+token)
 for direction,review,archive in [('desc',[5,0,2,1,4,3],[5,2,0,1,4,3]),('asc',[4,1,0,2,5,3],[4,1,2,0,5,3])]:
  for endpoint,key,expected in [(f'/api/match/{job}/pending',matches,review),('/api/rules/filtered-items',archives,archive)]:
   result=[]
   for page in [1,2,3]:
    r=c.get(endpoint,params={'clean_job_id':job,'sort_by':'sales_amount_'+direction,'page':page,'page_size':2});check('HTTP amount sort '+endpoint+direction+str(page),r.status_code==200);body=r.json();check('Scoped count',body['total']==6);result.extend(x['id'] for x in body['items'])
   check('Global order including NULL/ties/precision',result==[key[i] for i in expected])
  r=c.get(f'/api/match/{job}/pending',params={'sort_by':'sales_amount_'+direction,'keyword':'AMOUNT-0 AMOUNT-2'});check('Search intersection',r.status_code==200 and [x['id'] for x in r.json()['items']]==[matches[0],matches[2]])
 with SessionLocal() as db:
  for mr in db.query(MatchResult).filter_by(clean_job_id=job):mr.match_status='matched'
  db.commit()
 r=c.get(f'/api/match/{job}/missing-attrs',params={'sort_by':'sales_amount_desc'});check('Legacy missing attrs MySQL sort',r.status_code==200 and [x['id'] for x in r.json()['items']]==[matches[i] for i in [5,0,2,1,4,3]])
 with SessionLocal() as db:
  for mr in db.query(MatchResult).filter_by(clean_job_id=job):mr.match_status='pending'
  batch=DispatchBatch(file_id=upload_id,status='done');db.add(batch);db.flush();db.get(CleanJobRecord,job).dispatch_batch_id=batch.id
  for raw_id in raw_ids:db.add(DispatchItem(batch_id=batch.id,raw_data_id=raw_id,category_code='amount'))
  db.add(DispatchItem(batch_id=batch.id,raw_data_id=raw_ids[5],category_code='other'));db.commit()
 r=c.post(f'/api/match/{job}/batch-ignore',json={'mode':'filter','filter':{'tab':'pending','sort_by':'sales_amount_desc'}});check('Strict MySQL batch ignore deduplicated',r.status_code==200 and r.json().get('ignored')==6)
 r=c.post(f'/api/match/{job}/batch-restore',json={'mode':'filter','filter':{'tab':'ignored','sort_by':'sales_amount_asc'}});check('Strict MySQL batch restore deduplicated',r.status_code==200 and r.json().get('restored')==6)
 r=c.post(f'/api/match/{job}/batch-confirm',json={'mode':'filter','filter':{'tab':'pending','sort_by':'sales_amount_desc'},'model_id':model_id});check('Strict MySQL batch confirmation distinct raw sort',r.status_code==200 and r.json().get('success')==6)
with SessionLocal() as db:
 check('Original monetary data unchanged',[tuple(r) for r in db.execute(text('SELECT id,price,sales_qty,sales_amount FROM raw_data ORDER BY id'))]==before)
 check('Only current task transitioned',db.query(MatchResult).filter_by(clean_job_id=job,match_status='confirmed').count()==6 and db.query(MatchResult).filter_by(clean_job_id=hidden_job,match_status='pending').count()==1)
print(json.dumps({'status':'passed','checks':checks,'sqlMode':mode},ensure_ascii=False))
