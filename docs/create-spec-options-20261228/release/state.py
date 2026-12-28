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
    state["runtime"] = {str(f.relative_to('/app')):hashlib.sha256(f.read_bytes()).hexdigest()
                        for d in ('/app/app','/app/alembic/versions') for f in Path(d).rglob('*.py')}
    from app.services import spec_suggestions
    if hasattr(spec_suggestions, "creation_spec_suggestions"):
        definition = db.query(schemas.MetadataSpec).filter(
            schemas.MetadataSpec.spec_name == 'AI功能'
        ).order_by(schemas.MetadataSpec.id).first()
        if not definition:
            definition = db.query(schemas.MetadataSpec).order_by(schemas.MetadataSpec.id).first()
        assert definition
        items = spec_suggestions.creation_spec_suggestions(db, definition, '')
        assert len(items) <= 20 and len(set(x.casefold() for x in items)) == len(items)
        if items:
            hits = spec_suggestions.creation_spec_suggestions(db, definition, items[0][:60])
            assert hits
        state["option_count"] = len(items)
    print(json.dumps(state,default=str,sort_keys=True))
