"""Real HTTP/export/file/transaction acceptance on disposable MySQL only."""
import json,time,io,os
from pathlib import Path
from datetime import datetime,timedelta
from concurrent.futures import ThreadPoolExecutor
from jose import jwt
from sqlalchemy import text
from openpyxl import load_workbook
import threading,urllib.request,urllib.error,urllib.parse
import uvicorn
from app.core.config import settings
from app.models.database import Base,engine,SessionLocal
from app.models import schemas as s
assert engine.url.database=='export_completion_qa' and engine.url.host=='export-completion-mysql'
Base.metadata.create_all(engine)
from app.models.analytics_db import AnalyticsBase,analytics_engine
AnalyticsBase.metadata.create_all(analytics_engine)
from app.main import app
report={'checks':[]}
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18196,lifespan='off',log_level='warning'))
threading.Thread(target=server.run,daemon=True).start()
for _ in range(100):
 if server.started:break
 time.sleep(.1)
assert server.started
json_lib=json
class Response:
 def __init__(self,r):
  self.status_code=r.code;self.content=r.read();self.text=self.content.decode('utf-8',errors='replace')
 def json(self):return json_lib.loads(self.text)
class Client:
 def request(self,method,url,json=None,headers=None,params=None):
  if params:url+='?'+urllib.parse.urlencode(params)
  req=urllib.request.Request('http://127.0.0.1:18196'+url,data=json_lib.dumps(json).encode() if json is not None else None,headers={**(headers or {}),'Content-Type':'application/json'},method=method)
  try:r=urllib.request.urlopen(req,timeout=20)
  except urllib.error.HTTPError as error:r=error
  with r:return Response(r)
 def get(self,url,**kwargs):return self.request('GET',url,**kwargs)
 def post(self,url,**kwargs):return self.request('POST',url,**kwargs)
 def put(self,url,**kwargs):return self.request('PUT',url,**kwargs)
client=Client()
def token(name):return {'Authorization':'Bearer '+jwt.encode({'sub':name,'exp':datetime.utcnow()+timedelta(minutes=10)},settings.SECRET_KEY,algorithm='HS256')}
admin=token('qa-admin');limited=token('qa-limited');denied=token('qa-denied')
with SessionLocal() as db:
 db.add_all([s.User(username='qa-admin',hashed_password='unused-isolated',is_admin=1,is_active=1,permissions=[],category_permissions=[]),s.User(username='qa-limited',hashed_password='unused-isolated',is_admin=0,is_active=1,permissions=['product_management','processing_workbench'],category_permissions=['camera']),s.User(username='qa-denied',hashed_password='unused-isolated',is_admin=0,is_active=1,permissions=['processing_workbench'],category_permissions=['camera']),s.Category(code='camera',name='摄像头'),s.Category(code='tablet',name='平板'),s.MetadataSpec(category_code='camera',spec_name='清晰度',spec_type='text',required=1)])
 model=s.ModelRecord(category_code='camera',model_code='FULL',model_name='完整型号',brand_code='AUDIT',brand_name='验收品牌',series='成品系列',status='active');db.add(model);db.flush();mid=model.id
 db.add(s.ModelSpec(model_id=mid,spec_name='清晰度',spec_value='4K'))
 upload=s.UploadFileRecord(filename='isolated.csv',platform='jd',status='done',month_range='202612',row_count=20);db.add(upload);db.flush();upload_id=upload.id
 jobs={};rows={}
 for key,status in [('pending','pending'),('url','text_only'),('attrs','attrs_pending'),('model','model_pending'),('disputed','disputed'),('invalid','confirmed'),('done','confirmed'),('hidden','confirmed')]:
  j=s.CleanJobRecord(task_name='隔离导出-'+key,category_code='tablet' if key=='hidden' else 'camera',platform='jd',status='reviewing',source_scope={'months':[202612]},row_in=1,row_out=1);db.add(j);db.flush();jobs[key]=j.id
  raw=s.RawDataRecord(file_id=upload_id,platform='jd',month=202612,country_code='CN',item_id='QA-'+key,item_name='隔离商品-'+key,item_url='https://item.jd.com/qa-'+key+'.html',price=100,sales_qty=10,sales_amount=1000,brand_raw='验收品牌');db.add(raw);db.flush()
  mr=s.MatchResult(clean_job_id=j.id,raw_data_id=raw.id,model_id=None if key=='invalid' else mid,match_status=status,brand_identified=0 if key=='pending' else 1,matched_by='auto');db.add(mr);db.flush();rows[key]=mr.id
 db.commit()
for key in ['pending','url','attrs','model','disputed','invalid']:
 r=client.post('/api/export',json={'clean_job_id':jobs[key]},headers=admin);assert r.status_code==409,(key,r.status_code,r.text)
with SessionLocal() as db:assert db.query(s.ExportJob).count()==0
report['checks'].append('All unfinished states and invalid models blocked without creating jobs')
assert client.post('/api/export',json={'clean_job_id':jobs['hidden']},headers=limited).status_code==403
assert client.post('/api/export',json={'clean_job_id':jobs['done']},headers=denied).status_code==403
assert client.post('/api/export',json={'clean_job_id':jobs['done']}).status_code==401
report['checks'].append('Directory, category and anonymous permissions enforced')
r=client.post('/api/export',json={'months':[202612],'category_code':'camera','platforms':['jd']},headers=admin);assert r.status_code==409
assert client.get('/api/match/reviewed/export',params={'clean_job_id':jobs['invalid']},headers=admin).status_code==409
report['checks'].append('Filtered and reviewed exports cannot bypass whole-task completion')
r=client.post('/api/export',json={'clean_job_id':jobs['done']},headers=admin);assert r.status_code==200,r.text;export_id=r.json()['job_id']
for _ in range(100):
 result=client.get('/api/export/jobs/'+str(export_id),headers=admin).json()
 if result['status'] in ['done','error']:break
 time.sleep(.1)
assert result['status']=='done',result
r=client.get('/api/export/download/'+result['token']);assert r.status_code==200,r.text
wb=load_workbook(io.BytesIO(r.content));table=list(wb['摄像头-已处理'].values);record=dict(zip(table[0],table[1]));assert record['产品系列']=='成品系列' and record['型号']=='完整型号' and record['清晰度']=='4K';wb.close()
report['checks'].append('Real background thread and XLSX download contain processed model/series/specs')
# One connection holds the parent task lock and changes a result before the
# request can acquire it: the request must re-read and reject, not use old data.
with SessionLocal() as holding:
 holding.query(s.CleanJobRecord).filter_by(id=jobs['done']).with_for_update().one()
 holding.get(s.MatchResult,rows['done']).match_status='attrs_pending';holding.flush()
 with ThreadPoolExecutor(max_workers=1) as pool:
  future=pool.submit(client.post,'/api/export',json={'clean_job_id':jobs['done']},headers=admin)
  time.sleep(.3);assert not future.done(),'Request did not wait for the shared task lock'
  holding.commit();r=future.result(timeout=15);assert r.status_code==409,r.text
assert client.get('/api/export/download/'+result['token']).status_code==409
with SessionLocal() as db:assert db.query(s.ExportJob).count()==1
report['checks'].append('Two real transactions serialize; changed status rejects request and old token without new job')
# Restore only disposable data and confirm the last staged row can be resolved.
r=client.put('/api/match/confirm/'+str(rows['attrs']),json={'model_id':mid},headers=admin);assert r.status_code==200,r.text
with SessionLocal() as db:assert db.get(s.MatchResult,rows['attrs']).match_status=='confirmed'
report['checks'].append('Last staged row can still complete through the real confirmation API')
report.update(all_passed=True,dialect=engine.dialect.name,temporary_database=engine.url.database)
print(json.dumps(report,ensure_ascii=False))
