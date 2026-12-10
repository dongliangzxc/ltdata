"""Isolated MySQL, real HTTP, no production data or credentials."""
import csv,io,json,time,subprocess,threading,urllib.request,urllib.error,uuid
from pathlib import Path
from decimal import Decimal
import uvicorn
from fastapi import FastAPI
from sqlalchemy import text
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import Country,Category,ColumnTemplate,RawDataRecord,UploadConfirmJob
from app.api import upload
from app.services.tiktok import MAPPING,NAME
from app.api.url_mapping_api import _PLATFORM_MAP
assert _PLATFORM_MAP["TIKTOK"]=="tiktok"
checks=[]
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
subprocess.run(['alembic','stamp','p85a1b2c3d4e5'],check=True,capture_output=True)
subprocess.run(['alembic','upgrade','head'],check=True,capture_output=True)
subprocess.run(['alembic','upgrade','head'],check=True,capture_output=True)
with SessionLocal() as db:
 assert db.execute(text('select version_num from alembic_version')).scalar()=='p86a1b2c3d4e5'
 assert db.query(ColumnTemplate).count()==1
 assert db.query(ColumnTemplate).one().mapping==MAPPING
 db.add_all([Country(code='MY',name_cn='马来西亚',currency_code='MYR',region='overseas',is_active=1),Country(code='US',name_cn='美国',currency_code='USD',region='overseas',is_active=1)])
 db.commit()
checks.append('p85→p86 actual MySQL migration and idempotent 19-column template')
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
 buf=io.StringIO();w=csv.writer(buf);w.writerow(MAPPING)
 for item,price in [('0001730000000000001','RM1,141.56'),('0001730000000000002','RM1,630.92 - 1,684.96')]:
  values={'商品名称':'QA投影','商品ID':item,'商品图片':'https://example.test/x','店铺名':'QA','商品售价':price,'国家/地区':'MY','商品分类':'投影仪','销量':10,'销售额':1234.56,'总销量':99999,'总销售额':999999.99,'TikTok 官网商品详情页':'https://shop.tiktok.com/view/product/'+item}
  w.writerow([values.get(k,'-') for k in MAPPING])
 content=buf.getvalue().encode('utf-8-sig')
 def header():
  r=client.post('/api/upload/headers',files={'file':('商品搜索_TT销量榜_202607-马来西亚.csv',content)})
  assert r.status_code==200,r.text
  r=r.json();assert r['suggested_template']['name']==NAME and r['filename_hints']['country_code']=='MY'
  return {'temp_file_id':r['temp_file_id'],'mapping':r['suggested_template']['mapping'],'template_id':r['suggested_template']['id'],'quality_reviewed':True}
 for inserted,skipped in [(2,0),(0,2)]:
  payload=header();v=client.post('/api/upload/validate',json=payload);assert v.status_code==200 and v.json()['issue_count']==0,v.text
  r=client.post('/api/upload/confirm',json=payload);assert r.status_code==202,r.text
  job=r.json()['job_id']
  for _ in range(200):
   r=client.get('/api/upload/confirm/jobs/'+str(job))
   if r.json()['status'] in ['done','error']:break
   time.sleep(.1)
  assert r.json()['status']=='done',r.text
  assert r.json()['inserted']==inserted and r.json()['skipped']==skipped
 checks.append('Real HTTP native filename, full mapping and RM grouped-price async import')
 checks.append('Repeat import deduplication: zero inserts and two skipped')
 payload=header();payload['country_code']='US'
 assert client.post('/api/upload/confirm',json=payload).status_code==422
 checks.append('Country mismatch rejects before job creation')
with SessionLocal() as db:
 rows=db.query(RawDataRecord).order_by(RawDataRecord.id).all();assert len(rows)==2
 assert rows[0].item_id=='0001730000000000001' and rows[0].price==Decimal('1141.56') and rows[0].price_raw=='RM1,141.56'
 assert rows[1].price is None and rows[1].price_raw=='RM1,630.92 - 1,684.96'
 assert all(r.country_code=='MY' and r.month==202607 and r.platform=='tiktok' and r.sales_qty==10 and r.sales_amount==Decimal('1234.56') for r in rows)
 assert db.query(UploadConfirmJob).count()==2
 mode=db.execute(text('select @@sql_mode')).scalar();assert 'ONLY_FULL_GROUP_BY' in mode
 checks.append('Strict SQL reconciliation: precision, string ID, range NULL, current-period totals')
print(json.dumps({'checks':checks,'sql_mode':mode,'raw_rows':len(rows)},ensure_ascii=False))
