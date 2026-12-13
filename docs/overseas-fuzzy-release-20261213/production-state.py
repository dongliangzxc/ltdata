"""Read-only deployment inventory; emit only bounded counts, IDs and hashes."""
import hashlib,json
from pathlib import Path
from sqlalchemy import text
from app.models.database import SessionLocal
from app.models import schemas as s

def digest(rows):
 return hashlib.sha256(json.dumps([list(row) for row in rows],ensure_ascii=False,default=str).encode()).hexdigest()
with SessionLocal() as db:
 state={'revision':db.execute(text('SELECT version_num FROM alembic_version')).scalar(),'tables':{},'active_ids':{},'runtime_hashes':{str(p.relative_to('/app')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}}
 for table in ['categories','dispatch_rules','dispatch_batches','upload_files','clean_jobs','workbench_export_jobs','monthly_exchange_rates']:
  state['tables'][table]=list(db.execute(text(f'SELECT COUNT(*),MAX(id) FROM {table}')).one())
 for table in ['raw_data','dispatch_items','cleaned_data','match_results','models','item_url_mappings']:
  state['tables'][table]=[db.execute(text(f'SELECT MAX(id) FROM {table}')).scalar()]
 state['dispatch_rule_hash']=digest(db.execute(text('SELECT * FROM dispatch_rules ORDER BY id')).all())
 state['raw_sample_hash']=digest(db.execute(text('SELECT id,file_id,month,week_of_month,platform,country_code,price,sales_qty,sales_amount FROM raw_data ORDER BY id DESC LIMIT 300')).all())
 state['dispatch_sample_hash']=digest(db.execute(text('SELECT id,batch_id,raw_data_id,category_code,matched_rule_id FROM dispatch_items ORDER BY id DESC LIMIT 300')).all())
 state['mapping_sample_hash']=digest(db.execute(text('SELECT id,is_enabled,enablement_auto,data_year,data_month FROM item_url_mappings ORDER BY id DESC LIMIT 300')).all())
 for name in ['UploadDownloadJob','UploadConfirmJob','WorkbenchExportJob','HistoricalImportJob','HistoricalExportJob','ExportJob','PublishJob','DispatchRedispatchJob','DispatchBatch','CleanJobRecord']:
  model=getattr(s,name);state['active_ids'][name]=[r[0] for r in db.query(model.id).filter(model.status.in_(['pending','running','processing','queued'])).all()]
 state['active_ids']['CleanTaskRun']=[r[0] for r in db.query(s.CleanTaskRun.id).filter(s.CleanTaskRun.state.in_(['queued','running'])).all()]
 state['active_ids']['Cleaning']=[r[0] for r in db.query(s.CleanJobRecord.id).filter(s.CleanJobRecord.status.in_(['cleaning','matching','created'])).all()]
 state['month']=db.execute(text('SELECT MAX(month) FROM raw_data')).scalar()
 print(json.dumps(state,ensure_ascii=False,default=str))
