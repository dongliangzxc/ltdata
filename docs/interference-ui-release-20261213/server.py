"""Real application on disposable SQLite DBs; no production connections or writes."""
import os, sys, json, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/interference-ui-release-20261213/isolated')))
OUT.mkdir(parents=True,exist_ok=True)
PORT = int(os.environ.get('QA_PORT','0'))
if not PORT:
    import socket
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        PORT = probe.getsockname()[1]
RUNTIME = Path(tempfile.mkdtemp(prefix='luotu-interference-ui-qa-'))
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
ids={'models':{},'rows':{}}
with SessionLocal() as db:
    for username,admin,cats in [('series_admin',1,[]),('series_limited',0,['camera']),('series_denied',0,['camera'])]:
        db.add(User(username=username,name=username,is_active=1,is_admin=admin,permissions=(['product_management'] if username=='series_denied' else ['processing_workbench','data_management','product_management']),category_permissions=cats,hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='camera',name='监控摄像头'),Category(code='tablet',name='智能平板'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),MetadataSpec(category_code='camera',spec_name='清晰度',spec_type='text',required=1)])
    for brand in ['无品牌','其他品牌','AUDIT']:db.add(BrandRecord(brand_code=brand,brand_name=brand,status='active'))
    for key,brand,series,code,name,full,cat in [
        ('a','无品牌','A系列','-','-',True,'camera'),('b','无品牌','B系列','-','-',True,'camera'),
        ('solar','无品牌','太阳能系列','4G500W','太阳能支持',True,'camera'),('other','其他品牌','其他系列','K2','其他名称',True,'camera'),
        ('normal','AUDIT','普通系列','K10','普通名称',True,'camera'),('incomplete','无品牌','待补系列','P1','-',False,'camera'),
        ('no_series','无品牌',None,'LEGACY','旧名称',True,'camera'),('empty_code','无品牌','空号系列',None,'-',True,'camera'),
        ('duplicate','无品牌','SAME','same','-',True,'camera'),('hidden','无品牌','禁止泄露系列','PRIVATE','-',True,'tablet')]:
        m=ModelRecord(brand_code=brand,brand_name=brand,category_code=cat,series=series,model_code=code,model_name=name,status='active')
        db.add(m);db.flush();ids['models'][key]=m.id
        if full:db.add(ModelSpec(model_id=m.id,spec_name='清晰度',spec_value='4K'))
    for key,cat,statuses in [('main','camera',['pending','pending','pending','matched','confirmed','matched','matched','matched','url_matched','attrs_pending']+['pending']*21),('hidden','tablet',['pending'])]:
        up=UploadFileRecord(filename='series-qa.csv',platform='jd',status='done',month_range='202612',data_year=2026,data_month=12,row_count=len(statuses),country_code='CN');db.add(up);db.flush()
        job=CleanJobRecord(task_name='系列展示验收-'+key,category_code=cat,dispatch_category_code=cat,platform='jd',file_ids=[up.id],status='reviewing',source_scope={'month':202612},row_in=len(statuses),row_out=len(statuses),row_filtered=0,row_duplicated=0);db.add(job);db.flush();ids[key+'_job']=job.id
        for i,status in enumerate(statuses):
            title=f'系列验收{key}商品{i}'
            raw=RawDataRecord(file_id=up.id,platform='jd',month=202612,country_code='CN',item_id=f'99000{job.id}{i:03d}',item_url=f'https://item.jd.com/99000{job.id}{i:03d}.html',item_name=title,brand_raw='无品牌',shop_name='隔离测试店铺',sales_qty=10,price=100,sales_amount=1000);db.add(raw);db.flush()
            db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=raw.id,platform='jd',month=202612,item_id=raw.item_id,item_name=title,brand_std='无品牌',sales_qty=10,calc_price=100,price=100))
            db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code=cat,platform='jd'))
            mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=(999999 if i==4 else None if i==2 else ids['models']['b'] if i in [1,5] else ids['models']['no_series'] if i==6 else ids['models']['incomplete'] if i==7 else ids['models']['a']),match_status=status,matched_by='auto',match_source='s1',brand_identified=1);db.add(mr);db.flush()
            if i==3:db.add(MatchResultAttr(match_result_id=mr.id,attr_name='自动识别',attr_value='室外'))
            if status=='pending':db.add(MatchResultCandidate(match_result_id=mr.id,model_id=ids['models']['a'],rank=1,score=90,match_source='s1'))
            ids['rows'][key+str(i)]={'id':mr.id,'raw_id':raw.id,'title':title,'status':status}
    for i in range(18):db.add(MetadataSpec(category_code='camera',spec_name=f'待移除定义{i}',spec_type='text',required=0,spec_values='示例值'))
    raw=RawDataRecord(file_id=up.id,platform='jd',month=202612,country_code='CN',item_id='FILTER-TEST',item_name='干扰过滤测试商品',brand_raw='测试品牌');db.add(raw);db.flush()
    db.add(FilteredItem(raw_data_id=raw.id,clean_job_id=ids['main_job'],matched_keyword='测试干扰',matched_reason='隔离验收'))
    db.commit()
# Archive fixtures cover ties, zero/missing quantities, long/missing text, pagination,
# recovered rows and a second task. All data is disposable.
from datetime import datetime, timedelta
with SessionLocal() as db:
    db.query(FilteredItem).delete()
    ids['filtered'] = []
    for i in range(25):
        raw = RawDataRecord(file_id=1, platform='jd', month=202612, country_code='CN',
            item_id=f'FILTER-{i}', item_name=f'Archive-{i:02d}', brand_raw='Brand-A' if i%2==0 else 'Brand-B',
            item_url=None if i==23 else f'https://item.jd.com/881{i:03d}.html',
            sales_qty=None if i==24 else 0 if i==23 else (i%4+1)*1000,
            price=None if i==24 else 100+i, sales_amount=(i%4+1)*100000)
        db.add(raw);db.flush()
        fi=FilteredItem(raw_data_id=raw.id, clean_job_id=ids['main_job'],
            matched_keyword=None if i==24 else 'short' if i==23 else '长关键词'*49,
            matched_reason=None if i==24 else 'short reason' if i==23 else 'https://example.com/'+'reason-'*160,
            intervention_rule_name='archive-rule', created_at=datetime(2026,12,1)+timedelta(minutes=i))
        db.add(fi);db.flush();ids['filtered'].append({'id':fi.id,'raw_id':raw.id,'title':raw.item_name})
    raw=RawDataRecord(file_id=1,item_name='PRIVATE-ARCHIVE',sales_qty=999999);db.add(raw);db.flush()
    fi=FilteredItem(raw_data_id=raw.id,clean_job_id=ids['hidden_job']);db.add(fi);db.flush();ids['hidden_filtered']=fi.id
    db.add(FilteredItem(raw_data_id=ids['filtered'][0]['raw_id'],clean_job_id=ids['main_job'],is_recovered=1))
    job=db.get(CleanJobRecord,ids['main_job']);job.row_filtered=25;job.row_in+=25
    db.commit()
DIST=Path(os.environ.get('QA_DIST',str(OUT/'dist')))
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
