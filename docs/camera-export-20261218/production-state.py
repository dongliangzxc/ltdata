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
    state['tasks']=[list(r) for r in db.execute(text('select id,row_in,row_out,row_filtered from clean_jobs where id in (454,455) order by id'))]
    state['spec_hash']=hashlib.sha256(json.dumps([list(r) for r in db.execute(text('select id,spec_name,spec_value from model_specs where model_id=316016 order by id'))]).encode()).hexdigest()
    print(json.dumps(state,sort_keys=True))
