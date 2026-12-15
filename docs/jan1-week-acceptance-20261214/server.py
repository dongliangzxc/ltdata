"""Disposable current UI/API service; no production state."""
import os,sys,tempfile,json,socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/jan1-week-20261214')));OUT.mkdir(exist_ok=True,parents=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-jan1-qa-'))
with socket.socket() as s:s.bind(('127.0.0.1',0));PORT=s.getsockname()[1]
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='temporary-jan1-qa')
sys.path.insert(0,str(ROOT/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import User,Category,Country,DispatchRule,ModelRecord,MatchRule
from app.api import stats_api,upload
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with SessionLocal() as db:
    for name,admin,perms in [('jan1_admin',1,[]),('jan1_limited',0,['data_management']),('jan1_denied',0,['product_management'])]:
        db.add(User(username=name,name=name,is_admin=admin,is_active=1,permissions=perms,category_permissions=['headphone'],dispatch_export_categories=['headphone'],hashed_password=security.hash_password('LocalAudit123!')))
    db.add_all([Category(code='headphone',name='耳机'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),DispatchRule(category_code='headphone',platform='jd',field='item_name',match_type='contains',value='周度验收',is_active=1)])
    model=ModelRecord(brand_code='QA',brand_name='QA',model_code='JAN1',category_code='headphone',status='active');db.add(model);db.flush()
    db.add(MatchRule(keyword='周度验收',model_id=model.id,match_type='contains',priority=1,is_active=1));db.commit()
def progress(db,job,**values):
    for k,v in values.items():
        if v is not None:setattr(job,k,v)
    if values.get('status')=='error':db.commit()
upload._update_upload_job_progress=progress
DIST=Path(os.environ.get('QA_DIST',str(OUT/'dist')))
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
(OUT/'environment.json').write_text(json.dumps({'pid':os.getpid(),'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME),'differences':['独立SQLite主库/分析库代替正式MySQL','临时PBKDF2账号，关闭统计预热/LLM/翻译；同步清洗；SQLite上传进度同事务更新']},ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
