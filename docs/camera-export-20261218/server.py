"""Real app + disposable SQLite; production-derived definitions/specs, synthetic business rows."""
import os,sys,json,tempfile,importlib.util
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/camera-export-release-20261218')); OUT.mkdir(parents=True,exist_ok=True); RUNTIME=Path(tempfile.mkdtemp(prefix='luotu-export-specs-'))
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='isolated-export-specs-acceptance')
sys.path.insert(0,os.environ.get('QA_BACKEND',str(ROOT/'backend')))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import User,Category,BrandRecord,ModelRecord,ModelSpec,MetadataSpec,RawDataRecord,CleanJobRecord,CleanJobItemRecord,CleanedDataRecord,MatchResult,ExportJob,CategoryCustomField
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:c.exec_driver_sql('PRAGMA journal_mode=WAL')
data=json.loads((Path(__file__).parent/'fixtures.json').read_text()); ids={}
with SessionLocal() as db:
 for name,admin,perms,cats in [('export_admin',1,[],[]),('export_reader',0,['product_management','processing_workbench'],['camera']),('export_denied',0,['processing_workbench'],['camera'])]:
  db.add(User(username=name,name=name,is_active=1,is_admin=admin,permissions=perms,category_permissions=cats,hashed_password=security.hash_password('LocalAudit123!')))
 db.add_all([Category(code='camera',name='监控摄像头'),Category(code='other',name='其他'),BrandRecord(brand_code='萤石',brand_name='萤石',status='active')])
 for d in data['definitions']:
  if d['category_code']=='camera':db.add(MetadataSpec(**d,spec_type='text'))
 db.add(MetadataSpec(category_code='camera',spec_name='没有维护的属性',spec_type='text',sort_order=40))
 model=ModelRecord(brand_code='萤石',brand_name='萤石',series='C6C',model_code='500万',model_name='500万',category_code='camera',status='active');db.add(model);db.flush();ids['model']=model.id
 for d in data['specs']:
  db.add(ModelSpec(model_id=model.id,spec_name=d['spec_name'],spec_value=d['spec_value']))
 db.add(CategoryCustomField(category_code='camera',field_key='audit',field_label='验收扩展列',field_type='text',default_value='默认值',is_active=1,export=1,sort_order=0))
 for key,cat,month,week,statuses in [('main','camera',202611,None,['url_matched','matched','confirmed','ai_confirmed']),('other_month','camera',202610,None,['confirmed']),('weekly','camera',202611,45,['confirmed']),('unfinished','camera',202612,None,['pending']),('hidden','other',202611,None,['confirmed']),('jd','camera',202611,None,['confirmed'])]:
  platform='jd' if key=='jd' else 'tmall'
  job=CleanJobRecord(task_name='导出属性验收-'+key,category_code=cat,dispatch_category_code=cat,platform=platform,week_of_month=week,status='reviewing',source_scope={'months':[month]},row_in=len(statuses),row_out=len(statuses),row_filtered=0,row_duplicated=0);db.add(job);db.flush();ids[key]=job.id
  for i,status in enumerate(statuses):
   raw=RawDataRecord(file_id=1,item_id=('10073307786457' if key in ('main','jd') and i==0 else f'{key}-{i}'),item_name=f'导出属性验收{key}{i}',item_url='https://detail.tmall.com/item.htm?id=10073307786457',country_code='CN',platform=platform,month=month,week_of_month=week,brand_raw='萤石',sales_qty=10,sales_amount=1000,price=100);db.add(raw);db.flush()
   db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code=cat,platform=platform))
   db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=raw.id,brand_std='萤石',platform=platform,month=month,sales_qty=10))
   mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=model.id,match_status=status,is_disabled=0,brand_identified=1);db.add(mr);db.flush()
   if key=='main' and i==0:ids['match']=mr.id
 db.commit()
 # Old file demonstrates immutable historical downloads. Executes saved pre-fix exporter locally.
 baseline=Path(os.environ.get('QA_BASELINE_EXPORTER',OUT/'exporter-before.py'))
 if not baseline.exists():
  import subprocess
  baseline.write_bytes(subprocess.check_output(['git','show','30143c0:backend/app/services/exporter.py'],cwd=ROOT))
 spec=importlib.util.spec_from_file_location('baseline_exporter',baseline);old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
 f=old.export_match_job(db,ids['main'],'旧导出样本')[0]
 e=ExportJob(clean_job_id=ids['main'],status='done',filename_prefix='旧导出样本',filename=f['filename'],token=f['token'],rows=f['rows'],pending_rows=0);db.add(e);db.commit();ids['old_export']=e.id
DIST=Path(os.environ.get('QA_DIST',ROOT/'frontend/dist')).resolve()
@app.middleware('http')
async def ui(request,call_next):
 if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
 p=(DIST/request.url.path.lstrip('/')).resolve()
 return FileResponse(p if p.is_relative_to(DIST) and p.is_file() else DIST/'index.html')
(OUT/'environment.json').write_text(json.dumps({'url':f'http://127.0.0.1:{os.environ.get("QA_PORT","8186")}','runtime':str(RUNTIME),'ids':ids,'differences':['独立SQLite主库与分析库；正式为MySQL','临时账号及PBKDF2哈希','关闭统计预热、后台清洗、翻译和LLM；真实导出线程及业务API','仅监控摄像头字段/规格取自只读快照，商品和任务均为隔离样本']},ensure_ascii=False,indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=int(os.environ.get('QA_PORT','8186')))
