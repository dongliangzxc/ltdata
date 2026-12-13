"""Bounded read-only inventory; no account credentials or business contents emitted."""
import json,hashlib
from pathlib import Path
from sqlalchemy import text,inspect
from app.models.database import engine
from app.models.schemas import ItemUrlMapping
runtime={str(p.relative_to('/app')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}
def digest(rows):return hashlib.sha256(json.dumps([list(r) for r in rows],default=str,ensure_ascii=False).encode()).hexdigest()
with engine.connect() as c:
 revision=c.execute(text('SELECT version_num FROM alembic_version')).scalar()
 mappings=dict(c.execute(text('SELECT COUNT(*),MIN(id),MAX(id) FROM item_url_mappings')).one()._mapping)
 status=[list(r) for r in c.execute(text('SELECT is_enabled,COUNT(*) FROM item_url_mappings GROUP BY is_enabled'))]
 columns=[r['name'] for r in inspect(c).get_columns('item_url_mappings') if r['name']!='data_period']
 names=','.join('`'+x+'`' for x in columns)
 first=c.execute(text('SELECT '+names+' FROM item_url_mappings ORDER BY id LIMIT 200')).all()
 last=c.execute(text('SELECT '+names+' FROM item_url_mappings ORDER BY id DESC LIMIT 200')).all()
 periods=[list(r) for r in c.execute(text('SELECT data_year,data_month,COUNT(*) FROM item_url_mappings GROUP BY data_year,data_month ORDER BY data_year,data_month'))]
 active_ids=[list(r) for r in c.execute(text("SELECT id,status FROM clean_jobs WHERE status IN ('queued','created','cleaning','matching','processing') ORDER BY id"))]
 runs=[list(r) for r in c.execute(text("SELECT id,clean_job_id,state FROM clean_task_runs WHERE state IN ('queued','running') ORDER BY id"))]
 lock_key='ltdata:clean:'+hashlib.sha256((engine.url.database or '').encode()).hexdigest()[:24]
 lock_free=c.execute(text('SELECT IS_FREE_LOCK(:key)'),{'key':lock_key}).scalar()
 jobs=[dict(r._mapping) for r in c.execute(text("SELECT id,category_code,status,row_in,row_out FROM clean_jobs WHERE status IN ('reviewing','done') AND row_out>0 ORDER BY id DESC LIMIT 15"))]
 categories=[list(r) for r in c.execute(text("SELECT category_code,COUNT(*) n FROM item_url_mappings WHERE category_code IS NOT NULL GROUP BY category_code ORDER BY n DESC LIMIT 8"))]
 auto=[list(r) for r in c.execute(text('SELECT enablement_auto,is_enabled,COUNT(*) FROM item_url_mappings GROUP BY enablement_auto,is_enabled'))] if 'enablement_auto' in {r['name'] for r in inspect(c).get_columns('item_url_mappings')} else None
 job_states=[list(r) for r in c.execute(text('SELECT status,COUNT(*) FROM clean_jobs GROUP BY status'))]
 match_sample=digest(c.execute(text('SELECT id,clean_job_id,raw_data_id,model_id,match_status,match_source FROM match_results ORDER BY id DESC LIMIT 300')).all())
 tables=[list(r) for r in c.execute(text("SELECT TABLE_NAME,AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('raw_data','cleaned_data','match_results','models','clean_jobs','item_url_mappings') ORDER BY TABLE_NAME"))]
from app.models import schemas
other_active={}
with engine.connect() as c:
 for name in ['UploadDownloadJob','UploadConfirmJob','WorkbenchExportJob','HistoricalImportJob','HistoricalExportJob','ExportJob','PublishJob']:
  model=getattr(schemas,name,None)
  if model is None:continue
  table=model.__table__;col=table.c.get('status')
  if col is None:col=table.c.get('state')
  if col is not None:
   other_active[name]=[list(r) for r in c.execute(table.select().with_only_columns(table.c.id,col).where(col.in_(['pending','queued','running','processing','created','cleaning','matching'])))]
indexes=inspect(engine).get_unique_constraints('item_url_mappings')
export_tasks=[]
with engine.connect() as c:
 for job in jobs:
  counts=[list(r) for r in c.execute(text('SELECT match_status,COUNT(*) FROM match_results WHERE clean_job_id=:job GROUP BY match_status'),{'job':job['id']})]
  invalid=c.execute(text("SELECT COUNT(*) FROM match_results mr WHERE mr.clean_job_id=:job AND mr.match_status IN ('matched','url_matched','confirmed','ai_confirmed') AND NOT EXISTS(SELECT 1 FROM models m WHERE m.id=mr.model_id)"),{'job':job['id']}).scalar()
  export_tasks.append({**job,'counts':counts,'invalid':invalid})
 export_jobs=c.execute(text('SELECT COUNT(*),MAX(id) FROM export_jobs')).one()
 export_job_sample=digest(c.execute(text('SELECT id,clean_job_id,status,token,pending_rows FROM export_jobs ORDER BY id DESC LIMIT 50')).all())
print(json.dumps({'export_tasks':export_tasks,'export_jobs':list(export_jobs),'export_job_sample_hash':export_job_sample,'unique_constraints':indexes,'other_active':other_active,'revision':revision,'runtime_hashes':runtime,'mapping_inventory':mappings,'mapping_status':status,'mapping_sample_hashes':[digest(first),digest(last)],'mapping_periods':periods,'active_ids':active_ids,'active_runs':runs,'clean_lock_free':lock_free,'review_jobs':jobs,'mapping_categories':categories,'automatic_status':auto,'job_states':job_states,'match_sample_hash':match_sample,'table_sequences':tables},default=str,ensure_ascii=False))
