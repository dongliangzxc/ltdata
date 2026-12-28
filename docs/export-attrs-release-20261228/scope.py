"""Read-only counts for the requested month. Do not start exports or write download history."""
from sqlalchemy import text, func
from app.models.database import SessionLocal
from app.models.schemas import CleanJobRecord, MatchResult
from app.services.export_history import clean_scopes
from app.services.export_completion import ensure_export_tasks_complete
from inspect import signature
import json

with SessionLocal() as db:
    db.execute(text('SET TRANSACTION READ ONLY'))
    db.execute(text('SET SESSION MAX_EXECUTION_TIME=15000'))
    tasks = db.query(CleanJobRecord).filter(CleanJobRecord.category_code=='projector',
                                           CleanJobRecord.platform=='douyin',
                                           CleanJobRecord.week_of_month==0).all()
    scopes = clean_scopes(db, tasks)
    result = []
    for task in tasks:
        if scopes[task.id]['months'] != [202611]:
            continue
        counts = dict(db.query(MatchResult.match_status,func.count()).filter(
            MatchResult.clean_job_id==task.id).group_by(MatchResult.match_status).all())
        result.append(dict(id=task.id,status=task.status,counts=counts))
    print(json.dumps(dict(monthly_guard='task_export' in signature(ensure_export_tasks_complete).parameters,
                          sample=result,month=202611,platform='douyin',category='projector')))
