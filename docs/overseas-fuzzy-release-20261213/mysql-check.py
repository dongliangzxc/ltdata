"""Real HTTP headers/validation/async import against independent strict MySQL."""
import csv
import io
import json
import threading
import time
import urllib.error
import urllib.request
from decimal import Decimal
from datetime import datetime, timedelta

from jose import jwt
from sqlalchemy import text
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import ColumnTemplate, Country, Category, User, RawDataRecord
from app.core.config import settings
from app.services.overseas_templates import MAPPINGS
from app.api import stats_api
stats_api.start_progress_background_refresher = lambda: None
Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with SessionLocal() as db:
    mode = db.execute(text('SELECT @@SESSION.sql_mode')).scalar()
    assert 'STRICT_TRANS_TABLES' in mode
    db.add_all([Country(code=c,name_cn=c,currency_code=currency,region='overseas',is_active=1) for c,currency in [('US','USD'),('VN','VND'),('MY','MYR')]])
    db.add(Category(code='camera',name='监控摄像头'))
    for platform,(name,mapping) in MAPPINGS.items(): db.add(ColumnTemplate(name=name,platform=platform,mapping=mapping,is_builtin=1))
    db.add_all([User(username='fuzzy_admin',name='临时测试',hashed_password='unused',is_admin=1,is_active=1),User(username='fuzzy_limited',name='临时受限',hashed_password='unused',is_admin=0,is_active=1,permissions=[])])
    db.commit()
from app.main import app
import uvicorn
server = uvicorn.Server(uvicorn.Config(app,host='0.0.0.0',port=8099,log_level='warning'))
threading.Thread(target=server.run,daemon=True).start()
for _ in range(100):
    if server.started: break
    time.sleep(.1)
assert server.started

def token(username): return jwt.encode({'sub':username,'exp':datetime.utcnow()+timedelta(minutes=10)},settings.SECRET_KEY,algorithm='HS256')
admin = token('fuzzy_admin')
def request(path, body=None, content='application/json', auth=admin):
    headers={'Content-Type':content}
    if auth: headers['Authorization']='Bearer '+auth
    req=urllib.request.Request('http://127.0.0.1:8099'+path,data=body,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=30) as response:return response.status,json.load(response)
    except urllib.error.HTTPError as error:return error.code,json.load(error)
def post(path,payload):return request(path,json.dumps(payload).encode())
def source(platform,country,item,price,amount):
    mapping=MAPPINGS[platform][1]
    columns=['当地价格 / '+country if field=='price' else 'USD月销售额【原币】' if field=='sales_amount' else col for col,field in mapping.items()]
    values=dict(item_id=item,item_name='验收摄像头',item_image='',item_url='https://example.test/'+item,brand_raw='原始品牌',price=price,sales_qty=10,sales_amount=amount)
    stream=io.StringIO(newline='');writer=csv.writer(stream)
    if platform=='amazon':writer.writerows([['任意标题'],[],['说明']])
    writer.writerow(columns);writer.writerow([values[field] for field in mapping.values()])
    boundary='TemporaryFuzzyMultipart';name=f'202609_{platform}_{country}_监控摄像头.csv'
    data=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: text/csv\r\n\r\n'.encode()+stream.getvalue().encode('utf-8-sig')+f'\r\n--{boundary}--\r\n'.encode())
    return data,'multipart/form-data; boundary='+boundary

def import_file(data,content):
    status,headers=request('/api/upload/headers',data,content);assert status==200,(status,headers)
    mapping=headers['suggested_template']['mapping'];assert headers['match_score']==100
    payload=dict(temp_file_id=headers['temp_file_id'],mapping=mapping,template_id=headers['suggested_template']['id'],quality_reviewed=True)
    status,report=post('/api/upload/validate',payload);assert status==200 and report['issue_count']==0,(status,report)
    status,result=post('/api/upload/confirm',payload);assert status==202,(status,result)
    for _ in range(200):
        status,job=request('/api/upload/confirm/jobs/'+str(result['job_id']))
        assert status==200 and job['status']!='error',job
        if job['status']=='done':return job
        time.sleep(.1)
    raise AssertionError('async upload timed out')
checks=[]
for platform,country,item,price,amount in [('shopee','VN','000123',0,'1234567.89'),('amazon','US','B0FUZZY',99.5,995),('shopee','MY','000456','.01','.02')]:
    data,content=source(platform,country,item,price,amount)
    result=import_file(data,content);assert result['inserted']==1
    repeat=import_file(data,content);assert repeat['inserted']==0 and repeat['skipped']==1
    with SessionLocal() as db:
        row=db.query(RawDataRecord).filter_by(item_id=item).one()
        assert row.country_code==country and row.price==Decimal(str(price)) and row.sales_amount==Decimal(str(amount))
        assert row.brand_raw=='原始品牌'
    checks.append(platform+'/'+country+': fuzzy recommendation, validation, async insert, repeat dedup and original currency SQL')
assert request('/api/upload/files',auth=None)[0]==401
assert request('/api/upload/templates',auth=token('fuzzy_limited'))[0]==403
with SessionLocal() as db:assert db.query(RawDataRecord).count()==3
checks.append('anonymous 401 and limited 403; raw rows remain 3')
print(json.dumps({'status':'passed','strict_mysql':True,'checks':checks,'business_production_writes':0},ensure_ascii=False))
server.should_exit=True
