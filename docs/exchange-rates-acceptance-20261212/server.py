"""Real application + built UI, disposable DBs/files/accounts only."""
import os, sys, json, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/exchange-rates-20261212'));OUT.mkdir(parents=True,exist_ok=True)
PORT=int(os.environ.get('QA_PORT','18196'));RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-monthly-fx-qa-'))
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',LLM_ENABLED='false',TRANSLATION_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='disposable-monthly-fx-test')
sys.path.insert(0,str(Path(os.environ.get('QA_BACKEND',ROOT/'backend'))))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import User,Category,Country,ExchangeRate,BrandRecord,ModelRecord,ModelSpec,MetadataSpec,UploadFileRecord,RawDataRecord,CleanJobRecord,CleanedDataRecord,CleanJobItemRecord,MatchResult,FilteredItem
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
from app.services.monthly_exchange_rates import HEADERS
from openpyxl import Workbook
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:c.exec_driver_sql('PRAGMA journal_mode=WAL')
ids={'jobs':{},'rows':{}}
with SessionLocal() as db:
    for name,admin,cats in [('fx_admin',1,[]),('fx_user',0,['camera']),('fx_denied',0,['tablet']),('fx_nomodule',0,['camera'])]:
        db.add(User(username=name,name=name,is_admin=admin,is_active=1,permissions=[] if name=='fx_nomodule' else ['data_management','processing_workbench','product_management'],category_permissions=cats,hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='camera',name='监控摄像头'),Category(code='tablet',name='智能平板'),BrandRecord(brand_code='FX',brand_name='汇率测试',status='active'),MetadataSpec(category_code='camera',spec_name='清晰度',spec_type='text',required=0)])
    for code,name,currency,active,region in [('CN','中国','CNY',1,'domestic'),('US','美国','USD',1,'overseas'),('DE','德国','EUR',1,'overseas'),('JP','日本','JPY',1,'overseas'),('ES','西班牙','EUR',0,'overseas')]:
        db.add(Country(code=code,name_cn=name,name_en={'US':'United States','DE':'Germany'}.get(code),currency_code=currency,region=region,is_active=active))
    db.add_all([ExchangeRate(country_code='US',currency_code='USD',rate_to_cny=7.2),ExchangeRate(country_code='DE',currency_code='EUR',rate_to_cny=5)])
    model=ModelRecord(brand_code='FX',brand_name='汇率测试',category_code='camera',series='汇率系列',model_code='FX10',model_name='汇率测试型号',status='active');db.add(model);db.flush();ids['model']=model.id
    for platform,country,cat,states in [('amazon','DE','camera',['pending','matched','confirmed','filter_link','filter_archive','range','zero','missing']),('shopee','DE','camera',['pending']),('tiktok','DE','camera',['pending']),('jd','CN','camera',['pending']),('amazon','DE','tablet',['pending'])]:
        key=platform+'-'+cat
        up=UploadFileRecord(filename=key+'.xlsx',platform=platform,country_code=country,data_region='overseas' if country!='CN' else 'domestic',status='done',month_range='202612',data_year=2026,data_month=12,row_count=len(states));db.add(up);db.flush()
        job=CleanJobRecord(task_name='汇率验收-'+key,platform=platform,category_code=cat,dispatch_category_code=cat,file_ids=[up.id],status='reviewing',source_scope={'months':[202612],'month':202612},row_in=len(states),row_out=len(states)-2 if len(states)>2 else len(states),row_filtered=2 if len(states)>2 else 0,row_duplicated=0);db.add(job);db.flush();ids['jobs'][key]=job.id
        for i,status in enumerate(states):
            name=f'汇率商品-{key}-{status}';price=None if status=='range' else 0 if status=='zero' else 10
            raw=RawDataRecord(file_id=up.id,platform=platform,country_code='JP' if status=='missing' else country,month=202612,item_id=f'FX{job.id}{i}',item_name=name,item_url=f'https://example.test/{job.id}/{i}',brand_raw='FX',shop_name='隔离店铺',price=price,price_raw='10~20' if status=='range' else '10',ref_price=20,sales_qty=10,sales_amount=100);db.add(raw);db.flush()
            entry={'raw_id':raw.id,'title':name}
            if status.startswith('filter'):
                fi=FilteredItem(raw_data_id=raw.id,clean_job_id=job.id,matched_keyword='测试',matched_reason='隔离汇率验收',intervention_rule_id=999 if status=='filter_archive' else None);db.add(fi);db.flush();entry['filter_id']=fi.id
            else:
                db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=raw.id,platform=platform,country_code=raw.country_code,month=202612,item_id=raw.item_id,item_name=name,item_url=raw.item_url,brand_raw='FX',brand_std='FX',price=price,calc_price=price,ref_price=20,sales_qty=10,sales_amount=100))
                db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code=cat,platform=platform))
                mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=model.id,match_status=status if status in ['matched','confirmed'] else 'pending',matched_by='auto',match_source='s1',brand_identified=1,adjusted_price=12 if status=='confirmed' else None);db.add(mr);db.flush();entry['match_id']=mr.id
            ids['rows'][key+'-'+status]=entry
    db.commit()

def write_file(name,rows):
    book=Workbook();book.active.append(HEADERS)
    for row in rows:book.active.append(row)
    book.save(OUT/name)
write_file('valid.xlsx',[['亚马逊',202610,'德国',1.1,7],['amazon',202612,'DE',1.2,8],['虾皮',202611,'DE',1.3,9],['TK',202612,'US',1,7.2]])
write_file('older.xlsx',[['AMZ',202609,'DE',0.8,6]])
write_file('update.xlsx',[['亚马逊',202612,'DE',1.4,10]])
write_file('invalid.xlsx',[['亚马逊',202612,'DE',2,20],['TK',202613,'US',1,7.2]])
write_file('duplicate.xlsx',[['TK',202612,'US',1,7.2],['tiktok',202612,'美国',1,7.2]])
DIST=ROOT/'frontend/dist'
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    path=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(path if path.is_relative_to(DIST.resolve()) and path.is_file() else DIST/'index.html')
info={'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'ids':ids,'differences':['独立SQLite主库/分析库（正式为MySQL）','临时PBKDF2测试密码哈希','关闭统计预热、后台清洗、LLM和翻译；真实API、独立文件目录']}
(OUT/'environment.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
import sqlite3
with sqlite3.connect(RUNTIME/'main.db') as c:
    c.row_factory=sqlite3.Row
    snap={table:[dict(row) for row in c.execute(f'SELECT * FROM {table} ORDER BY id')] for table in ['raw_data','cleaned_data','match_results','exchange_rates']}
(OUT/'data-before.json').write_text(json.dumps(snap,ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
