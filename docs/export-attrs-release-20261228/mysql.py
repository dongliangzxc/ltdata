"""Exercise real HTTP, queue and download checks only on the isolated MySQL container."""
import json
import threading
import time
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
import uvicorn
from openpyxl import load_workbook

from app.core.config import settings
from app.models.database import Base, SessionLocal, engine
from app.models import schemas as s
from app.main import app
from app.core.security import create_access_token

assert engine.url.database == 'attrs_qa' and engine.url.host.startswith('export-attrs-db-')
assert settings.EXPORT_DIR == '/tmp/qa-exports'
Path(settings.EXPORT_DIR).mkdir(exist_ok=True, parents=True)
Base.metadata.create_all(engine)
with SessionLocal() as db:
    db.add_all([s.User(username=name, is_admin=int(name == 'first'), permissions=['product_management'],
                       category_permissions=[cat], hashed_password='no-login', is_active=1)
                for name, cat in [('first','camera'), ('second','camera'), ('other','tablet')]])
    db.add(s.Category(code='camera',name='摄像头'))
    up=s.UploadFileRecord(filename='qa.csv',platform='jd',month_range='202611',status='done')
    db.add(up)
    db.flush()
    model=s.ModelRecord(category_code='camera',brand_code='QA',model_name='待补型号',model_code='QA',series='QA')
    db.add(model)
    db.flush()
    tasks=[]
    for week in (0,202646):
        task=s.CleanJobRecord(status='reviewing',category_code='camera',platform='jd',
                              source_scope={'months':[202611]},week_of_month=week)
        db.add(task)
        db.flush()
        tasks.append(task.id)
        raw=s.RawDataRecord(file_id=up.id,month=202611,week_of_month=week,item_id='sku',platform='jd',sales_qty=18)
        db.add(raw)
        db.flush()
        mr=s.MatchResult(clean_job_id=task.id,raw_data_id=raw.id,match_status='attrs_pending',
                         model_id=model.id,brand_identified=1)
        db.add(mr)
        db.flush()
        if not week:
            row_id=mr.id
    db.commit()

server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18365,lifespan='off',log_level='warning'))
thread=threading.Thread(target=server.run,daemon=True)
thread.start()
for _ in range(150):
    if server.started:
        break
    time.sleep(.1)
assert server.started

def call(user='first', route='', data=None, expected=200):
    headers={'Authorization': 'Bearer '+create_access_token(user)} if user else {}
    if data is not None:
        headers['Content-Type']='application/json'
        data=json.dumps(data).encode()
    request=Request('http://127.0.0.1:18365/api/export'+route,headers=headers,data=data)
    try:
        with urlopen(request,timeout=30) as r:
            assert r.status==expected,(r.status,expected)
            return r.read()
    except HTTPError as e:
        assert e.code==expected,(e.code,expected,e.read()[:180])
payload={'clean_job_id':tasks[0]}
call('other',data=payload,expected=403)
call(data={'clean_job_id':tasks[1]},expected=409)
call(data={'months':[202611],'category_code':'camera','platforms':['jd']},expected=409)
jid=json.loads(call(data=payload))['job_id']
for _ in range(200):
    job=json.loads(call(route='/jobs/'+str(jid)))
    if job['status'] in ('done','error'):
        break
    time.sleep(.1)
assert job['status']=='done' and job['rows']==0,job.get('error_msg')
path='/download/'+job['token']
call(None,path,expected=401)
call('other',path,expected=403)
wb=load_workbook(BytesIO(call('second',path)),read_only=True)
assert wb.sheetnames==['待补型号属性']
headers,row=list(wb.active.values)
values=dict(zip(headers,row))
assert values['月']==202611 and values['销量']==18 and values['宝贝ID']=='sku'
with SessionLocal() as db:
    assert db.get(s.MatchResult,row_id).match_status=='attrs_pending'
    assert db.query(s.ExportDownload).count()==1
    db.get(s.MatchResult,row_id).match_status='disputed'
    db.commit()
call(route=path,expected=409)
call(data=payload,expected=409)
server.should_exit=True
thread.join(10)
print('MYSQL_ATTRS_OK monthly workbook, review status, weekly + filtered guards, history, dispute and permissions')
