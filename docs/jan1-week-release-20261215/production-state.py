"""Read-only deployment inventory; emit only bounded counts, IDs and hashes."""
import hashlib,json
from pathlib import Path
from sqlalchemy import text
from app.models.database import SessionLocal
from app.models import schemas as s
from app.models.analytics_db import AnalyticsSession

def digest(rows):
 return hashlib.sha256(json.dumps([list(row) for row in rows],ensure_ascii=False,default=str).encode()).hexdigest()
with SessionLocal() as db:
 state={'revision':db.execute(text('SELECT version_num FROM alembic_version')).scalar(),'tables':{},'active_ids':{},'runtime_hashes':{str(p.relative_to('/app')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}}
 for table in ['categories','dispatch_rules','dispatch_batches','upload_files','clean_jobs','workbench_export_jobs','monthly_exchange_rates','item_exclusions']:
  state['tables'][table]=list(db.execute(text(f'SELECT COUNT(*),MAX(id) FROM {table}')).one())
 for table in ['raw_data','dispatch_items','cleaned_data','filtered_items','match_results','models','item_url_mappings']:
  state['tables'][table]=[db.execute(text(f'SELECT MAX(id) FROM {table}')).scalar()]
 state['archive_status_counts']=[list(r) for r in db.execute(text('SELECT clean_job_id,is_recovered,COUNT(*) FROM filtered_items GROUP BY clean_job_id,is_recovered ORDER BY clean_job_id,is_recovered')).all()]
 state['exclusion_sample_hash']=digest(db.execute(text('SELECT * FROM item_exclusions ORDER BY id DESC LIMIT 300')).all())
 state['filtered_sample_hash']=digest(db.execute(text('SELECT id,raw_data_id,clean_job_id,is_recovered,recovered_at,matched_keyword,matched_reason FROM filtered_items ORDER BY id DESC LIMIT 300')).all())
 state['review_sample_hash']=digest(db.execute(text('SELECT id,clean_job_id,raw_data_id,match_status,model_id FROM match_results ORDER BY id DESC LIMIT 300')).all())
 state['archive_jobs']=[dict(r) for r in db.execute(text('SELECT j.id,j.category_code,count(*) AS archive_count FROM clean_jobs j JOIN filtered_items f ON f.clean_job_id=j.id WHERE f.is_recovered=0 GROUP BY j.id,j.category_code ORDER BY archive_count DESC LIMIT 20')).mappings()]
 state['sample_jobs']=[dict(r) for r in db.execute(text('SELECT id,category_code,status,row_out FROM clean_jobs WHERE row_out>0 ORDER BY id DESC LIMIT 20')).mappings()]
 state['dispatch_rule_hash']=digest(db.execute(text('SELECT * FROM dispatch_rules ORDER BY id')).all())
 state['raw_sample_hash']=digest(db.execute(text('SELECT id,file_id,month,week_of_month,platform,sales_qty,sales_amount FROM raw_data ORDER BY id DESC LIMIT 300')).all())
 state['dispatch_sample_hash']=digest(db.execute(text('SELECT id,batch_id,raw_data_id,category_code,matched_rule_id FROM dispatch_items ORDER BY id DESC LIMIT 300')).all())
 state['mapping_sample_hash']=digest(db.execute(text('SELECT id,is_enabled,enablement_auto,data_year,data_month FROM item_url_mappings ORDER BY id DESC LIMIT 300')).all())
 for name in ['UploadDownloadJob','UploadConfirmJob','WorkbenchExportJob','HistoricalImportJob','HistoricalExportJob','ExportJob','PublishJob','DispatchRedispatchJob','DispatchBatch','CleanJobRecord']:
  model=getattr(s,name);state['active_ids'][name]=[r[0] for r in db.query(model.id).filter(model.status.in_(['pending','running','processing','queued'])).all()]
 state['active_ids']['CleanTaskRun']=[r[0] for r in db.query(s.CleanTaskRun.id).filter(s.CleanTaskRun.state.in_(['queued','running'])).all()]
 state['active_ids']['Cleaning']=[r[0] for r in db.query(s.CleanJobRecord.id).filter(s.CleanJobRecord.status.in_(['cleaning','matching','created'])).all()]
 state['month']=db.execute(text('SELECT MAX(month) FROM raw_data')).scalar()
 state['raw_row_count']=db.execute(text('SELECT COUNT(*) FROM raw_data')).scalar()
 state['cleaned_row_count']=db.execute(text('SELECT COUNT(*) FROM cleaned_data')).scalar()
 state['week_columns']={}
 for name in ['raw_data','cleaned_data','clean_jobs']:
  state['week_columns'][name]=list(db.execute(text("SELECT COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=:name AND COLUMN_NAME='week_of_month'"),{'name':name}).one())
 with AnalyticsSession() as analytics:
  state['published_row_count']=analytics.execute(text('SELECT COUNT(*) FROM published_items')).scalar()
  state['week_columns']['published_items']=list(analytics.execute(text("SELECT COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='published_items' AND COLUMN_NAME='week_of_month' ")).one())
 print(json.dumps(state,ensure_ascii=False,default=str))
