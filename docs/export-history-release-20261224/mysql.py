"""Run in an isolated disposable MySQL network only. No real accounts or files."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import threading
import time
from urllib.request import urlopen, Request
from urllib.error import HTTPError
import json

import uvicorn
from openpyxl import Workbook
from sqlalchemy import inspect, text
from app.core.config import settings
from app.models.database import engine, Base, SessionLocal
from app.models import schemas as s
from app.main import app
from app.core.security import create_access_token

assert engine.url.database == 'history_qa' and engine.url.host.startswith('export-history-db-')
assert settings.EXPORT_DIR == '/tmp/qa-exports'
Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name != 'export_downloads'])
assert not inspect(engine).has_table('export_downloads')
with SessionLocal() as db:
    db.add_all([s.User(username=user, is_admin=int(user=='first'), category_permissions=[category],
                       permissions=['product_management'], hashed_password='no-login', is_active=1)
                for user,category in [('first','camera'),('second','camera'),('other','tablet')]])
    db.add(s.Category(code='camera',name='摄像头'))
    task = s.CleanJobRecord(status='done',category_code='camera',platform='jd',source_scope={'months':[202611]})
    db.add(task)
    db.flush()
    job = s.ExportJob(clean_job_id=task.id, filename='history.xlsx', token='sample', status='done')
    db.add(job)
    db.commit()
    job_id = job.id
def alembic(*args):
    subprocess.run(['alembic',*args],check=True)
alembic('stamp','sales_coeff_14_4')
alembic('upgrade','export_downloads_20261224')
assert inspect(engine).has_table('export_downloads')
alembic('downgrade','sales_coeff_14_4')
assert not inspect(engine).has_table('export_downloads')
alembic('upgrade','head')
with SessionLocal() as db:
    assert db.get(s.ExportJob, job_id).filename == 'history.xlsx'
    assert db.execute(text('SELECT version_num FROM alembic_version')).scalar_one() == 'export_downloads_20261224'
path = Path(settings.EXPORT_DIR)/'sample_history.xlsx'
path.parent.mkdir(exist_ok=True,parents=True)
workbook = Workbook()
workbook.active.append(['产品系列','型号','调整后价格'])
workbook.save(path)
server = uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18365,lifespan='off',log_level='warning'))
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
for _ in range(100):
    if server.started:
        break
    time.sleep(.1)
assert server.started
def get(user,route='download/sample'):
    headers = {'Authorization': 'Bearer '+create_access_token(user)} if user else {}
    try:
        with urlopen(Request('http://127.0.0.1:18365/api/export/'+route,headers=headers),timeout=25) as r:
            return r.status,r.read()
    except HTTPError as exc:
        return exc.code,None
assert get(None)[0]==401 and get('other')[0]==403
assert get('other','jobs/'+str(job_id))[0]==403
assert json.loads(get('first','jobs')[1])['data'][0]['downloaders']==[]
with ThreadPoolExecutor(max_workers=3) as pool:
    for status,data in pool.map(get,['first','first','second']):
        assert status==200 and data==path.read_bytes()
row = json.loads(get('second','jobs')[1])['data'][0]
assert row['months']==[202611] and row['platforms']==['jd'] and row['category_name']=='摄像头'
assert sorted(row['downloaders'])==['first','second']
with SessionLocal() as db:
    assert db.query(s.ExportDownload).count()==2
server.should_exit=True
thread.join(10)
print('MYSQL_HISTORY_OK migration, downgrade, re-upgrade, scope, permissions, concurrent downloads')
