"""Disposable real service, current built frontend, isolated DBs and accounts."""
import os,sys,tempfile,json,socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/sales-amount-sort-20261214'))).resolve()
OUT.mkdir(parents=True, exist_ok=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-amount-browser-'))
with socket.socket() as s:s.bind(('127.0.0.1',0));PORT=s.getsockname()[1]
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='temporary-sales-qa')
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
# New amount sorting uses portable IS NULL expressions without this adapter.
from sqlalchemy import event
import re
@event.listens_for(engine, 'before_cursor_execute', retval=True)
def sqlite_legacy_isnull(conn,cursor,statement,parameters,context,executemany):
    return re.sub(r'isnull\((\w+\.\w+)\)',r'(\1 IS NULL)',statement,flags=re.I),parameters
ids={'rows':{},'archive':[]}
with SessionLocal() as db:
    for name,admin,perms,cats in [('amount_admin',1,['processing_workbench','product_management'],[]),('amount_limited',0,['processing_workbench'],['camera']),('amount_denied',0,['product_management'],['camera'])]:
        db.add(User(username=name,name=name,is_admin=admin,is_active=1,permissions=perms,category_permissions=cats,hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='camera',name='摄像头'),Category(code='tablet',name='平板'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),BrandRecord(brand_code='QA',brand_name='QA',status='active')])
    model=ModelRecord(brand_code='QA',brand_name='QA',model_code='AMOUNT',category_code='camera',status='active');db.add(model);db.flush();ids['model']=model.id
    db.add(MatchRule(keyword='AMOUNT',model_id=model.id,match_type='contains',priority=1,is_active=1))
    for key,cat in [('main','camera'),('other','camera'),('hidden','tablet')]:
        up=UploadFileRecord(filename=f'amount-{key}.csv',platform='jd',status='done',month_range='202612',country_code='CN');db.add(up);db.flush()
        job=CleanJobRecord(task_name='销额排序验收-'+key,file_ids=[up.id],category_code=cat,dispatch_category_code=cat,platform='jd',status='reviewing',source_scope={'months':[202612]},rules={'dedup':True},row_duplicated=0);db.add(job);db.flush();ids[key+'_job']=job.id
        def raw(title,i,amount):
            r=RawDataRecord(file_id=up.id,country_code='CN',platform='jd',month=202612,week_of_month=0,item_id=f'{key}-{title}',item_name=title,brand_raw='QA',sales_qty=100-i,sales_amount=amount,price=200-i,ref_price=200-i)
            db.add(r);db.flush();db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=r.id,category_code=cat,platform='jd'));return r
        amounts=[100.12,0,100.12,None,-2.5,999999999999.99]+[float(i)+.25 for i in range(6,26)] if key=='main' else [700,900,800]
        ids['rows'][key]=[]
        for i,amount in enumerate(amounts):
            r=raw(f'AMOUNT-{key}-{i:02d}',i,amount)
            db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=r.id,item_name=r.item_name,sales_qty=r.sales_qty,sales_amount=amount,price=r.price,brand_std='QA',corrected_sales_amount=1))
            mr=MatchResult(clean_job_id=job.id,raw_data_id=r.id,model_id=model.id,match_status='pending',brand_identified=1);db.add(mr);db.flush();db.add(MatchResultCandidate(match_result_id=mr.id,model_id=model.id,match_source='s1',rank=1,score=90))
            ids['rows'][key].append({'id':mr.id,'raw_id':r.id,'title':r.item_name,'amount':amount,'qty':r.sales_qty,'price':r.price})
            if key=='main':
                f=raw(f'FILTER-AMOUNT-{i:02d}',i,amount);fi=FilteredItem(clean_job_id=job.id,raw_data_id=f.id,matched_reason='金额排序测试',matched_keyword='测试');db.add(fi);db.flush();ids['archive'].append({'id':fi.id,'raw_id':f.id,'title':f.item_name,'amount':amount,'qty':f.sales_qty,'price':f.price})
        if key=='main':
            ids['batch']=[]
            for i,amount in enumerate([30,80,50]):
                r=raw(f'BATCH-AMOUNT-{i}',i,amount);db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=r.id,item_name=r.item_name,sales_amount=amount,sales_qty=r.sales_qty,price=r.price,brand_std='QA'))
                mr=MatchResult(clean_job_id=job.id,raw_data_id=r.id,model_id=model.id,match_status='text_only',brand_identified=1);db.add(mr);db.flush();db.add(MatchResultCandidate(match_result_id=mr.id,model_id=model.id,match_source='s1',rank=1,score=90));ids['batch'].append(mr.id)
        db.flush();job.row_in=db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count();job.row_out=db.query(CleanedDataRecord).filter_by(clean_job_id=job.id).count();job.row_filtered=db.query(FilteredItem).filter_by(clean_job_id=job.id,is_recovered=0).count()
    db.commit()
DIST=Path(os.environ.get('QA_DIST',OUT/'dist'))
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
info={'pid':os.getpid(),'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'ids':ids,'differences':['隔离SQLite主库及分析库，未使用正式MySQL','仅为已有ISNULL排序语法提供等价SQLite适配，新销售额排序无需适配','测试账号PBKDF2哈希，关闭外部LLM、翻译、worker和统计预热；业务路由与鉴权使用真实应用']}
(OUT/'environment.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
import sqlite3
with sqlite3.connect(RUNTIME/'main.db') as c:
    c.row_factory=sqlite3.Row
    snapshot={t:[dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY id')] for t in ['raw_data','cleaned_data','filtered_items','match_results','clean_jobs']}
(OUT/'data-before.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
