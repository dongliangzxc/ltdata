"""Read-only release checks. Never report tokens, account information or file contents."""
import hashlib
import json
from pathlib import Path
from sqlalchemy import inspect, text
from app.models.database import SessionLocal
from app.models import schemas

with SessionLocal() as db:
    db.execute(text("SET TRANSACTION READ ONLY"))
    db.execute(text("SET SESSION MAX_EXECUTION_TIME=30000"))
    state = {"active": {}}
    for name in ("UploadDownloadJob", "UploadConfirmJob", "WorkbenchExportJob", "HistoricalImportJob",
                 "HistoricalExportJob", "ExportJob", "PublishJob", "DispatchRedispatchJob", "DispatchBatch", "CleanJobRecord"):
        model = getattr(schemas, name)
        ids = db.query(model.id).filter(model.status.in_([
            "pending", "running", "processing", "queued", "matching", "cleaning", "created"
        ])).order_by(model.id).all()
        if ids:
            state["active"][name] = [r[0] for r in ids]
    state["queued"] = db.query(schemas.CleanTaskRun.id).filter(schemas.CleanTaskRun.state.in_(["queued","running"])).count()
    state["revision"] = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    state["runtime"] = {str(f.relative_to('/app')):hashlib.sha256(f.read_bytes()).hexdigest()
                        for d in ('/app/app','/app/alembic/versions') for f in Path(d).rglob('*.py')}
    state['jobs'] = db.query(schemas.ExportJob.id).count()
    state['tables'] = [tuple(row) for row in db.execute(text("""
        SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('export_jobs','export_downloads') ORDER BY TABLE_NAME"""))]
    state['job_id_type'] = db.execute(text("""SELECT COLUMN_TYPE FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='export_jobs' AND COLUMN_NAME='id'""")).scalar_one()
    if any(t[0]=='export_downloads' for t in state['tables']):
        inspector = inspect(db.connection())
        state['unique'] = [i['column_names'] for i in inspector.get_unique_constraints('export_downloads')]
        state['fk'] = [i['referred_table'] for i in inspector.get_foreign_keys('export_downloads')]
        from app.services.export_history import history_rows
        jobs = db.query(schemas.ExportJob).order_by(schemas.ExportJob.id.desc()).all()
        rows = history_rows(db,jobs)
        state['history'] = {'count':len(rows), 'single':sum(r.clean_job_id is not None for r in rows),
            'complete':sum(bool(r.category_code and r.months and r.platforms) for r in rows),
            'example_tasks_complete':sum(bool(r.category_code and r.months and r.platforms) for r in rows
                                         if r.clean_job_id in (469,470,471,498,447,496,456))}
        assert len(jobs)==len(rows)
    print(json.dumps(state,default=str,sort_keys=True))
