"""Only output service code hashes, aggregate status and task totals."""
from pathlib import Path
import hashlib,json
from sqlalchemy import text
from app.models import schemas as s
from app.models.database import SessionLocal
with SessionLocal() as db:
    db.execute(text('SET TRANSACTION READ ONLY'))
    db.execute(text('SET SESSION MAX_EXECUTION_TIME=10000'))
    state=dict(revision=db.execute(text("SELECT version_num FROM alembic_version")).scalar_one(), active_ids={},
        runtime_hashes={str(p.relative_to('/app')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')})
    for name in ['UploadDownloadJob','UploadConfirmJob','WorkbenchExportJob','HistoricalImportJob','HistoricalExportJob','ExportJob','PublishJob','DispatchRedispatchJob','DispatchBatch','CleanJobRecord']:
        model=getattr(s,name)
        state['active_ids'][name]=[r[0] for r in db.query(model.id).filter(model.status.in_(['pending','running','processing','queued','matching','cleaning','created'])).order_by(model.id)]
    state['active_ids']['CleanTaskRun']=[r[0] for r in db.query(s.CleanTaskRun.id).filter(s.CleanTaskRun.state.in_(['queued','running']))]
    state['task']=list(db.execute(text('select row_in,row_out,row_filtered from clean_jobs where id=301')).one())
    state['members']=db.execute(text('select count(*) from clean_job_items where clean_job_id=301')).scalar_one()
    state['matched']=db.execute(text('select count(*) from match_results where clean_job_id=301')).scalar_one()
    state['batch']=list(db.execute(text('select total_rows, dispatched_rows, unmatched_rows from dispatch_batches where id=818')).one())
    print(json.dumps(state,sort_keys=True))
