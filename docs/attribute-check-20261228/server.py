"""Disposable real service, current built frontend, isolated DBs and accounts."""
import os,sys,tempfile,json,socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/attribute-check-20261228'))).resolve()
OUT.mkdir(parents=True, exist_ok=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-lock-browser-'))
with socket.socket() as s:s.bind(('127.0.0.1',0));PORT=s.getsockname()[1]
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='temporary-lock-qa')
sys.path.insert(0,str(ROOT/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import *
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from app.services.data_cleaner import run_clean
from app.services.matcher import run_match
from fastapi.responses import FileResponse
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
# Only old MySQL ISNULL() expressions require a SQL syntax adapter on SQLite.
from sqlalchemy import event
import re
@event.listens_for(engine, 'before_cursor_execute', retval=True)
def sqlite_legacy_isnull(conn,cursor,statement,parameters,context,executemany):
    return re.sub(r'isnull\((\w+\.\w+)\)',r'(\1 IS NULL)',statement,flags=re.I),parameters
ids={'rows':{},'archive':[]}
with SessionLocal() as db:
    for name,admin,perms,cats in [('lock_admin',1,['processing_workbench','product_management'],[]),('lock_limited',0,['processing_workbench'],['smart_lock']),('lock_denied',0,['product_management'],['smart_lock'])]:
        db.add(User(username=name,name=name,is_admin=admin,is_active=1,permissions=perms,category_permissions=cats,hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='smart_lock',name='智能门锁'),Category(code='tablet',name='平板'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),BrandRecord(brand_code='QA',brand_name='QA',status='active')])
    model=ModelRecord(brand_code='QA',brand_name='QA',model_code='LOCK-A',category_code='smart_lock',status='active');db.add(model);db.flush();ids['model']=model.id
    for i,(field,options,value) in enumerate([('静脉','掌静脉,指静脉','掌静脉'),('指静脉开锁','支持,不支持','支持'),('掌静脉开锁','支持,不支持','不支持')]):
        db.add(MetadataSpec(category_code='smart_lock',spec_name=field,required=1,spec_type='enum',spec_values=options,sort_order=i))
        db.add(ModelSpec(model_id=model.id,spec_name=field,spec_value=value))
    m2=ModelRecord(brand_code='QA',category_code='smart_lock',model_code='LOCK-B',status='active')
    db.add(m2); db.flush()
    for name,value in [('静脉','指静脉'),('掌静脉开锁','不支持'),('指静脉开锁','支持')]:
        db.add(ModelSpec(model_id=m2.id,spec_name=name,spec_value=value))
    for key,cat,month,n in [('main','smart_lock',202612,21),('next','smart_lock',202701,2),('later','smart_lock',202702,1),('hidden','tablet',202612,1)]:
        up=UploadFileRecord(filename=f'{key}.csv',platform='jd',status='done',month_range=str(month),country_code='CN')
        db.add(up);db.flush()
        job=CleanJobRecord(task_name='门锁检查-'+key,file_ids=[up.id],category_code=cat,dispatch_category_code=cat,platform='jd',status='reviewing',source_scope={'months':[month]},rules={'dedup':True},row_duplicated=0,row_in=n,row_out=n)
        db.add(job);db.flush();ids[key+'_job']=job.id
        ids['rows'][key]=[]
        for i in range(n):
            code=str((4000 if key=='hidden' else 1000)+i)
            fields=dict(country_code='CN',platform='jd',month=month,week_of_month=0,item_id=code,item_url='https://item.jd.com/'+code+'.html',item_name=f'门锁样本-{i:02d}',brand_raw='QA',sales_qty=100-i,sales_amount=500,price=100,ref_price=100)
            r=RawDataRecord(file_id=up.id,**fields)
            db.add(r);db.flush()
            db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=r.id,category_code=cat,platform='jd'))
            db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=r.id,**fields))
            mr=MatchResult(clean_job_id=job.id,raw_data_id=r.id,model_id=model.id if key=='main' else None,match_status='matched' if key=='main' else 'pending',match_source='s1',brand_identified=1)
            db.add(mr);db.flush()
            ids['rows'][key].append(mr.id)
    db.add(HistoricalMapping(platform='jd', item_id='1000', item_name='历史锁', item_name_norm='历史锁',year=2026,month_num=12,month='2026-12',category_code='smart_lock',raw_payload={},match_key_type='item_id',model_id=m2.id))
    db.commit()
DIST=Path(os.environ.get('QA_DIST',OUT/'dist'))
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
info={'pid':os.getpid(),'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'ids':ids,'differences':['隔离SQLite主库及分析库，未使用正式MySQL','仅为已有ISNULL排序语法提供等价SQLite适配','测试账号PBKDF2哈希，关闭外部LLM、翻译、worker和统计预热；业务路由与鉴权使用真实应用']}
(OUT/'environment.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
import sqlite3
with sqlite3.connect(RUNTIME/'main.db') as c:
    c.row_factory=sqlite3.Row
    snapshot={t:[dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY id')] for t in ['raw_data','cleaned_data','filtered_items','match_results','clean_jobs']}
(OUT/'data-before.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
