"""Read-only production inventory; never includes account credentials or product content."""
import hashlib
import json
from pathlib import Path
from sqlalchemy import inspect, text
from app.models.database import SessionLocal
from app.models import schemas as s

with SessionLocal() as db:
    state = {'revision': db.execute(text('SELECT version_num FROM alembic_version')).scalar(), 'tables': {}, 'active': {}, 'active_ids': {}}
    small = ['categories', 'users', 'upload_files', 'upload_confirm_jobs', 'upload_download_jobs', 'clean_jobs', 'workbench_export_jobs', 'publish_jobs', 'clean_task_runs', 'item_exclusions', 'metadata_specs', 'models']
    for table in small:
        state['tables'][table] = dict(db.execute(text(f'SELECT count(*) AS total,max(id) AS max_id FROM {table}')).mappings().one())
    for table in ['raw_data', 'dispatch_items', 'dispatch_batches', 'cleaned_data', 'filtered_items', 'match_results', 'model_specs']:
        state['tables'][table] = {'max_id': db.execute(text(f'SELECT max(id) FROM {table}')).scalar()}
    for name in ['UploadDownloadJob', 'UploadConfirmJob', 'WorkbenchExportJob', 'HistoricalImportJob', 'HistoricalExportJob', 'ExportJob', 'PublishJob', 'DispatchRedispatchJob', 'DispatchBatch', 'CleanJobRecord']:
        model = getattr(s, name)
        rows = db.query(model.id).filter(model.status.in_(['pending', 'running', 'processing', 'queued'])).all()
        state['active'][name] = len(rows)
        state['active_ids'][name] = [r[0] for r in rows]
    state['active_ids']['CleanTaskRun'] = [r[0] for r in db.query(s.CleanTaskRun.id).filter(s.CleanTaskRun.state.in_(['queued', 'running'])).all()]
    state['active']['CleanTaskRun'] = len(state['active_ids']['CleanTaskRun'])
    state['active_ids']['Cleaning'] = [r[0] for r in db.query(s.CleanJobRecord.id).filter(s.CleanJobRecord.status.in_(['cleaning', 'matching', 'created'])).all()]
    state['active']['Cleaning'] = len(state['active_ids']['Cleaning'])
    state['required_specs'] = [dict(r) for r in db.execute(text("SELECT category_code,spec_name,spec_type,required FROM metadata_specs ORDER BY category_code,id")).mappings()]
    state['sample_jobs'] = [dict(r) for r in db.execute(text("SELECT id,category_code,status,row_out,week_of_month FROM clean_jobs WHERE category_code IN ('tablet','projector','headphone','vrar','power_bank') AND row_out>0 ORDER BY id DESC LIMIT 18")).mappings()]
    state['target_job'] = [dict(r) for r in db.execute(text('SELECT id,category_code,status,row_out FROM clean_jobs WHERE id=299')).mappings()]
    state['target_statuses'] = [dict(r) for r in db.execute(text('SELECT match_status,count(*) AS total FROM match_results WHERE clean_job_id=299 GROUP BY match_status')).mappings()]
    state['staged_statuses'] = [dict(r) for r in db.execute(text("SELECT match_status,count(*) AS total FROM match_results WHERE match_status IN ('model_pending','attrs_pending') GROUP BY match_status")).mappings()]
    state['review_table_exists'] = inspect(db.bind).has_table('model_review_batches')
    if state['review_table_exists']:
        state['tables']['model_review_batches'] = dict(db.execute(text('SELECT count(*) AS total,max(id) AS max_id FROM model_review_batches')).mappings().one())
    from app.models.analytics_db import AnalyticsSession
    with AnalyticsSession() as adb:
        for table in ['published_items', 'published_item_specs']:
            state['tables']['analytics.' + table] = dict(adb.execute(text(f'SELECT count(*) AS total,max(id) AS max_id FROM {table}')).mappings().one())
    state['runtime_hashes'] = {str(p.relative_to('/app')): hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}
    print(json.dumps(state, ensure_ascii=False, default=str))
