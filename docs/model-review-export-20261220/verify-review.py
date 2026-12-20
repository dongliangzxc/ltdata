"""Read-only MySQL smoke check. Never export, create batches or submit approvals."""
from sqlalchemy import func, text
from app.models.database import SessionLocal
from app.models.schemas import MatchResult, RawDataRecord, ModelReviewBatch
from app.api.model_review_api import ExportIn, base_query, keyword_filter, group_key, MODEL_PENDING
from app.services.model_review_export import SHEET_DATA_ROWS

assert ExportIn(all_matching=True, expected_count=5101, expected_groups=101).all_matching
assert ExportIn(groups=[dict(key=1, status=MODEL_PENDING, count=5001)]).groups[0].count == 5001
assert SHEET_DATA_ROWS == 1048575
with SessionLocal() as db:
    db.execute(text('SET TRANSACTION READ ONLY'))
    db.execute(text('SET SESSION MAX_EXECUTION_TIME=10000'))
    jobs = [r[0] for r in db.query(MatchResult.clean_job_id).filter_by(
        match_status=MODEL_PENDING, is_disabled=0).order_by(MatchResult.id.desc()).limit(1)]
    for jid in set(jobs+[455]):
        scope = keyword_filter(base_query(db,jid),'').filter(MatchResult.match_status == MODEL_PENDING)
        counts = scope.with_entities(group_key(),func.count()).group_by(group_key()).all()
        total = db.query(MatchResult.id).join(RawDataRecord,RawDataRecord.id==MatchResult.raw_data_id).filter(
            MatchResult.clean_job_id==jid, MatchResult.match_status==MODEL_PENDING, MatchResult.is_disabled==0).count()
        assert total == sum(n for _,n in counts)
        print("MySQL pending products:",total,"groups:",len(counts))
    previous = db.query(ModelReviewBatch.snapshot).order_by(ModelReviewBatch.created_at.desc()).limit(5)
    for (snapshot,) in previous:
        assert ('rows' in snapshot and 'models' in snapshot) or ('parts' in snapshot and 'count' in snapshot)
    db.rollback()
print("Read-only review verification passed")
