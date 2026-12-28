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
    inspector = inspect(db.connection())
    cols = {c["name"]:str(c["type"]) for c in inspector.get_columns("match_results")}
    state["cols"] = {k:cols[k] for k in ("task_specs","prev_task_specs") if k in cols}
    state["rules"] = inspector.has_table("attribute_checks")
    state["index"] = [i["column_names"] for i in inspector.get_indexes("match_results") if i["name"]=="idx_match_reuse"]
    state["size"] = db.execute(text("SELECT TABLE_ROWS FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='match_results'")).scalar()
    state["mysql"] = db.execute(text("SELECT VERSION()")).scalar()
    if state["rules"] and state["cols"] and hasattr(schemas,"AttributeCheck"):
        from app.services.attribute_checks import active_rules, current_specs
        assert current_specs("smart_lock",{"掌静脉开锁":"支持"})["掌静脉"]=="支持"
        db.query(schemas.MatchResult.id,schemas.MatchResult.task_specs,schemas.MatchResult.prev_task_specs).limit(1).all()
        db.query(schemas.AttributeCheck.id).limit(1).all()
    state['reports'] = {name: inspector.has_table(name) for name in ('monthly_templates', 'monthly_runs')}
    if state['revision'] == 'monthly_reports_20261228':
        db.execute(text('SELECT id, owner_id, category_code, name, version, design FROM monthly_templates LIMIT 0'))
        db.execute(text('SELECT id, owner_id, category_code, status, result, error, created_at FROM monthly_runs LIMIT 0'))
    print(json.dumps(state,default=str,sort_keys=True))
