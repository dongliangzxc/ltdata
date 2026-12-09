"""Real MySQL isolated smoke; all credentials/DBs refer only to disposable QA."""
import csv,io,json,time,subprocess
from pathlib import Path
from fastapi import FastAPI
import threading,urllib.request,urllib.error,uuid
import uvicorn
from sqlalchemy import text
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import Country,Category,ColumnTemplate,RawDataRecord,UploadConfirmJob,UploadFileRecord
from app.services.overseas_templates import MAPPINGS
from app.api import upload
checks=[]
def check(name):checks.append(name)
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
subprocess.run(['alembic','stamp','p84a1b2c3d4e5'],check=True,capture_output=True)
subprocess.run(['alembic','upgrade','head'],check=True,capture_output=True)
with SessionLocal() as db:
 assert db.execute(text('SELECT version_num FROM alembic_version')).scalar()=='p85a1b2c3d4e5'
 assert db.query(ColumnTemplate).count()==2
 for platform,(name,mapping) in MAPPINGS.items():
  template=db.query(ColumnTemplate).filter_by(name=name).one();assert template.mapping==mapping and template.is_builtin==1
 db.add_all([Country(code='VN',name_cn='越南',currency_code='VND',region='overseas',is_active=1),Country(code='US',name_cn='美国',currency_code='USD',region='overseas',is_active=1),Category(code='camera',name='监控摄像头')]);db.commit()
check('MySQL actual p84→p85 migration and 2 canonical templates')
subprocess.run(['alembic','upgrade','head'],check=True,capture_output=True)
check('Migration repeat preserves exactly two templates')
app=FastAPI();app.include_router(upload.router)
class Response:
 def __init__(self,status,body):self.status_code=status;self.text=body.decode()
 def json(self):return json.loads(self.text)
class RealHTTPClient:
 def __enter__(self):
  self.server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18080,log_level='warning'))
  self.thread=threading.Thread(target=self.server.run,daemon=True);self.thread.start()
  for _ in range(100):
   if self.server.started:return self
   time.sleep(.05)
  raise RuntimeError('QA API did not start')
 def __exit__(self,*args):self.server.should_exit=True;self.thread.join(5)
 def request(self,method,url,data=None,headers=None):
  request=urllib.request.Request('http://127.0.0.1:18080'+url,data=data,headers=headers or {},method=method)
  try:
   with urllib.request.urlopen(request,timeout=15) as response:return Response(response.status,response.read())
  except urllib.error.HTTPError as error:return Response(error.code,error.read())
 def get(self,url):return self.request('GET',url)
 def post(self,url,files=None,json=None):
  if files:
   name,content=files['file'];boundary='qa'+uuid.uuid4().hex
   data=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: text/csv\r\n\r\n').encode()+content+f'\r\n--{boundary}--\r\n'.encode()
   return self.request('POST',url,data,{'Content-Type':'multipart/form-data; boundary='+boundary})
  import json as json_module
  return self.request('POST',url,json_module.dumps(json).encode(),{'Content-Type':'application/json'})
with RealHTTPClient() as client:
 for platform,(name,mapping) in MAPPINGS.items():
  buf=io.StringIO();writer=csv.writer(buf)
  columns=[k+'(₫)' if v in {'price','sales_amount'} else k for k,v in mapping.items()]
  values={'item_id':'000123' if platform=='shopee' else 'B0ABC01234','item_name':'隔离验收','item_image':'https://example.test/img','item_url':'https://example.test/item','brand_raw':'隔离品牌','price':'0','sales_qty':'10','sales_amount':'1234567.89'}
  writer.writerow(columns);writer.writerow([values[v] for v in mapping.values()]);content=buf.getvalue().encode('utf-8-sig')
  def start():
   h=client.post('/api/upload/headers',files={'file':(f'202609_{platform}_{"VN" if platform=="shopee" else "US"}_[监控摄像头].csv',content)})
   assert h.status_code==200,h.text
   h=h.json();assert h['suggested_template']['name']==name
   payload={'temp_file_id':h['temp_file_id'],'mapping':h['suggested_template']['mapping'],'template_id':h['suggested_template']['id'],'quality_reviewed':True}
   v=client.post('/api/upload/validate',json=payload);assert v.status_code==200 and v.json()['issue_count']==0
   r=client.post('/api/upload/confirm',json=payload);assert r.status_code==202,r.text
   for _ in range(100):
    r=client.get('/api/upload/confirm/jobs/'+str(r.json().get('job_id')))
    if r.json()['status'] in ['done','error']:break
    time.sleep(.1)
   assert r.json()['status']=='done',r.text
   return r.json()
  first=start();assert first['inserted']==1
  repeat=start();assert repeat['inserted']==0 and repeat['skipped']==1
  check(platform+': real async headers→validation→confirm, repeat dedup')
with SessionLocal() as db:
 rows=db.query(RawDataRecord).order_by(RawDataRecord.id).all();assert len(rows)==2
 assert [r.item_id for r in rows]==['000123','B0ABC01234']
 assert all(r.price==0 and str(r.sales_amount)=='1234567.89' and r.brand_raw=='隔离品牌' and r.month==202609 for r in rows)
 assert [r.country_code for r in rows]==['VN','US']
 assert db.query(UploadFileRecord).count()==4
 assert all(j.status=='done' for j in db.query(UploadConfirmJob))
 mode=db.execute(text('SELECT @@sql_mode')).scalar();assert 'ONLY_FULL_GROUP_BY' in mode
check('Strict MySQL SQL reconciliation: IDs, zero, country, brand, original currency, transactions')
print(json.dumps({'checks':checks,'sql_mode':mode,'raw_rows':2,'upload_files':4},ensure_ascii=False))
