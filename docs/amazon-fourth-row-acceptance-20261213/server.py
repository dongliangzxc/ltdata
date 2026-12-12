import os
"""Disposable acceptance server using real application, independent DBs/files."""
import os, sys, json, tempfile, importlib.util
from pathlib import Path
CODE=Path(__file__).resolve().parent
ROOT=CODE.parents[1]
OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/amazon-fourth-row-20261213')))
OUT.mkdir(parents=True,exist_ok=True)
RUNTIME=Path(os.environ['QA_REUSE_RUNTIME']) if os.environ.get('QA_REUSE_RUNTIME') else Path(tempfile.mkdtemp(prefix='luotu-amazon-header-qa-'))
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db', ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',
    UPLOAD_DIR=str(RUNTIME/'uploads'), EXPORT_DIR=str(RUNTIME/'exports'), CLEAN_BACKGROUND_ENABLED='false', TRANSLATION_ENABLED='false', LLM_ENABLED='false', SECRET_KEY='local-disposable-overseas-qa')
sys.path.insert(0,os.environ.get('QA_BACKEND_ROOT',str(ROOT/'backend')))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import User, Country, Category, ColumnTemplate, DispatchRule, BrandRecord, ModelRecord, ItemUrlMapping
from app.services.excel_parser import JD_COLUMN_MAP, TM_TB_COLUMN_MAP
from app.services.kuaishou import MAPPING
from app.api import upload, stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine); AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as connection: connection.exec_driver_sql('PRAGMA journal_mode=WAL')
# SQLite does not support the production database's concurrent writer behavior.
# Only progress writes are folded into the import transaction for this fixture.
def sqlite_progress(db,job,**values):
    for key,value in values.items():
        if value is not None: setattr(job,key,value)
    if values.get('progress') is not None: upload._upload_progress[job.id]=values['progress']
    if values.get('status')=='error': db.commit()
upload._update_upload_job_progress=sqlite_progress
if not os.environ.get('QA_REUSE_RUNTIME'):
    with SessionLocal() as db:
        for username,admin,permissions in [('audit_admin',1,[]),('audit_limited',0,['processing_workbench']),('audit_data',0,['data_management'])]:
            db.add(User(username=username,name=username,hashed_password=security.hash_password('LocalAudit123!'),is_admin=admin,is_active=1,permissions=permissions,category_permissions=['camera']))
        db.add_all([Country(code=code,name_cn=name,currency_code=currency,region='domestic' if code=='CN' else 'overseas',is_active=active) for code,name,currency,active in [('CN','中国','CNY',1),('US','美国','USD',1),('VN','越南','VND',1),('MY','马来西亚','MYR',1),('DE','德国','EUR',0)]])
        db.add_all([Category(code='camera',name='监控摄像头'),Category(code='projector',name='投影')])
        db.add(BrandRecord(brand_code='TKQA',brand_name='验收品牌',status='active'))
        model=ModelRecord(brand_code='TKQA',brand_name='验收品牌',category_code='projector',model_code='TK-QA',model_name='验收投影',status='active')
        db.add(model);db.flush()
        for item in ['900000000000000001','900000000000000002']:
            db.add(ItemUrlMapping(platform='tiktok',item_id=item,item_url=f'https://shop.tiktok.com/view/product/{item}?region=MY',model_id=model.id,brand_code='TKQA',category_code='projector',source='manual',is_enabled=1))
        db.add_all([ColumnTemplate(name='京东月报',platform='jd',mapping=JD_COLUMN_MAP,is_builtin=1),ColumnTemplate(name='天猫/淘宝月报',platform='tmall',mapping=TM_TB_COLUMN_MAP,is_builtin=1),ColumnTemplate(name='快手飞瓜月榜',platform='kuaishou',mapping=MAPPING,is_builtin=1)])
        db.add(DispatchRule(category_code='camera',platform='jd',field='item_name',match_type='contains',value='验收',is_active=1))
        db.add(DispatchRule(category_code='camera',platform='amazon',field='item_name',match_type='contains',value='Air,air,Filter,filter,验收',is_active=1))
        db.add(DispatchRule(category_code='projector',field='category_lv1',match_type='equals',value='投影仪',is_active=1))
        db.commit()
    # Execute the real migration instead of manufacturing the new template records.
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    for filename in ['p85a1b2c3d4e5_overseas_templates.py','p86a1b2c3d4e5_tiktok_template.py']:
        spec=importlib.util.spec_from_file_location('migration',ROOT/'backend/alembic/versions'/filename)
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with engine.begin() as connection:
            m.op=Operations(MigrationContext.configure(connection));m.upgrade();m.upgrade()
DIST=Path(os.environ.get('QA_FRONTEND_DIST',str(ROOT/'frontend/dist')))
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health': return await call_next(request)
    file=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(file if file.is_relative_to(DIST.resolve()) and file.is_file() else DIST/'index.html')
(OUT/'environment.json').write_text(json.dumps({'url':'http://127.0.0.1:8067','runtime':str(RUNTIME),'differences':['SQLite隔离主库及分析库','测试账号使用pbkdf2_sha256','SQLite进度元数据同事务写入','关闭统计预热和后台清洗worker']},ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8067)
