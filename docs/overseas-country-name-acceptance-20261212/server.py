"""Current application and built UI on disposable databases, directories and users."""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get('QA_OUTPUT_DIR', ROOT/'outputs/overseas-country-name-20261212'))
OUT.mkdir(parents=True, exist_ok=True)
RUNTIME = Path(tempfile.mkdtemp(prefix='luotu-country-name-qa-'))
PORT = int(os.environ.get('QA_PORT', '18173'))
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db', ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db', UPLOAD_DIR=str(RUNTIME/'uploads'), EXPORT_DIR=str(RUNTIME/'exports'), CLEAN_BACKGROUND_ENABLED='false', TRANSLATION_ENABLED='false', LLM_ENABLED='false', OPENCODE_API_KEY='', SECRET_KEY='disposable-country-name-test')
sys.path.insert(0, os.environ.get('QA_BACKEND_ROOT', str(ROOT/'backend')))
from app.core import security
from passlib.context import CryptContext
security.pwd_context = CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import User, Category, Country, ExchangeRate, BrandRecord, ModelRecord, UploadFileRecord, RawDataRecord, CleanJobRecord, CleanJobItemRecord, CleanedDataRecord, MatchResult, FilteredItem
from app.api import stats_api
stats_api.start_progress_background_refresher = lambda: None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c: c.exec_driver_sql('PRAGMA journal_mode=WAL')
ids = {}
with SessionLocal() as db:
    for name, admin, perms, cats in [('country_admin',1,[],[]),('country_limited',0,['processing_workbench'],['camera']),('country_denied',0,['product_management'],['camera'])]:
        db.add(User(username=name,name=name,is_active=1,is_admin=admin,permissions=perms,category_permissions=cats,hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='camera',name='监控摄像头'), Category(code='tablet',name='智能平板'), BrandRecord(brand_code='AUDIT',brand_name='验收品牌',status='active')])
    for code, name, cur, sym, active in [('CN','中国','CNY','¥',1),('VN','越南','VND','₫',1),('MY','马来西亚','MYR','RM',1),('ID','印度尼西亚','IDR','Rp',1),('SA','沙特阿拉伯','SAR','SAR',0),('XY','自定义国家名称','XYD','XY$',1)]:
        db.add(Country(code=code,name_cn=name,currency_code=cur,currency_symbol=sym,region='domestic' if code=='CN' else 'overseas',is_active=active))
    db.add(ExchangeRate(country_code='VN',currency_code='VND',rate_to_cny=0.0003,source='manual'))
    model = ModelRecord(brand_code='AUDIT',brand_name='验收品牌',category_code='camera',model_code='QA1',model_name='验收型号',status='active');db.add(model);db.flush();ids['model']=model.id
    for key, cat, platform, countries in [('main','camera','shopee',['VN','MY','ID','SA','XY','ZZ',None,'CN',' vn ']+['VN']*16),('second','camera','amazon',['MY']),('hidden','tablet','shopee',['VN'])]:
        up=UploadFileRecord(filename=f'country-{key}.csv',platform=platform,status='done',month_range='202612',data_year=2026,data_month=12,row_count=len(countries),country_code='VN');db.add(up);db.flush()
        job=CleanJobRecord(task_name='国家中文验收-'+key,category_code=cat,dispatch_category_code=cat,platform=platform,file_ids=[up.id],status='reviewing',source_scope={'month':202612},row_in=len(countries),row_out=len(countries),row_filtered=0,row_duplicated=0);db.add(job);db.flush()
        ids[key]={'job':job.id,'rows':[]}
        for i, code in enumerate(countries):
            status='matched' if key=='main' and i==23 else 'confirmed' if key=='main' and i==24 else 'pending'
            raw=RawDataRecord(file_id=up.id,platform=platform,month=202612,country_code=code,item_id=f'QA-{key}-{i}',item_name=f'国家验收-{key}-{i:02d}',brand_raw='AUDIT',sales_qty=100+i,price=100000,sales_amount=(100+i)*100000);db.add(raw);db.flush()
            db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=raw.id,platform=platform,month=202612,country_code=code,item_id=raw.item_id,item_name=raw.item_name,brand_std='AUDIT',sales_amount=raw.sales_amount,price=100000,calc_price=100000,sales_qty=raw.sales_qty))
            db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code=cat,platform=platform))
            mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=model.id if status!='pending' else None,match_status=status,matched_by='auto',match_source='s1',brand_identified=1);db.add(mr);db.flush()
            ids[key]['rows'].append({'id':mr.id,'raw_id':raw.id,'title':raw.item_name,'country':code,'status':status})
    ids['filtered']=[]
    for code in ['VN','MY',None]:
        raw=RawDataRecord(file_id=1,platform='shopee',month=202612,country_code=code,item_id=f'FILTER-{code}',item_name=f'国家过滤-{code}',brand_raw='AUDIT',price=100000,sales_qty=100);db.add(raw);db.flush()
        fi=FilteredItem(raw_data_id=raw.id,clean_job_id=ids['main']['job'],matched_keyword='验收',matched_reason='隔离验收');db.add(fi);db.flush();ids['filtered'].append({'id':fi.id,'raw_id':raw.id,'title':raw.item_name,'country':code})
    db.commit()
DIST=Path(os.environ.get('QA_DIST', OUT/'ui'))
@app.middleware('http')
async def ui(request, call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
info={'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'ids':ids,'differences':['临时SQLite主库/分析库（生产MySQL）','PBKDF2隔离测试账号','关闭外部翻译、LLM、后台清洗及统计预热；业务API真实执行']}
(OUT/'environment.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
import sqlite3
def snapshot():
    with sqlite3.connect(RUNTIME/'main.db') as c:
        c.row_factory=sqlite3.Row
        return {table:[dict(r) for r in c.execute(f'SELECT * FROM {table} ORDER BY id')] for table in ['countries','exchange_rates','raw_data','cleaned_data','match_results','filtered_items']}
(OUT/'data-before.json').write_text(json.dumps(snapshot(),ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
