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
    state['sample_jobs'] = [dict(r) for r in db.execute(text("SELECT id,category_code,status,row_out,week_of_month FROM clean_jobs WHERE category_code IN ('tablet','projector','headphone','vrar','power_bank','camera') AND row_out>0 ORDER BY id DESC LIMIT 18")).mappings()]
    state['target_job'] = [dict(r) for r in db.execute(text('SELECT id,category_code,status,row_out FROM clean_jobs WHERE id=299')).mappings()]
    state['target_statuses'] = [dict(r) for r in db.execute(text('SELECT match_status,count(*) AS total FROM match_results WHERE clean_job_id=299 GROUP BY match_status')).mappings()]
    state['staged_statuses'] = [dict(r) for r in db.execute(text("SELECT match_status,count(*) AS total FROM match_results WHERE match_status IN ('model_pending','attrs_pending') GROUP BY match_status")).mappings()]
    state['review_table_exists'] = inspect(db.bind).has_table('model_review_batches')
    if state['review_table_exists']:
        state['tables']['model_review_batches'] = dict(db.execute(text('SELECT count(*) AS total,max(id) AS max_id FROM model_review_batches')).mappings().one())
    state['series_examples'] = [dict(r) for r in db.execute(text("SELECT id,brand_code,model_code,model_name,series,category_code FROM models WHERE series IS NOT NULL AND TRIM(series)<>'' AND brand_code IN ('无品牌','其他品牌','其他','未知品牌','未知','未识别品牌','UNKNOWN','OTHER','OTHERS') ORDER BY CASE WHEN category_code='camera' THEN 0 ELSE 1 END,id LIMIT 16")).mappings()]
    state['review_jobs'] = [dict(r) for r in db.execute(text("SELECT j.id,j.category_code,sum(m.match_status='pending') AS pending_count,sum(m.match_status IN ('matched','confirmed') AND (m.model_id IS NULL OR NOT EXISTS(SELECT 1 FROM models mo WHERE mo.id=m.model_id))) AS invalid_count FROM clean_jobs j JOIN match_results m ON m.clean_job_id=j.id WHERE j.category_code IN (SELECT DISTINCT category_code FROM models WHERE series IS NOT NULL AND TRIM(series)<>'' AND brand_code IN ('无品牌','其他品牌','其他','未知品牌','未知','未识别品牌','UNKNOWN','OTHER','OTHERS')) GROUP BY j.id,j.category_code HAVING pending_count>0 ORDER BY CASE WHEN j.category_code='camera' THEN 0 ELSE 1 END,j.id DESC LIMIT 12")).mappings()]
    state['spec_order'] = [dict(r) for r in db.execute(text('SELECT id,sort_order FROM metadata_specs ORDER BY id')).mappings()]
    state['countries'] = [dict(r) for r in db.execute(text('SELECT code,name_cn,is_active FROM countries ORDER BY code')).mappings()]
    state['overseas_examples'] = []
    for country_code, in db.execute(text("SELECT DISTINCT country_code FROM raw_data WHERE country_code IS NOT NULL AND country_code<>'CN' ORDER BY country_code")):
        row = db.execute(text("SELECT r.country_code,m.id,m.clean_job_id,m.match_status FROM match_results m JOIN raw_data r ON r.id=m.raw_data_id JOIN clean_jobs j ON j.id=m.clean_job_id WHERE r.country_code=:code AND m.is_disabled=0 AND j.status<>'archived' ORDER BY CASE WHEN m.match_status='pending' THEN 0 WHEN m.match_status='matched' THEN 1 ELSE 2 END,m.id DESC LIMIT 1"), {'code':country_code}).mappings().first()
        if row: state['overseas_examples'].append(dict(row))
    state['overseas_filtered'] = [dict(r) for r in db.execute(text("SELECT f.id,f.clean_job_id,r.country_code FROM filtered_items f JOIN raw_data r ON r.id=f.raw_data_id WHERE r.country_code IS NOT NULL AND r.country_code<>'CN' AND f.is_recovered=0 ORDER BY f.id DESC LIMIT 4")).mappings()]
    state['overseas_cleaned'] = [dict(r) for r in db.execute(text("SELECT country_code,MAX(id) AS id FROM cleaned_data WHERE country_code IS NOT NULL AND country_code<>'CN' GROUP BY country_code ORDER BY country_code")).mappings()]
    from app.models.analytics_db import AnalyticsSession
    with AnalyticsSession() as adb:
        for table in ['published_items', 'published_item_specs']:
            state['tables']['analytics.' + table] = dict(adb.execute(text(f'SELECT count(*) AS total,max(id) AS max_id FROM {table}')).mappings().one())
    state['runtime_hashes'] = {str(p.relative_to('/app')): hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}
    print(json.dumps(state, ensure_ascii=False, default=str))
