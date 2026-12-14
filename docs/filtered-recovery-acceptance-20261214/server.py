"""Disposable real app + built frontend; no business/production connections."""
import os, sys, tempfile, json, socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/filtered-recovery-20261214'));OUT.mkdir(parents=True,exist_ok=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-filtered-recovery-'))
with socket.socket() as s:s.bind(('127.0.0.1',0));PORT=s.getsockname()[1]
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='true',TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='disposable-recovery-qa')
sys.path.insert(0,str(os.environ.get('QA_BACKEND',ROOT/'backend')))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import *
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:c.exec_driver_sql('PRAGMA journal_mode=WAL')
ids={'filtered':[], 'manual':[]}
with SessionLocal() as db:
    for username,admin,perms,cats in [('recovery_admin',1,['processing_workbench','product_management'],[]),('recovery_limited',0,['processing_workbench'],['camera']),('recovery_denied',0,['product_management'],['camera'])]:
        db.add(User(username=username,name=username,is_admin=admin,is_active=1,permissions=perms,category_permissions=cats,hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='camera',name='摄像头'),Category(code='tablet',name='平板'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1)])
    db.add(BrandRecord(brand_code='QA',brand_name='QA',status='active'))
    model=ModelRecord(brand_code='QA',brand_name='QA',category_code='camera',model_code='R100',model_name='恢复测试型号',status='active');db.add(model);db.flush();ids['model']=model.id
    db.add_all([MatchRule(keyword='RESTORE',model_id=model.id,match_type='contains',priority=1,is_active=1),MetadataSpec(category_code='camera',spec_name='清晰度',spec_type='text',required=1),ModelSpec(model_id=model.id,spec_name='清晰度',spec_value='4K'),AttrRule(category_code='camera',keyword='RESTORE',attr_name='使用环境',attr_value='室内',match_type='contains',priority=1,is_active=1)])
    jobs={}
    for key,cat,status in [('main','camera','reviewing'),('hidden','tablet','reviewing'),('busy','camera','queued'),('broken','camera','reviewing'),('delivery','camera','reviewing')]:
        up=UploadFileRecord(filename=f'recovery-{key}.csv',platform='jd',status='done',month_range='202612',row_count=30,country_code='CN');db.add(up);db.flush()
        job=CleanJobRecord(task_name='恢复验收-'+key,file_ids=[up.id],category_code=cat,dispatch_category_code=cat,platform='jd',status=status,source_scope={'months':[202612]},rules={'dedup':True},row_duplicated=0);db.add(job);db.flush();jobs[key]=(job,up);ids[key+'_job']=job.id
        if key in ['busy','broken']:job.platform='douyin' if key=='busy' else 'tmall'
    def raw_for(key,title,i):
        job,up=jobs[key];raw=RawDataRecord(file_id=up.id,country_code='CN',platform='jd',month=202612,week='2026-W50',week_of_month=2,item_id=f'{key}-{i}',item_name=title,brand_raw='QA' if 'RESTORE' in title else None,sales_qty=0 if i==2 else None if i==3 else 10,sales_amount=None if i==3 else 200,price=None if i==3 else 20,category_lv0='数码')
        db.add(raw);db.flush();db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code=job.category_code,platform='jd'));return raw
    for i in range(24):
        title=f'RESTORE-{i:02d}' if i not in [1,2,3] else f'未知商品-{i:02d}'
        raw=raw_for('main',title,i);fi=FilteredItem(clean_job_id=ids['main_job'],raw_data_id=raw.id,matched_keyword='儿童1',matched_reason='商品名称不包含儿童',intervention_rule_name='儿童过滤');db.add(fi);db.flush()
        ids['filtered'].append({'id':fi.id,'raw_id':raw.id,'title':title})
        if i==4:db.add(CleanedDataRecord(clean_job_id=ids['main_job'],raw_data_id=raw.id,item_name=title,brand_std='QA',sales_qty=10,price=20,corrected_sales_qty=22))
    for key,title in [('hidden','PRIVATE-FILTER'),('busy','BUSY-RESTORE'),('broken','BROKEN-RESTORE'),('delivery','RESTORE-delivery')]:
        raw=raw_for(key,title,0);fi=FilteredItem(clean_job_id=ids[key+'_job'],raw_data_id=raw.id);db.add(fi);db.flush();ids[key+'_filtered']=fi.id
        if key=='broken':fi.raw_data_id=999999
        if key=='delivery':
            raw.month=202611;raw.week=None;raw.week_of_month=0
            jobs[key][0].source_scope={'months':[202611]};jobs[key][1].month_range='202611'
    for i,status in enumerate(['confirmed','ignored','excluded']):
        raw=raw_for('main',f'人工保留-{status}',30+i)
        db.add(CleanedDataRecord(clean_job_id=ids['main_job'],raw_data_id=raw.id,item_name=raw.item_name,sales_qty=10,price=20,brand_std='QA'))
        mr=MatchResult(clean_job_id=ids['main_job'],raw_data_id=raw.id,match_status=status,model_id=model.id,matched_by='manual',brand_identified=1,review_note='原人工备注',prev_match_status='matched',prev_model_id=model.id);db.add(mr);db.flush();db.add_all([MatchResultAttr(match_result_id=mr.id,attr_name='保留属性',attr_value='保留'),MatchResultExtraValue(match_result_id=mr.id,field_key='flag',field_value='人工保留',source='manual')]);ids['manual'].append({'id':mr.id,'raw_id':raw.id,'title':raw.item_name,'status':status})
    raw=raw_for('main','RESTORE-legacy-recovered',40);db.add(CleanedDataRecord(clean_job_id=ids['main_job'],raw_data_id=raw.id,item_name=raw.item_name,brand_std='QA',sales_qty=10,price=20));db.add(FilteredItem(clean_job_id=ids['main_job'],raw_data_id=raw.id,is_recovered=1));ids['legacy_raw']=raw.id
    # One new dispatched row exercises append AFTER archive recovery during R07.
    job,up=jobs['main']
    batch=DispatchBatch(file_id=up.id,status='done');db.add(batch);db.flush()
    appended=RawDataRecord(file_id=up.id,country_code='CN',platform='jd',month=202612,week_of_month=0,item_id='append-after-recovery',item_name='RESTORE-appended',brand_raw='QA',sales_qty=2,sales_amount=40,price=20)
    db.add(appended);db.flush();db.add(DispatchItem(batch_id=batch.id,raw_data_id=appended.id,category_code='camera'));ids['appended_raw']=appended.id
    for key,(job,up) in jobs.items():
        db.flush();job.row_in=db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count();job.row_out=db.query(CleanedDataRecord).filter_by(clean_job_id=job.id).count();job.row_filtered=db.query(FilteredItem).filter_by(clean_job_id=job.id,is_recovered=0).count()
    db.commit()
DIST=Path(os.environ.get('QA_DIST',OUT/'dist'))
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
info={'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'ids':ids,'differences':['隔离SQLite主库和分析库（正式MySQL）；不证明MySQL真实锁并发','测试账号PBKDF2哈希；关闭翻译、LLM和统计预热，独立后台worker使用真实队列与清洗执行器']}
(OUT/'environment.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
import sqlite3
with sqlite3.connect(RUNTIME/'main.db') as c:
    c.row_factory=sqlite3.Row
    before={t:[dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY id')] for t in ['raw_data','cleaned_data','filtered_items','match_results','match_result_attrs','match_result_extra_values','clean_jobs']}
(OUT/'data-before.json').write_text(json.dumps(before,ensure_ascii=False,indent=2))
import threading
from app.services.clean_task_queue import run_worker
threading.Thread(target=run_worker,args=(threading.Event(),),daemon=True).start()
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
