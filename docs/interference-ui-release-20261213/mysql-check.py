"""Real candidate HTTP on strict-mode disposable MySQL; never production RDS."""
import json, threading, time, urllib.request, urllib.error
from urllib.parse import urlencode
from datetime import datetime,timedelta
import uvicorn
from sqlalchemy import text
from app.core.config import settings
from app.core.security import create_access_token
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import User,Category,UploadFileRecord,CleanJobRecord,RawDataRecord,FilteredItem,CleanedDataRecord,MatchResult
assert '@interference-ui-mysql-20261213/' in settings.DATABASE_URL
assert '@interference-ui-mysql-20261213/' in settings.ANALYTICS_DATABASE_URL
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:assert 'STRICT_TRANS_TABLES' in c.execute(text('SELECT @@sql_mode')).scalar()
with SessionLocal() as db:
 db.add_all([Category(code='camera',name='Camera'),Category(code='tablet',name='Tablet')])
 for name,admin,perms in [('admin',1,[]),('limited',0,['processing_workbench']),('denied',0,[])]:
  db.add(User(username='qa_'+name,hashed_password='unused-isolated-account',is_active=1,is_admin=admin,permissions=perms,category_permissions=['camera']))
 up=UploadFileRecord(filename='isolated-archive.csv',status='done');jobs=[CleanJobRecord(category_code=c,dispatch_category_code=c,status='reviewing',file_ids=[]) for c in ['camera','tablet']];db.add_all([up,*jobs]);db.flush();main,hidden=[j.id for j in jobs]
 records=[]
 for i in range(25):
  raw=RawDataRecord(file_id=up.id,item_name=f'Archive-{i:02d}',item_id=f'ID-{i:02d}',platform='jd',month=202612,country_code='CN',brand_raw='A' if i%2==0 else 'B',sales_qty=None if i==24 else 0 if i==23 else (i%4+1)*1000,price=None if i==24 else 100+i,sales_amount=10000)
  db.add(raw);db.flush();fi=FilteredItem(raw_data_id=raw.id,clean_job_id=main,matched_keyword='长关键词'*49,matched_reason='https://example.com/'+'reason-'*160,created_at=datetime(2026,12,1)+timedelta(minutes=i));db.add(fi);db.flush();records.append((fi.id,raw.id))
 raw=RawDataRecord(file_id=up.id,item_name='PRIVATE',sales_qty=999999);db.add(raw);db.flush();fi=FilteredItem(raw_data_id=raw.id,clean_job_id=hidden);db.add(fi);db.flush();hidden_id=fi.id
 db.add(FilteredItem(raw_data_id=records[0][1],clean_job_id=main,is_recovered=1));db.commit()
from app.main import app
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18000,log_level='warning',lifespan='off'))
threading.Thread(target=server.run,daemon=True).start()
for _ in range(200):
 if server.started:break
 time.sleep(.05)
assert server.started
tokens={u:create_access_token('qa_'+u) for u in ['admin','limited','denied']}
def api(path,method='GET',body=None,user='admin'):
 req=urllib.request.Request('http://127.0.0.1:18000'+path,headers={'Authorization':'Bearer '+tokens[user],'Content-Type':'application/json'},method=method,data=json.dumps(body).encode() if body is not None else None)
 try:
  with urllib.request.urlopen(req,timeout=30) as r:return r.status,json.load(r)
 except urllib.error.HTTPError as e:return e.code,json.load(e)
def get(**params):
 status,body=api('/api/rules/filtered-items?'+urlencode({'clean_job_id':main,**params}));assert status==200,(status,body);return body
checks=[]
try:
 for order in ['default','item_name_asc','item_name_desc','sales_qty_asc','sales_qty_desc','price_asc','price_desc','updated_at_asc','updated_at_desc']:
  def value(i):
   field=order.rsplit('_',1)[0]
   return f'Archive-{i:02d}' if field=='item_name' else (None if i==24 else 0 if i==23 else (i%4+1)*1000) if field=='sales_qty' else (None if i==24 else 100+i) if field=='price' else i
  from functools import cmp_to_key
  def compare(a,b):
   if order=='default':return b-a
   av,bv=value(a),value(b)
   if av is None:return 1 if bv is not None else b-a
   if bv is None:return -1
   return ((av>bv)-(av<bv))*(1 if order.endswith('_asc') else -1) or b-a
  expected=[records[i][0] for i in sorted(range(25),key=cmp_to_key(compare))]
  pages=[get(sort_by=order,page=p,page_size=20) for p in [1,2]]
  assert all(p['total']==25 for p in pages)
  assert [r['id'] for p in pages for r in p['items']]==expected,order
 checks.append('9 global MySQL sorts: stable ties, NULL last, zero, pagination, task/recovered isolation')
 assert get(search_by='item_name',keyword='Archive-01 Archive-02',sort_by='price_desc')['total']==2
 assert get(search_by='item_id',keyword='ID-01 ID-02',sort_by='sales_qty_asc')['total']==2
 assert get(search_by='brand_raw',keyword='A',sort_by='updated_at_asc')['total']==13
 assert get(keyword='absent')['total']==0
 checks.append('existing multi-condition/name/ID/brand search combined with new sorting')
 for order in ['default','sales_qty_desc','price_asc','updated_at_asc']:
  status,body=api('/api/rules/filtered-items?'+urlencode({'clean_job_id':hidden,'sort_by':order}),user='limited');assert status==200 and body['total']==0
 assert api('/api/rules/filtered-items?sort_by=price_desc',user='denied')[0]==403
 assert api(f'/api/rules/filtered-items/{hidden_id}/recover','POST',user='limited')[0]==404
 assert api('/api/rules/filtered-items/recover-batch','POST',{'ids':[hidden_id]},user='limited')[1]['recovered']==0
 checks.append('read, single recover and batch recover preserve production category/module permissions')
 assert api(f'/api/rules/filtered-items/{records[22][0]}/recover','POST')[1]=={'recovered':1}
 assert api(f'/api/rules/filtered-items/{records[22][0]}/recover','POST')[0]==404
 assert api('/api/rules/filtered-items/recover-batch','POST',{'ids':[records[21][0],records[22][0]]})[1]=={'recovered':1}
 assert get(sort_by='sales_qty_desc')['total']==23
 with SessionLocal() as db:
  for i in [21,22]:
   raw=db.get(RawDataRecord,records[i][1]);clean=db.query(CleanedDataRecord).filter_by(raw_data_id=raw.id,clean_job_id=main).one();assert clean.sales_qty==raw.sales_qty and clean.price==raw.price and clean.is_recovered==1
  assert db.get(FilteredItem,hidden_id).is_recovered==0
  assert db.query(MatchResult).count()==0
 checks.append('single/batch recovery exact once, quantities/price unchanged, no automatic match, no hidden writes')
 print(json.dumps({'status':'passed','database':'isolated MySQL8 strict mode','checks':checks},ensure_ascii=False))
finally:server.should_exit=True
