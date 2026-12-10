"""Read-only deployment snapshot; no account credentials or row contents are emitted."""
import hashlib
import json
from pathlib import Path
from sqlalchemy import inspect, text
from app.models.database import SessionLocal

with SessionLocal() as db:
    state = {"revision": db.execute(text("SELECT version_num FROM alembic_version")).scalar(), "tables": {}, "active_ids": {}}
    state["user_columns"] = [c["name"] for c in inspect(db.bind).get_columns("users")]
    rows = [dict(r) for r in db.execute(text("SELECT id,username,hashed_password,is_admin,is_active,permissions,category_permissions FROM users ORDER BY id")).mappings()]
    state["users_existing_fields_sha256"] = hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()
    state["users"] = len(rows)
    state["admins"] = sum(r["is_admin"] == 1 for r in rows)
    if "dispatch_export_categories" in state["user_columns"]:
        state["nonempty_download_grants"] = db.execute(text("SELECT count(*) FROM users WHERE dispatch_export_categories IS NOT NULL AND JSON_LENGTH(dispatch_export_categories)>0")).scalar()
    for table in ["categories", "upload_files", "dispatch_batches", "workbench_export_jobs", "clean_jobs", "clean_task_runs", "publish_jobs"]:
        state["tables"][table] = dict(db.execute(text(f"SELECT count(*) AS total,max(id) AS max_id FROM {table}")).mappings().one())
    for table in ["raw_data", "dispatch_items", "match_results"]:
        state["tables"][table] = {"max_id": db.execute(text(f"SELECT max(id) FROM {table}")).scalar()}
    for table in ["upload_confirm_jobs", "upload_download_jobs", "workbench_export_jobs", "export_jobs", "historical_import_jobs", "historical_export_jobs", "publish_jobs", "dispatch_redispatch_jobs", "dispatch_batches"]:
        state["active_ids"][table] = [r[0] for r in db.execute(text(f"SELECT id FROM {table} WHERE status IN ('pending','running','processing','queued') ORDER BY id"))]
    state["active_ids"]["clean_task_runs"] = [r[0] for r in db.execute(text("SELECT id FROM clean_task_runs WHERE state IN ('queued','running') ORDER BY id"))]
    state["active_ids"]["clean_jobs"] = [r[0] for r in db.execute(text("SELECT id FROM clean_jobs WHERE status IN ('cleaning','matching','created') ORDER BY id"))]
    state["runtime_hashes"] = {str(p.relative_to("/app")): hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}
    print(json.dumps(state, ensure_ascii=False, default=str))
