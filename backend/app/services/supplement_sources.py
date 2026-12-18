"""Resolve existing raw rows without replacing uploads, snapshots or match results."""
from collections import defaultdict
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import and_, or_

from app.core.permissions import PERMISSION_DATA_MANAGEMENT, user_has_permission
from app.models.schemas import (
    CleanDuplicateRecord, CleanJobItemRecord, CleanedDataRecord, DispatchBatch,
    DispatchItem, FilteredItem, MatchResult, RawDataRecord, UploadFileRecord,
)


def split_sources(db, candidates, *, country, platform, month, week, category, job_id):
    """Return new inputs and reusable (raw_id, file_id) pairs. Caller dedupes the file."""
    raw = RawDataRecord
    keys = [str(r["item_id"]) for r in candidates if r.get("item_id") is not None]
    existing, reuse = set(), []
    for start in range(0, len(keys), 5000):
        chunk = keys[start:start + 5000]
        rows = db.query(raw.item_id, raw.id, raw.file_id).filter(
            raw.country_code == country, raw.platform == platform, raw.month == month,
            raw.week_of_month == week, raw.item_id.in_(chunk),
        ).all()
        if not rows:
            continue
        ids = [row.id for row in rows]
        existing.update(row.item_id for row in rows)
        snap = CleanJobItemRecord
        owners = db.query(snap.raw_data_id, snap.clean_job_id).filter(
            snap.raw_data_id.in_(ids),
            or_(snap.clean_job_id == job_id, snap.category_code == category),
        ).all()
        if any(owner != job_id for _, owner in owners):
            raise HTTPException(409, "该品类已有其他任务收录文件中的商品，请核对任务后再补充")
        used = {rid for rid, _ in owners}
        # Transfers and legacy jobs can have results without a corresponding snapshot.
        remaining = set(ids) - used
        if remaining:
            for model in (MatchResult, CleanedDataRecord, FilteredItem, CleanDuplicateRecord):
                used.update(rid for rid, in db.query(model.raw_data_id).filter(
                    model.clean_job_id == job_id, model.raw_data_id.in_(remaining),
                ))
        reuse.extend((row.id, row.file_id) for row in rows if row.id not in used)
    return [r for r in candidates if r.get("item_id") is None or str(r["item_id"]) not in existing], reuse


def attach_sources(db, sources, *, job_id, category, platform, user):
    """Link to the original dispatch scope; count previously unassigned rows only once."""
    if not sources:
        return set()
    file_ids = sorted({fid for _, fid in sources})
    can_dispatch = user_has_permission(user, PERMISSION_DATA_MANAGEMENT)
    # Lock all sibling files of a batch together, including when different
    # categories submit different files before their first dispatch.
    upload = UploadFileRecord
    keys = [key for key, in db.query(upload.batch_key).filter(upload.id.in_(file_ids)) if key]
    uploads = db.query(upload.id, upload.batch_key, upload.status).filter(
        or_(upload.id.in_(file_ids), upload.batch_key.in_(keys)),
    ).order_by(upload.id).with_for_update().all()
    by_file = {u.id: u for u in uploads}
    if not set(file_ids).issubset(by_file) or any(u.status != 'done' for u in uploads):
        raise HTTPException(409, "原始文件已变化或尚未入库完成，请刷新后重试")
    grouped = defaultdict(list)
    for rid, fid in sources:
        grouped[by_file[fid].batch_key or str(fid)].append((rid, fid))

    # Locking reads see the current version even when the initial raw lookup
    # used an older MySQL REPEATABLE READ snapshot. Use the same identity as
    # latest_done_batch_subquery: explicit batch key, upload key, file ID.
    scope = and_(DispatchBatch.file_id.in_(list(by_file)),
                 or_(DispatchBatch.batch_key.is_(None), DispatchBatch.batch_key == ""))
    batches = db.query(DispatchBatch).filter(
        or_(scope, DispatchBatch.batch_key.in_(keys)),
        DispatchBatch.status.in_(["running", "done"]),
    ).order_by(DispatchBatch.id).with_for_update().all()
    latest = {}
    for batch in batches:
        if batch.status == "running":
            raise HTTPException(409, "原始文件正在分发，请等待分发完成后重试")
        key = batch.batch_key or by_file[batch.file_id].batch_key or str(batch.file_id)
        latest[key] = batch

    batch_ids = set()
    for key, pairs in sorted(grouped.items()):
        batch = latest.get(key)
        if batch is None:
            if not can_dispatch:
                raise HTTPException(403, "复用尚未分发至当前品类的原始记录需要数据管理权限，请联系管理员")
            # First dispatch: count the whole original upload, not just the selected IDs.
            source = by_file[pairs[0][1]]
            scope_ids = [u.id for u in uploads if (u.batch_key or str(u.id)) == key]
            total = db.query(RawDataRecord.id).filter(RawDataRecord.file_id.in_(scope_ids)).count()
            batch = DispatchBatch(file_id=min(scope_ids), batch_key=source.batch_key, status="done",
                                  total_rows=total, dispatched_rows=0, unmatched_rows=total, finished_at=datetime.utcnow())
            db.add(batch)
            db.flush()
        elif not batch.batch_key and any(fid != batch.file_id for _, fid in pairs):
            raise HTTPException(409, "原始文件分发范围不一致，请核对后重试")
        batch_ids.add(batch.id)
        for start in range(0, len(pairs), 5000):
            ids = [rid for rid, _ in pairs[start:start + 5000]]
            assigned = db.query(DispatchItem.raw_data_id, DispatchItem.category_code).filter(
                DispatchItem.batch_id == batch.id, DispatchItem.raw_data_id.in_(ids),
            ).with_for_update().all()
            targeted = {rid for rid, code in assigned if code == category}
            missing = set(ids) - targeted
            if missing:
                if not can_dispatch:
                    raise HTTPException(403, "复用尚未分发至当前品类的原始记录需要数据管理权限，请联系管理员")
                db.execute(DispatchItem.__table__.insert(), [
                    dict(raw_data_id=rid, category_code=category, batch_id=batch.id) for rid in sorted(missing)
                ])
                batch.dispatched_rows = (batch.dispatched_rows or 0) + len(missing)
                unassigned = missing.difference(rid for rid, _ in assigned)
                batch.unmatched_rows = max(0, (batch.unmatched_rows or 0) - len(unassigned))
            db.execute(CleanJobItemRecord.__table__.insert(), [
                dict(clean_job_id=job_id, raw_data_id=rid, category_code=category,
                     platform=platform, dispatch_batch_id=batch.id) for rid in ids
            ])
    db.flush()
    return batch_ids
