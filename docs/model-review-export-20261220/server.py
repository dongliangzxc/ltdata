"""Disposable real service, current built frontend, isolated DBs and accounts."""
import os,sys,tempfile,json,socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/model-review-export-20261220/browser'))).resolve()
OUT.mkdir(parents=True, exist_ok=True)
RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-review-export-'))
with socket.socket() as s:s.bind(('127.0.0.1',0));PORT=s.getsockname()[1]
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='temporary-model-review-qa')
sys.path.insert(0,str(ROOT/'backend'))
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
# Only old MySQL ISNULL() expressions require a SQL syntax adapter on SQLite.
# New amount sorting uses portable IS NULL expressions without this adapter.
from sqlalchemy import event
import re
@event.listens_for(engine, 'before_cursor_execute', retval=True)
def sqlite_legacy_isnull(conn,cursor,statement,parameters,context,executemany):
    return re.sub(r'isnull\((\w+\.\w+)\)',r'(\1 IS NULL)',statement,flags=re.I),parameters
ids={}
with SessionLocal() as db:
    for name,admin,perms,cats in [('admin_test',1,['processing_workbench','product_management'],[]),
                                 ('processor_test',0,['processing_workbench'],['camera']),
                                 ('denied_test',0,['product_management'],['camera'])]:
        db.add(User(username=name,name=name,is_admin=admin,is_active=1,permissions=perms,category_permissions=cats,
                    hashed_password=security.hash_password(os.environ['QA_PASSWORD'])))
    db.add_all([Category(code='camera',name='摄像头'),Category(code='tablet',name='平板'),
                BrandRecord(brand_code='QA',brand_name='QA',status='active'),
                MetadataSpec(category_code='camera', spec_name='颜色',spec_type='文本型',required=1)])
    for mid in range(1,102):
        db.add(ModelRecord(id=mid, brand_code='QA', model_code=f'CAM-{mid:03}',category_code='camera',status='active'))
    db.add(ModelSpec(model_id=101,spec_name='颜色',spec_value='绿色'))
    for jid,cat in [(1,'camera'),(2,'camera'),(3,'tablet')]:
        db.add(UploadFileRecord(id=jid,filename=f'review-{jid}.csv',platform='jd',status='done',month_range='202612',country_code='CN'))
        db.add(CleanJobRecord(id=jid,task_name=f'核对导出-{jid}',file_ids=[jid],category_code=cat,
                             dispatch_category_code=cat,platform='jd',status='reviewing',source_scope={'months':[202612]},
                             rules={'dedup':True},row_in=5104 if jid==1 else 1,row_out=5104 if jid==1 else 1,row_filtered=0))
    db.flush()
    raw,clean,items,matches=[],[],[],[]
    for i in range(1,5107):
        mid=1 if i<=5001 or i>5101 else i-5000
        jid=max(1,i-5103)
        title=('范围外' if i==5102 else '命中')+f'-{i:04}'
        raw.append(dict(id=i,file_id=jid,country_code='CN',platform='jd',month=202612,week_of_month=0,
                        item_id=f'SKU{i}',item_name=title,item_url=f'https://example.invalid/{i}',brand_raw='QA',sales_qty=2))
        clean.append(dict(clean_job_id=jid,raw_data_id=i,item_name=title,sales_qty=2,brand_std='QA'))
        items.append(dict(clean_job_id=jid,raw_data_id=i,category_code='tablet' if jid==3 else 'camera',platform='jd'))
        matches.append(dict(id=i,clean_job_id=jid,raw_data_id=i,model_id=mid,match_status='confirmed' if i==5103 else 'model_pending',
                            is_disabled=int(i==5104),matched_by='manual',match_source='manual',brand_identified=1))
    for model, rows in [(RawDataRecord,raw),(CleanedDataRecord,clean),(CleanJobItemRecord,items),(MatchResult,matches)]:
        db.bulk_insert_mappings(model,rows)
    db.commit()
DIST=Path(os.environ['QA_DIST'])
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
info={'pid':os.getpid(),'url':f'http://127.0.0.1:{PORT}','runtime':str(RUNTIME)}
(OUT/'environment.json').write_text(json.dumps(info,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
