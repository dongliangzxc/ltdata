"""Disposable real service, current built frontend, isolated DBs and accounts."""
import os,sys,tempfile,json,socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/sales-filter-20261214'))).resolve()
OUT.mkdir(parents=True, exist_ok=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-sales-browser-'))
with socket.socket() as s:s.bind(('127.0.0.1',0));PORT=s.getsockname()[1]
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='temporary-sales-qa')
sys.path.insert(0,os.environ.get('QA_BACKEND',str(ROOT/'backend')))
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
ids={'rows':{}}
with SessionLocal() as db:
    for name,admin,perms in [('sales_admin',1,['processing_workbench','product_management']),('sales_limited',0,['processing_workbench','product_management']),('sales_denied',0,['product_management'])]:
        db.add(User(username=name,name=name,is_admin=admin,is_active=1,permissions=perms,category_permissions=['paper'] if not admin else [],hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='paper',name='电子纸'),Category(code='other',name='其他品类'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),BrandRecord(brand_code='QA',brand_name='QA',status='active')])
    model=ModelRecord(brand_code='QA',brand_name='QA',model_code='SALES',category_code='paper',status='active');db.add(model);db.flush();ids['model']=model.id
    db.add(MatchRule(keyword='SALES',model_id=model.id,match_type='contains',priority=1,is_active=1))
    old=InterventionRule(name='旧关键词规则',category_code='paper',action='filter',priority=100,conditions={'item_name_contains_any':['配件'],'reference_price':{'op':'lt','value':50}},is_active=1);db.add(old);db.flush();ids['old_rule']=old.id
    hidden=InterventionRule(name='其他品类专属规则',category_code='other',action='filter',priority=100,conditions={'sales_qty':{'op':'eq','value':0}});db.add(hidden);db.flush();ids['hidden_rule']=hidden.id
    for key,platform,month,cat in [('main','douyin',202611,'paper'),('related','jd',202612,'paper'),('hidden','tmall',202612,'other')]:
        rows=[('ZERO',0),('POSITIVE',1),('MISSING',None),('TWO',2),('ZERO-WEEK',0),('CONFIRMED',10),('IGNORED',10),('EXCLUDED',10)] if key=='main' else [('OTHERZERO',0),('OTHERPOSITIVE',1)]
        up=UploadFileRecord(filename=f'sales-{key}.csv',platform=platform,status='done',month_range=str(month),row_count=len(rows),country_code='CN');db.add(up);db.flush()
        job=CleanJobRecord(task_name='销量过滤验收-'+key,file_ids=[up.id],category_code=cat,dispatch_category_code=cat,platform=platform,status='reviewing',source_scope={'months':[month]},rules={'dedup':True},row_duplicated=0);db.add(job);db.flush();ids[key+'_job']=job.id
        for index,(suffix,qty) in enumerate(rows):
            raw=RawDataRecord(file_id=up.id,platform=platform,month=month,country_code='CN',week='2026-W46' if suffix=='ZERO-WEEK' else None,week_of_month=2 if suffix=='ZERO-WEEK' else 0,item_id=f'{key}-{index}',item_name=f'SALES-{suffix}',item_url=f'https://example.test/{key}/{index}',brand_raw='QA',sales_qty=qty,sales_amount=qty*100 if qty is not None else None,price=100,ref_price=100)
            db.add(raw);db.flush();db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code=cat,platform=platform));ids['rows'][key+'-'+suffix]={'raw_id':raw.id,'title':raw.item_name}
        db.commit();run_clean(db,job.id,[up.id],job.rules,dispatch_category_code=cat);run_match(db,job.id)
        if key=='main':
            for suffix,status in [('CONFIRMED','confirmed'),('IGNORED','ignored'),('EXCLUDED','excluded')]:
                raw_id=ids['rows'][key+'-'+suffix]['raw_id'];mr=db.query(MatchResult).filter_by(clean_job_id=job.id,raw_data_id=raw_id).one();mr.match_status=status;mr.matched_by='manual';mr.review_note='保留人工备注';mr.prev_match_status='matched';mr.prev_model_id=model.id
                db.add(MatchResultAttr(match_result_id=mr.id,attr_name='测试属性',attr_value='保留'))
        db.commit()
DIST=Path(os.environ.get('QA_DIST', str(OUT/'dist'))).resolve()
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
info={'pid':os.getpid(),'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'ids':ids,'differences':['临时SQLite主库和分析库（正式MySQL）；不验证MySQL并发锁','临时账号PBKDF2密码哈希；关闭统计预热、LLM、翻译和后台worker；规则重新处理调用真实同步执行器']}
(OUT/'environment.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
import sqlite3
with sqlite3.connect(RUNTIME/'main.db') as c:
    c.row_factory=sqlite3.Row
    snapshot={t:[dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY id')] for t in ['raw_data','cleaned_data','filtered_items','match_results','match_result_attrs','clean_jobs','intervention_rules']}
(OUT/'data-before.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
