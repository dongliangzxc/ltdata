"""Read-only summary, never export business rows or connection parameters."""
import json, hashlib
from pathlib import Path
from sqlalchemy import text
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
    state["column"] = list(db.execute(text("""SELECT column_type, is_nullable FROM information_schema.columns
        WHERE table_schema=DATABASE() AND table_name='match_results' AND column_name='sales_coefficient'""")).one())
    state["signatures"] = list(db.execute(text("""SELECT COUNT(*), COUNT(sales_coefficient),
        COALESCE(SUM(sales_coefficient),0),
        BIT_XOR(CRC32(CONCAT(id, ':', COALESCE(CAST(sales_coefficient AS CHAR),'NULL'))))
        FROM match_results""")).one())
    state["runtime"] = {str(f.relative_to('/app')):hashlib.sha256(f.read_bytes()).hexdigest()
                        for d in ('/app/app','/app/alembic/versions') for f in Path(d).rglob('*.py')}
    print(json.dumps(state,default=str,sort_keys=True))
