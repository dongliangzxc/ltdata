# coding: utf-8
"""Disposable acceptance service: current built UI, real APIs, SQLite and files."""
import os,sys,json,tempfile,importlib.util,csv
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/overseas-dispatch-20261210';OUT.mkdir(parents=True,exist_ok=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-overseas-dispatch-'));PORT=int(os.environ.get('QA_PORT','8094'))
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',LLM_ENABLED='false',TRANSLATION_ENABLED='false',SECRET_KEY='local-overseas-dispatch-only',OPENCODE_API_KEY='')
sys.path.insert(0,str(ROOT/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import User,Country,Category,ColumnTemplate,DispatchRule
from app.services.overseas_templates import MAPPINGS
from app.api import upload,stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:c.exec_driver_sql('PRAGMA journal_mode=WAL')
def sqlite_progress(db,job,**values):
    for key,value in values.items():
        if value is not None:setattr(job,key,value)
    if values.get('progress') is not None:upload._upload_progress[job.id]=values['progress']
    if values.get('status')=='error':db.commit()
upload._update_upload_job_progress=sqlite_progress
with SessionLocal() as db:
    for name,admin,permissions,cats in [('audit_admin',1,[],[]),('audit_air',0,['data_management','processing_workbench'],['airpurifier']),('audit_no_directory',0,['product_management'],['airpurifier'])]:
        db.add(User(username=name,name=name,hashed_password=security.hash_password('LocalAudit123!'),is_admin=admin,is_active=1,permissions=permissions,category_permissions=cats,dispatch_export_categories=['airpurifier'] if name=='audit_air' else []))
    db.add_all([Country(code='VN',name_cn='越南',currency_code='VND',region='overseas',is_active=1),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),Country(code='US',name_cn='美国',currency_code='USD',region='overseas',is_active=1)])
    db.add_all([Category(code='speaker',name='音箱'),Category(code='headphone',name='耳机')])
    for platform,(name,mapping) in MAPPINGS.items():db.add(ColumnTemplate(name=name,platform=platform,mapping=mapping,is_builtin=1))
    db.commit()
fixtures=[]
for i,platform,country in [(1,'shopee','VN'),(2,'shopee','VN'),(3,'amazon','US')]:
    f=OUT/f'202609_{platform}_{country}_[空气净化器]_{i}.csv'
    mapping=MAPPINGS[platform][1]
    values={'item_id':f'qa-{i}','item_name':f'空气净化商品{i}','item_image':'https://example.test/a.png','item_url':f'https://example.test/items/{i}','brand_raw':'验收品牌','price':'100','sales_qty':'2','sales_amount':'200'}
    with f.open('w',newline='',encoding='utf-8-sig') as h:
        w=csv.writer(h);w.writerow(mapping);w.writerow([values[v] for v in mapping.values()])
    fixtures.append(str(f))
DIST=ROOT/'frontend/dist'
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    f=(DIST/request.url.path.lstrip('/')).resolve();return FileResponse(f if f.is_relative_to(DIST.resolve()) and f.is_file() else DIST/'index.html')
(OUT/'environment.json').write_text(json.dumps({'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'fixtures':fixtures,'differences':['SQLite临时主库及分析库；非生产MySQL','测试密码使用pbkdf2_sha256兼容本机bcrypt','SQLite上传进度在导入事务写入，业务解析/分发未替换','关闭后台清洗和外部AI；待入队核验真实API']},ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
