"""Real application on disposable SQLite DBs; no production connections or writes."""
import os, sys, json, tempfile
from pathlib import Path
ROOT = Path(os.environ.get('QA_SOURCE_ROOT',Path(__file__).resolve().parents[2]))
OUT = Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/export-completion-20261213')))
OUT.mkdir(parents=True,exist_ok=True)
PORT = int(os.environ.get('QA_PORT','8126'))
RUNTIME = Path(tempfile.mkdtemp(prefix='luotu-clean-position-qa-'))
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db', ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db', UPLOAD_DIR=str(RUNTIME/'uploads'), EXPORT_DIR=str(RUNTIME/'exports'), CLEAN_BACKGROUND_ENABLED='false', TRANSLATION_ENABLED='false', LLM_ENABLED='false', OPENCODE_API_KEY='', SECRET_KEY='disposable-series-display-test')
sys.path.insert(0,str(ROOT/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context = CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import User, Category, Country, BrandRecord, ModelRecord, ModelSpec, MetadataSpec, UploadFileRecord, RawDataRecord, CleanJobRecord, CleanJobItemRecord, CleanedDataRecord, MatchResult, MatchResultCandidate, MatchResultAttr, FilteredItem
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:c.exec_driver_sql('PRAGMA journal_mode=WAL')
ids={'jobs':{},'rows':{}}
with SessionLocal() as db:
    for name,admin,permissions,cats in [
        ('audit_admin',1,[],[]),('audit_limited',0,['processing_workbench','product_management'],['camera']),
        ('audit_no_product',0,['processing_workbench'],['camera']),('audit_no_category',0,['processing_workbench','product_management'],['tablet'])]:
        db.add(User(username=name,name=name,is_active=1,is_admin=admin,permissions=permissions,category_permissions=cats,hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='camera',name='监控摄像头'),Category(code='tablet',name='智能平板'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),MetadataSpec(category_code='camera',spec_name='清晰度',spec_type='text',required=1),BrandRecord(brand_code='AUDIT',brand_name='验收品牌',status='active')])
    model=ModelRecord(category_code='camera',brand_code='AUDIT',brand_name='验收品牌',series='成品系列',model_code='FULL',model_name='完整型号',status='active');db.add(model);db.flush();ids['model']=model.id
    db.add(ModelSpec(model_id=model.id,spec_name='清晰度',spec_value='4K'))
    for key,status in [('unidentified','pending'),('pending','pending'),('url','text_only'),('attrs','attrs_pending'),('model','model_pending'),('dispute','disputed'),('invalid','confirmed'),('done','confirmed'),('transition','pending'),('busy','confirmed'),('hidden','confirmed')]:
        cat='tablet' if key=='hidden' else 'camera'
        up=UploadFileRecord(filename='completion-qa.csv',platform='jd',status='done',row_count=2,month_range='202612',country_code='CN');db.add(up);db.flush()
        job=CleanJobRecord(task_name='成品导出验收-'+key,category_code=cat,dispatch_category_code=cat,platform='jd',file_ids=[up.id],status='processing' if key=='busy' else 'reviewing',source_scope={'months':[202612]},row_in=2,row_out=2,row_filtered=0,row_duplicated=0);db.add(job);db.flush();ids['jobs'][key]=job.id
        for i,st in enumerate([status,'confirmed']):
            title=f'成品导出{key}商品{i}'
            raw=RawDataRecord(file_id=up.id,platform='jd',month=202612,country_code='CN',item_id=f'QA{job.id}-{i}',item_url=f'https://item.jd.com/{job.id}{i}.html',item_name=title,brand_raw='验收品牌',sales_qty=10,price=100,sales_amount=1000);db.add(raw);db.flush()
            db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code=cat,platform='jd'))
            db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=raw.id,platform='jd',month=202612,item_id=raw.item_id,item_name=title,brand_std='AUDIT',sales_qty=10,price=100,calc_price=100))
            mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=None if key=='invalid' and i==0 else model.id,match_status=st,brand_identified=0 if key=='unidentified' and i==0 else 1,matched_by='auto',match_source='s1');db.add(mr);db.flush();ids['rows'][key+str(i)]=mr.id
            if st=='pending':db.add(MatchResultCandidate(match_result_id=mr.id,model_id=model.id,rank=1,score=95,match_source='s1'))
        if key=='done':
            for st in ['matched','url_matched','ai_confirmed','excluded','ignored']:
                raw=RawDataRecord(file_id=up.id,platform='jd',month=202612,item_id='DONE-'+st,item_name='终态-'+st,brand_raw='验收品牌');db.add(raw);db.flush();db.add(MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=model.id,match_status=st,brand_identified=1))
            raw=RawDataRecord(file_id=up.id,platform='jd',month=202612,item_id='FILTERED',item_name='终态-干扰过滤');db.add(raw);db.flush();db.add(FilteredItem(clean_job_id=job.id,raw_data_id=raw.id,matched_keyword='过滤',matched_reason='验收'))
    db.commit()
from app.models.schemas import ExportJob
from openpyxl import Workbook
exportdir=RUNTIME/'exports';exportdir.mkdir(exist_ok=True)
with SessionLocal() as db:
    db.add(ExportJob(clean_job_id=ids['jobs']['done'],filename='legacy.xlsx',token='legacy-attrs',status='done',pending_rows=0));db.commit()
    wb=Workbook();wb.active.title='待补型号属性';wb.save(exportdir/'legacy-attrs_legacy.xlsx')
DIST=Path(os.environ.get('QA_DIST',str(ROOT/'frontend/dist')))
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
info={'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'ids':ids,'differences':['临时SQLite主库和分析库（正式环境MySQL）','测试账号PBKDF2密码哈希','关闭统计预热、后台清洗、翻译及LLM；所有业务API真实执行']}
(OUT/'environment.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
import sqlite3
with sqlite3.connect(RUNTIME/'main.db') as c:
    c.row_factory=sqlite3.Row
    snapshot={table:[dict(row) for row in c.execute(f'SELECT * FROM {table} ORDER BY id')] for table in ['models','model_specs','metadata_specs','raw_data','match_results','match_result_attrs','filtered_items']}
(OUT/'data-before.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
