"""Real application, disposable SQLite DB/files/accounts, built current UI."""
import json, os, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/dispatch-coverage-20261213'))); OUT.mkdir(parents=True,exist_ok=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-coverage-')); PORT=int(os.environ.get('QA_PORT','8123'))
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),SECRET_KEY='isolated-coverage-only',CLEAN_BACKGROUND_ENABLED='false',LLM_ENABLED='false',TRANSLATION_ENABLED='false',OPENCODE_API_KEY='')
sys.path.insert(0,str(ROOT/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import Category,Country,User,UploadFileRecord,RawDataRecord,DispatchBatch,DispatchItem,DispatchRule
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:c.exec_driver_sql('PRAGMA journal_mode=WAL')
ids={}
with SessionLocal() as db:
 for name,admin,perms,cats in [('coverage_admin',1,[],[]),('coverage_limited',0,['data_management','processing_workbench'],['headphone']),('coverage_denied',0,[],['headphone'])]:
  db.add(User(username=name,name=name,hashed_password=security.hash_password('LocalAudit123!'),is_admin=admin,is_active=1,permissions=perms,category_permissions=cats,dispatch_export_categories=['headphone']))
 db.add_all([Category(code='headphone',name='耳机'),Category(code='speaker',name='音箱'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1)])
 rule=DispatchRule(category_code='headphone',platform=None,field='item_name',match_type='contains',value='耳机',priority=1,is_active=1)
 empty=DispatchRule(category_code='headphone',platform=None,field='item_name',match_type='contains',value='无命中',priority=2,is_active=1)
 speaker=DispatchRule(category_code='speaker',platform=None,field='item_name',match_type='contains',value='音箱',priority=1,is_active=1)
 db.add_all([rule,empty,speaker]);db.flush();ids.update(rule=rule.id,empty=empty.id,speaker=speaker.id)
 for month,n in [(202509,1),(202510,1),(202511,2),(202512,3),(202601,4)]:
  for platform in ['JD','tmall']:
   f=UploadFileRecord(filename=f'coverage-{month}-{platform}.xlsx',platform=platform,row_count=n,status='done');db.add(f);db.flush()
   batch=DispatchBatch(file_id=f.id,status='done',total_rows=n,dispatched_rows=n,unmatched_rows=0);db.add(batch);db.flush()
   for i in range(n):
    raw=RawDataRecord(file_id=f.id,month=month,platform=platform,week_of_month=0,item_id=f'{f.id}-{i}',item_name='验收耳机',sales_qty=10 if platform=='JD' else 100,price=10,sales_amount=100);db.add(raw);db.flush()
    db.add(DispatchItem(batch_id=batch.id,raw_data_id=raw.id,category_code='headphone',matched_rule_id=rule.id))
   if month==202601 and platform=='JD':ids['current_file']=f.id;ids['current_batch']=batch.id
 # Weekly data must never leak into monthly totals; historical same week = monthly aggregate.
 for month in [202512,202601]:
  f=UploadFileRecord(filename=f'coverage-week-{month}.xlsx',platform='jd',status='done',period_type='week',row_count=2);db.add(f);db.flush()
  b=DispatchBatch(file_id=f.id,status='done',total_rows=2,dispatched_rows=2,unmatched_rows=0);db.add(b);db.flush()
  for week in [1,2]:
   raw=RawDataRecord(file_id=f.id,month=month,platform='jd',week_of_month=week,item_id=f'week-{month}-{week}',item_name='周度耳机',sales_qty=500);db.add(raw);db.flush();db.add(DispatchItem(batch_id=b.id,raw_data_id=raw.id,category_code='headphone',matched_rule_id=rule.id))
 # Historical no-rule dispatch to another category remains in summary.
 f=UploadFileRecord(filename='direct.xlsx',platform='jd',status='done',row_count=1);db.add(f);db.flush();b=DispatchBatch(file_id=f.id,status='done');db.add(b);db.flush()
 raw=RawDataRecord(file_id=f.id,month=202601,platform='jd',week_of_month=0,item_id='direct-speaker',item_name='直分音箱',sales_qty=999);db.add(raw);db.flush();db.add(DispatchItem(batch_id=b.id,raw_data_id=raw.id,category_code='speaker'))
 # Undistributed source data exercises 0 -> actual real dispatch transition.
 f=UploadFileRecord(filename='pending.xlsx',platform='jd',status='done',row_count=1);db.add(f);db.flush();ids['pending_file']=f.id
 db.add(RawDataRecord(file_id=f.id,month=202601,platform='jd',week_of_month=0,item_id='pending',item_name='新增耳机',sales_qty=7))
 db.commit()
DIST=OUT/'frontend-dist'
@app.middleware('http')
async def ui(request,call_next):
 if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
 p=(DIST/request.url.path.lstrip('/')).resolve()
 return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
(OUT/'environment.json').write_text(json.dumps({'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'ids':ids,'differences':['独立SQLite代替MySQL，未连接正式库','测试进程采用PBKDF2账号哈希','关闭统计预热、后台清洗、翻译及LLM；真实API和导出线程执行']},ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
