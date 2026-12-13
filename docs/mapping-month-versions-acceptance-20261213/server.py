"""Real app on disposable SQLite DBs and file directories; no production writes."""
import os, sys, json, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/mapping-previous-month-20261213')));OUT.mkdir(parents=True,exist_ok=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-mapping-month-qa-'))
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false',LLM_ENABLED='false',SECRET_KEY='local-disposable-mapping-audit')
sys.path.insert(0,str(ROOT/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import *
from app.services.matcher import run_match
from fastapi.responses import FileResponse
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as conn:conn.exec_driver_sql('PRAGMA journal_mode=WAL')
with SessionLocal() as db:
    for name,admin,permissions,categories in [('audit_admin',1,[],[]),('audit_operator',0,['processing_workbench','data_management'],['headphone']),('audit_workbench_only',0,['processing_workbench'],['headphone']),('audit_denied',0,['data_management'],['headphone'])]:
        db.add(User(username=name,name=name,hashed_password=security.hash_password('LocalAudit123!'),is_admin=admin,is_active=1,permissions=permissions,category_permissions=categories))
    db.add_all([Category(code='headphone',name='耳机'),Category(code='camera',name='监控摄像头'),Country(code='CN',name_cn='中国',currency_code='CNY',is_active=1)])
    model=ModelRecord(category_code='headphone',brand_code='AUDIT',brand_name='验收品牌',model_code='AUDIT-X9000',model_name='验收型号',status='active');db.add(model);db.flush()
    for item,y,m in [('11001',2026,9),('11002',2026,10),('11003',2026,11),('11004',2026,12),('11005',None,None)]:
        db.add(ItemUrlMapping(platform='jd',item_id=item,item_url=f'https://item.jd.com/{item}.html',model_id=model.id,brand_code='AUDIT',category_code='headphone',data_year=y,data_month=m))
    for i in range(24):db.add(ItemUrlMapping(platform='jd',item_id=str(12000+i),model_id=model.id,brand_code='AUDIT',category_code='headphone',data_year=2026,data_month=10))
    db.add(ItemUrlMapping(platform='jd',item_id='foreign',brand_code='FOREIGN',category_code='camera',data_year=2026,data_month=10))
    jobs={}
    for name,months in [('november',[202611]),('december',[202612]),('mixed',[202611,202612]),('weekly',[202611])]:
        file=UploadFileRecord(filename=f'{name}.xlsx',platform='jd',row_count=len(months),status='done');db.add(file);db.flush()
        job=CleanJobRecord(file_ids=[file.id],category_code='headphone',dispatch_category_code='headphone',platform='jd',status='failed',row_in=len(months),row_out=len(months),source_scope={'months':months});db.add(job);db.flush();jobs[name]=job.id
        for month in months:
            raw=RawDataRecord(file_id=file.id,platform='jd',country_code='CN',item_id=f'raw-{name}-{month}',item_url='https://item.jd.com/11002.html',item_name=f'无可识别标题 {name} {month}',brand_raw='unknown',month=month,week_of_month=2 if name=='weekly' else 0,price=100,sales_qty=1,sales_amount=100)
            db.add(raw);db.flush();db.add(CleanedDataRecord(raw_data_id=raw.id,clean_job_id=job.id,platform='jd',item_id=raw.item_id,item_url=raw.item_url,item_name=raw.item_name,brand_raw=raw.brand_raw,month=month,week_of_month=raw.week_of_month,price=100,sales_qty=1,sales_amount=100))
        db.flush()
    db.commit()
    for job in jobs.values():run_match(db,job)
with SessionLocal() as db:
    august=ModelRecord(category_code='headphone',brand_code='AUDIT',brand_name='验收品牌',model_code='AUDIT-AUG9000',status='active')
    may=ModelRecord(category_code='headphone',brand_code='AUDIT',brand_name='验收品牌',model_code='AUDIT-MAY9000',status='active')
    db.add_all([august,may]);db.flush();version_models={'august':august.id,'may':may.id};version_jobs={}
    for name,month,item in [('september',202609,'19500'),('june',202606,'19500'),('fallback',202611,'19510')]:
        f=UploadFileRecord(filename=name+'-monthly.xlsx',platform='jd',row_count=1,status='done');db.add(f);db.flush()
        j=CleanJobRecord(file_ids=[f.id],rules={'dedup':True},category_code='headphone',dispatch_category_code='headphone',platform='jd',status='failed',row_in=1,row_out=1,source_scope={'months':[month]});db.add(j);db.flush();version_jobs[name]=j.id
        raw=RawDataRecord(file_id=f.id,platform='jd',country_code='CN',item_id=item,item_url='https://item.jd.com/'+item+'.html',item_name='无可识别的月度商品',brand_raw='unknown',month=month,week_of_month=0,price=100,sales_qty=1,sales_amount=100);db.add(raw);db.flush()
        db.add(CleanedDataRecord(raw_data_id=raw.id,clean_job_id=j.id,platform='jd',item_id=item,item_url=raw.item_url,item_name=raw.item_name,brand_raw='unknown',month=month,week_of_month=0,price=100,sales_qty=1,sales_amount=100))
    db.commit()
    for job in version_jobs.values():run_match(db,job)
with SessionLocal() as db:
    old=ModelRecord(category_code='camera',brand_code='BATCH',model_code='CAMERA-OLD9000',status='active')
    target=ModelRecord(category_code='camera',brand_code='BATCH',model_code='CAMERA-BATCH9000',status='active')
    db.add_all([old,target]);db.flush();batch_model=target.id
    f=UploadFileRecord(filename='batch-months.xlsx',platform='jd',row_count=2,status='done');db.add(f);db.flush()
    j=CleanJobRecord(file_ids=[f.id],category_code='camera',dispatch_category_code='camera',platform='jd',status='reviewing',row_in=2,row_out=2,source_scope={'months':[202609,202606]});db.add(j);db.flush();batch_job=j.id
    for month in [202609,202606]:
        raw=RawDataRecord(file_id=f.id,platform='jd',item_id='19520',item_url='https://item.jd.com/19520.html',item_name='批量核对月度商品',brand_raw='BATCH',month=month,price=100,sales_qty=1,sales_amount=100);db.add(raw);db.flush()
        mr=MatchResult(clean_job_id=j.id,raw_data_id=raw.id,match_status='pending',matched_by='auto',brand_identified=1);db.add(mr);db.flush()
        db.add(MatchResultCandidate(match_result_id=mr.id,model_id=target.id,match_source='s1',score=90,rank=1))
    db.add(ItemUrlMapping(platform='jd',item_id='19520',model_id=old.id,category_code='camera',brand_code='BATCH',data_year=2026,data_month=9,enablement_auto=0,is_enabled=0));db.commit()
DIST=Path(os.environ.get('QA_DIST',str(OUT/'dist')))
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    file=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(file if file.is_relative_to(DIST.resolve()) and file.is_file() else DIST/'index.html')
(OUT/'environment.json').write_text(json.dumps({'url':'http://127.0.0.1:8119','runtime':str(RUNTIME),'jobs':jobs,'version_jobs':version_jobs,'version_models':version_models,'batch_job':batch_job,'batch_model':batch_model,'differences':['独立SQLite主库及分析库，非MySQL','测试账号PBKDF2','关闭LLM、翻译、统计预热及后台清洗worker；真实后台匹配线程保持启用']},ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8119)
