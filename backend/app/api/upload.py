import os
import secrets
import shutil
import uuid
import zipfile
from io import BytesIO
from pathlib import Path
from urllib.parse import quote
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response, JSONResponse
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session
from app.models.database import get_db
from app.models.schemas import (
    CleanJobItemRecord,
    CleanedDataRecord,
    FilteredItem,
    CleanDuplicateRecord,
    UploadFileRecord,
    UploadDownloadJob,
    RawDataRecord,
    UploadFileOut,
    UploadDownloadJobOut,
    RawDataOut,
    ColumnTemplate,
)
from app.services.excel_parser import (
    iter_raw_chunks,
    iter_mapped_chunks,
    count_data_rows,
)
from app.core.config import settings
from app.services.currency_service import get_country
from app.services.rawdata_cache import invalidate_rawdata_cache
from app.services.filename_metadata import parse_filename_metadata
from app.services.kuaishou import MAPPING as KUAISHOU_MAPPING, is_kuaishou_columns, is_kuaishou_mapping
from app.services.overseas_templates import adapt_mapping, header_key
from app.services.tiktok import check_country as check_tiktok_country
from app.services.upload_validation import inspect_upload_values
from app.services.data_period import apply_record_period, inspect_upload_periods, normalize_week, normalize_week_selection
from app.services.import_helper import (
    col_fingerprint as _ih_col_fingerprint,
    read_columns as _ih_read_columns,
    find_best_template as _ih_find_best_template,
    cleanup_old_tmp as _ih_cleanup_old_tmp,
)
import threading
from datetime import datetime
from app.models.database import SessionLocal
from app.models.schemas import UploadConfirmJob
from app.utils.time_utils import format_beijing_datetime
from app.utils.text_utils import title_key

# 内存进度表：job_id → 0-100，线程结束后清除
_upload_progress: dict[int, int] = {}


def _update_upload_job_progress(
    db: Session,
    job: UploadConfirmJob,
    *,
    status=None,
    stage=None,
    stage_label=None,
    progress=None,
    total_rows=None,
    processed_rows=None,
    inserted_rows=None,
    skipped_rows=None,
    error_msg=None,
    finished_at=None,
) -> None:
    """Persist upload job progress fields in an isolated transaction."""
    del db  # keep the public signature, but never commit the caller's import session
    progress_db = SessionLocal()
    try:
        progress_job = progress_db.query(UploadConfirmJob).filter_by(id=job.id).first()
        if not progress_job:
            return
        if status is not None:
            progress_job.status = status
        if stage is not None:
            progress_job.stage = stage
        if stage_label is not None:
            progress_job.stage_label = stage_label
        if progress is not None:
            progress_job.progress = max(0, min(100, progress))
        if total_rows is not None:
            progress_job.total_rows = total_rows
        if processed_rows is not None:
            progress_job.processed_rows = processed_rows
        if inserted_rows is not None:
            progress_job.inserted_rows = inserted_rows
        if skipped_rows is not None:
            progress_job.skipped_rows = skipped_rows
        if error_msg is not None:
            progress_job.error_msg = error_msg
        if finished_at is not None:
            progress_job.finished_at = finished_at
        progress_db.commit()
        _upload_progress[job.id] = progress_job.progress
    finally:
        progress_db.close()


def _get_upload_job_progress_state(job_id: int) -> dict:
    """Read current upload job progress fields from an isolated session."""
    progress_db = SessionLocal()
    try:
        progress_job = progress_db.query(UploadConfirmJob).filter_by(id=job_id).first()
        if not progress_job:
            return {}
        return {
            "stage": progress_job.stage,
            "stage_label": progress_job.stage_label,
            "progress": progress_job.progress,
        }
    finally:
        progress_db.close()


def _is_upload_job_cancelled(job_id: int) -> bool:
    progress_db = SessionLocal()
    try:
        progress_job = progress_db.query(UploadConfirmJob).filter_by(id=job_id).first()
        return bool(progress_job and progress_job.status == "cancelled")
    finally:
        progress_db.close()


def _mark_interrupted_upload_jobs(db: Session) -> None:
    jobs = db.query(UploadConfirmJob).filter(
        UploadConfirmJob.status == "running",
        UploadConfirmJob.id.notin_(list(_upload_progress.keys()) or [-1]),
    ).all()
    if not jobs:
        return
    for job in jobs:
        # The thread may have registered while the database query was running.
        if job.id in _upload_progress:
            continue
        # A completed thread may have cleared its registry entry after SELECT.
        # MySQL UPDATE checks the current status rather than the old read snapshot.
        db.query(UploadConfirmJob).filter(
            UploadConfirmJob.id == job.id, UploadConfirmJob.status == "running",
        ).update({
            "status": "error", "stage": "interrupted", "stage_label": "任务已中断",
            "error_msg": "后端服务重启，后台处理线程已中断，请重新上传",
            "finished_at": datetime.utcnow(),
        }, synchronize_session=False)
    db.commit()


DOMESTIC_UPLOAD_PLATFORMS = {
    "kuaishou", "快手",
    "jd", "tm", "tb", "tmall", "taobao", "douyin",
    "京东", "天猫", "淘宝", "抖音",
}


router = APIRouter(prefix="/api/upload", tags=["upload"])


def _new_upload_storage_path(filename: str) -> tuple[str, Path]:
    """Keep originals isolated from display names and legacy uploads."""
    stored_filename = f"{uuid.uuid4().hex}{Path(filename).suffix}"
    directory = Path(settings.UPLOAD_DIR) / "originals"
    directory.mkdir(parents=True, exist_ok=True)
    return stored_filename, directory / stored_filename


def _upload_file_path(record: UploadFileRecord) -> Path:
    if record.stored_filename:
        return Path(settings.UPLOAD_DIR) / "originals" / Path(record.stored_filename).name
    return Path(settings.UPLOAD_DIR) / Path(record.filename).name


def _upload_download_job_out(job: UploadDownloadJob) -> dict:
    download_url = None
    if job.status == "done" and job.download_token:
        download_url = f"/api/upload/download-jobs/{job.id}/download?token={quote(job.download_token, safe='')}"
    return {
        "job_id": job.id,
        "file_id": job.file_id,
        "status": job.status,
        "progress": job.progress,
        "filename": job.filename,
        "download_url": download_url,
        "error_msg": job.error_msg,
        "created_at": format_beijing_datetime(job.created_at) if job.created_at else None,
        "finished_at": format_beijing_datetime(job.finished_at) if job.finished_at else None,
    }


def _run_upload_download_job(job_id: int) -> None:
    db = SessionLocal()
    try:
        # Hold the job lock until preparation finishes. File deletion either
        # removes a queued job first or waits for this short transaction.
        job = db.query(UploadDownloadJob).filter(UploadDownloadJob.id == job_id).with_for_update().first()
        if not job:
            return
        job.status = "running"
        job.progress = 10
        record = db.query(UploadFileRecord).filter(UploadFileRecord.id == job.file_id).first()
        if record is None:
            job.status = "error"
            job.progress = 100
            job.error_msg = "上传记录不存在"
            job.finished_at = datetime.utcnow()
            db.commit()
            return

        file_path = _upload_file_path(record)
        if not file_path.exists() or not file_path.is_file():
            job.status = "error"
            job.progress = 100
            job.error_msg = "原始上传文件不存在，无法下载"
            job.finished_at = datetime.utcnow()
            db.commit()
            return

        job.progress = 80
        job.filename = record.filename
        job.download_token = uuid.uuid4().hex
        job.status = "done"
        job.progress = 100
        job.error_msg = None
        job.finished_at = datetime.utcnow()
        db.commit()
    finally:
        db.close()


def _month_range(months) -> str:
    values = sorted(int(m) for m in months)
    if len(values) > 1:
        return f"{values[0]}-{values[-1]}"
    if values:
        return str(values[0])
    return ""


def _existing_upload_keys(
    db: Session,
    records: list[dict],
    country_code: Optional[str],
    filter_country: bool = True,
) -> set:
    """按 (month, platform, week_of_month) 分批查已存在的 item_id，避免超大 IN 查询。"""
    keys_by_scope: dict[tuple, list[str]] = {}
    for record in records:
        item_id = record.get("item_id")
        if item_id is None:
            continue
        scope = (record.get("month"), record.get("platform"), record.get("week_of_month", 0))
        keys_by_scope.setdefault(scope, []).append(str(item_id))

    existing: set = set()
    for (month, platform, week), item_ids in keys_by_scope.items():
        for start in range(0, len(item_ids), 10000):
            chunk = item_ids[start:start + 10000]
            query = db.query(
                RawDataRecord.country_code,
                RawDataRecord.item_id,
                RawDataRecord.month,
                RawDataRecord.platform,
                RawDataRecord.week_of_month,
            ).filter(RawDataRecord.item_id.in_(chunk), RawDataRecord.week_of_month == week)
            if filter_country:
                if country_code is None:
                    query = query.filter(RawDataRecord.country_code.is_(None))
                else:
                    query = query.filter(RawDataRecord.country_code == country_code)
            if month is None:
                query = query.filter(RawDataRecord.month.is_(None))
            else:
                query = query.filter(RawDataRecord.month == month)
            if platform is None:
                query = query.filter(RawDataRecord.platform.is_(None))
            else:
                query = query.filter(RawDataRecord.platform == platform)
            for row in query.all():
                if filter_country:
                    existing.add((row.country_code, row.item_id, row.month, row.platform, row.week_of_month))
                else:
                    existing.add((row.item_id, row.month, row.platform, row.week_of_month))
    return existing


def _raw_data_record(file_id: int, record: dict) -> RawDataRecord:
    return RawDataRecord(
        file_id=file_id,
        platform=record.get("platform"),
        month=record.get("month"),
        week=record.get("week"),
        week_of_month=record.get("week_of_month", 0),
        category_lv0=record.get("category_lv0"),
        category_lv1=record.get("category_lv1"),
        category_lv2=record.get("category_lv2"),
        category_lv3=record.get("category_lv3"),
        category_lv4=record.get("category_lv4"),
        category_lv5=record.get("category_lv5"),
        item_id=str(record.get("item_id")) if record.get("item_id") else None,
        item_name=record.get("item_name"),
        # bulk_save_objects bypasses SQLAlchemy validators, so populate
        # the indexed same-title key explicitly for upload batches.
        item_name_norm=title_key(record.get("item_name")) or None,
        item_image=record.get("item_image"),
        item_url=record.get("item_url"),
        ref_price=record.get("ref_price"),
        brand_raw=record.get("brand_raw"),
        shop_name=record.get("shop_name"),
        sales_qty=record.get("sales_qty"),
        sales_amount=record.get("sales_amount"),
        price=record.get("price"),
        price_raw=record.get("price_raw"),
        brand_std=record.get("brand_std"),
        model_std=record.get("model_std"),
    )


def _raw_insert_row(file_id: int, country_code: Optional[str], record: dict) -> dict:
    return {
        "file_id": file_id,
        "country_code": country_code,
        "source_category_code": record.get("source_category_code"),
        "source_category_name": record.get("source_category_name"),
        "platform": record.get("platform"),
        "month": record.get("month"),
        "week": record.get("week"),
        "week_of_month": record.get("week_of_month", 0),
        "category_lv0": record.get("category_lv0"),
        "category_lv1": record.get("category_lv1"),
        "category_lv2": record.get("category_lv2"),
        "category_lv3": record.get("category_lv3"),
        "category_lv4": record.get("category_lv4"),
        "category_lv5": record.get("category_lv5"),
        "item_id": str(record.get("item_id")) if record.get("item_id") else None,
        "item_name": record.get("item_name"),
        "item_image": record.get("item_image"),
        "item_url": record.get("item_url"),
        "ref_price": record.get("ref_price"),
        "brand_raw": record.get("brand_raw"),
        "shop_name": record.get("shop_name"),
        "sales_qty": record.get("sales_qty"),
        "sales_amount": record.get("sales_amount"),
        "price": record.get("price"),
        "price_raw": record.get("price_raw"),
        "brand_std": record.get("brand_std"),
        "model_std": record.get("model_std"),
        "extra_data": record.get("extra_data"),
    }


@router.post("", response_model=dict)
def upload_file(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """上传原始数据 Excel 文件，解析后写入数据库（相同 item_id+month+platform 自动去重）。

    使用逐块解析 + 逐块入库，避免大文件一次性读入内存。
    """
    if not file.filename.endswith((".xlsx", ".xls", ".csv")):
        raise HTTPException(status_code=400, detail="只支持 .xlsx / .xls / .csv 格式文件")

    # 保存文件
    stored_filename, save_path = _new_upload_storage_path(file.filename)
    with open(save_path, "xb") as f:
        shutil.copyfileobj(file.file, f)

    file_record = UploadFileRecord(
        filename=file.filename,
        stored_filename=stored_filename,
        platform=None,
        month_range=None,
        row_count=0,
        status="processing",
    )
    db.add(file_record)
    db.flush()

    preview: list[dict] = []
    seen_upload_keys: set = set()
    platform = None
    months: set[int] = set()
    total_rows = 0
    inserted_total = 0
    weeks: set[int] = set()

    try:
        mode = "week" if {"week", "周", "周次", "周度", "日期", "时间", "周一日期", "week_start"}.intersection(_read_columns(Path(save_path))) else "month"
        file_record.period_type = mode
        for chunk_records, chunk_platform, chunk_months in iter_raw_chunks(save_path):
            if chunk_platform:
                platform = chunk_platform
            months.update(chunk_months)

            candidate_records = []
            for record in chunk_records:
                apply_record_period(record, period_type=mode)
                if record["week_of_month"]:
                    weeks.add(record["week_of_month"])
                item_id = record.get("item_id")
                if item_id is None:
                    candidate_records.append(record)
                    continue
                key = (str(item_id), record.get("month"), record.get("platform"), record.get("week_of_month", 0))
                if key in seen_upload_keys:
                    continue
                seen_upload_keys.add(key)
                candidate_records.append(record)

            existing_set = _existing_upload_keys(
                db, candidate_records, country_code=None, filter_country=False
            )
            to_insert = [
                record for record in candidate_records
                if (str(record.get("item_id")), record.get("month"), record.get("platform"), record.get("week_of_month", 0))
                not in existing_set
            ]

            for start in range(0, len(to_insert), 5000):
                batch = to_insert[start:start + 5000]
                db.bulk_save_objects([
                    _raw_data_record(file_record.id, record) for record in batch
                ])

            total_rows += len(chunk_records)
            inserted_total += len(to_insert)
            if len(preview) < 50:
                preview.extend(chunk_records[:50 - len(preview)])

        file_record.platform = platform or "UNKNOWN"
        file_record.month_range = _month_range(months)
        file_record.weeks = sorted(weeks)
        file_record.row_count = inserted_total
        file_record.status = "done"
        db.commit()
        db.refresh(file_record)
    except Exception as e:
        db.rollback()
        try:
            os.remove(save_path)
        except OSError:
            pass
        raise HTTPException(status_code=422, detail=f"文件解析失败: {str(e)}")

    return {
        "file_id": file_record.id,
        "filename": file.filename,
        "platform": file_record.platform,
        "month_range": file_record.month_range,
        "period_type": file_record.period_type,
        "weeks": file_record.weeks or [],
        "row_count": total_rows,
        "inserted": inserted_total,
        "skipped": total_rows - inserted_total,
        "preview": preview,
    }



@router.get("/files", response_model=list[UploadFileOut])
def list_upload_files(
    data_region: Optional[str] = Query(None),
    country_code: Optional[str] = Query(None),
    data_year: Optional[int] = Query(None),
    data_month: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    """获取上传历史列表，支持按维度过滤"""
    q = db.query(UploadFileRecord).order_by(UploadFileRecord.uploaded_at.desc())
    if data_region == "domestic":
        q = q.filter(
            or_(
                UploadFileRecord.data_region == data_region,
                UploadFileRecord.data_region.is_(None)
                & func.lower(UploadFileRecord.platform).in_(DOMESTIC_UPLOAD_PLATFORMS),
            )
        )
    elif data_region is not None:
        q = q.filter(UploadFileRecord.data_region == data_region)
    if country_code:
        q = q.filter(UploadFileRecord.country_code == country_code.strip().upper())
    if data_year is not None:
        q = q.filter(UploadFileRecord.data_year == data_year)
    if data_month is not None:
        q = q.filter(UploadFileRecord.data_month == data_month)
    return [
        {
            "id": record.id,
            "filename": record.filename,
            "platform": record.platform,
            "month_range": record.month_range,
            "period_type": record.period_type,
            "weeks": record.weeks or [],
            "row_count": record.row_count,
            "status": record.status,
            "template_id": record.template_id,
            "data_region": record.data_region,
            "country_code": record.country_code,
            "batch_key": record.batch_key,
            "data_year": record.data_year,
            "data_month": record.data_month,
            "uploaded_at": format_beijing_datetime(record.uploaded_at),
        }
        for record in q.all()
    ]


@router.get("/files/{file_id}/download")
def download_upload_file(file_id: int, db: Session = Depends(get_db)):
    """下载上传历史中的原始上传文件"""
    record = db.query(UploadFileRecord).filter(UploadFileRecord.id == file_id).first()
    if record is None:
        raise HTTPException(status_code=404, detail="上传记录不存在")

    file_path = _upload_file_path(record)
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="原始上传文件不存在，无法下载")

    return FileResponse(file_path, filename=record.filename)


@router.post("/files/{file_id}/download-jobs", response_model=UploadDownloadJobOut)
def create_upload_download_job(file_id: int, db: Session = Depends(get_db)):
    """创建上传历史原始文件后台下载准备任务"""
    # Serialize creation against deletion so a late download request sees 404
    # instead of inserting a child of an already deleted upload.
    record = db.query(UploadFileRecord).filter(UploadFileRecord.id == file_id).with_for_update().first()
    if record is None:
        raise HTTPException(status_code=404, detail="上传记录不存在")

    job = UploadDownloadJob(
        file_id=record.id,
        status="pending",
        progress=0,
        filename=record.filename,
    )
    db.add(job)
    db.flush()
    job_id = job.id
    result = _upload_download_job_out(job)
    db.commit()

    thread = threading.Thread(target=_run_upload_download_job, args=(job_id,), daemon=True)
    thread.start()
    return result


@router.get("/download-jobs", response_model=list[UploadDownloadJobOut])
def list_upload_download_jobs(
    file_ids: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """列出上传历史原始文件下载准备任务"""
    q = db.query(UploadDownloadJob).order_by(UploadDownloadJob.created_at.desc(), UploadDownloadJob.id.desc())
    if file_ids:
        ids = [int(value) for value in file_ids.split(",") if value.strip().isdigit()]
        if ids:
            q = q.filter(UploadDownloadJob.file_id.in_(ids))
    return [_upload_download_job_out(job) for job in q.limit(limit).all()]


@router.get("/download-jobs/{job_id}", response_model=UploadDownloadJobOut)
def get_upload_download_job(job_id: int, db: Session = Depends(get_db)):
    """获取单个上传历史下载准备任务状态"""
    job = db.query(UploadDownloadJob).filter(UploadDownloadJob.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="下载任务不存在")
    return _upload_download_job_out(job)


@router.get("/download-jobs/{job_id}/download")
def download_upload_download_job_file(
    job_id: int,
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """下载已准备完成的上传历史原始文件"""
    job = db.query(UploadDownloadJob).filter(UploadDownloadJob.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="下载任务不存在")
    if not token or not job.download_token or not secrets.compare_digest(
        token.encode("utf-8"), job.download_token.encode("utf-8")
    ):
        raise HTTPException(status_code=403, detail="下载链接无效或已过期，请刷新后重试")
    if job.status != "done" or not job.download_token:
        raise HTTPException(status_code=409, detail="下载任务尚未完成")

    record = db.query(UploadFileRecord).filter(UploadFileRecord.id == job.file_id).first()
    if record is None:
        raise HTTPException(status_code=404, detail="上传记录不存在")
    file_path = _upload_file_path(record)
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="原始上传文件不存在，无法下载")
    return FileResponse(file_path, filename=job.filename)


@router.get("/batches/{batch_key}/download")
def download_upload_batch(batch_key: str, db: Session = Depends(get_db)):
    """把同一次批量确认入库的原始文件打包成 ZIP 下载。"""
    records = (
        db.query(UploadFileRecord)
        .filter(UploadFileRecord.batch_key == batch_key)
        .order_by(UploadFileRecord.id)
        .all()
    )
    if not records:
        raise HTTPException(status_code=404, detail="批次不存在")

    buffer = BytesIO()
    added = 0
    used_names: set[str] = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for record in records:
            safe_filename = Path(record.filename).name
            file_path = _upload_file_path(record)
            if not file_path.exists() or not file_path.is_file():
                continue
            archive_name = safe_filename
            if archive_name in used_names:
                archive_name = f"{record.id}_{safe_filename}"
            used_names.add(archive_name)
            archive.write(file_path, arcname=archive_name)
            added += 1

    if added == 0:
        raise HTTPException(status_code=404, detail="批次内原始文件都不存在，无法下载")

    buffer.seek(0)
    filename = quote(f"批量上传_{batch_key[:8]}.zip")
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.delete("/batches/{batch_key}")
def delete_upload_batch(batch_key: str, db: Session = Depends(get_db)):
    """删除整批上传记录；批次内任一文件已进入分发/清洗时拒绝。"""
    records = (
        db.query(UploadFileRecord)
        .filter(UploadFileRecord.batch_key == batch_key)
        .order_by(UploadFileRecord.id)
        .with_for_update()
        .all()
    )
    if not records:
        raise HTTPException(status_code=404, detail="批次不存在")

    file_ids = [record.id for record in records]
    raw_data_ids = select(RawDataRecord.id).filter(RawDataRecord.file_id.in_(file_ids))
    has_downstream_refs = (
        db.query(CleanJobItemRecord.id).filter(CleanJobItemRecord.raw_data_id.in_(raw_data_ids)).first()
        or db.query(CleanedDataRecord.id).filter(CleanedDataRecord.raw_data_id.in_(raw_data_ids)).first()
        or db.query(FilteredItem.id).filter(FilteredItem.raw_data_id.in_(raw_data_ids)).first()
        or db.query(CleanDuplicateRecord.id).filter(or_(CleanDuplicateRecord.raw_data_id.in_(raw_data_ids), CleanDuplicateRecord.kept_raw_data_id.in_(raw_data_ids))).first()
    )
    if has_downstream_refs:
        raise HTTPException(
            status_code=400,
            detail="批次中有文件已进入分发/清洗任务，不能直接删除。请先处理或保留相关清洗任务记录。",
        )

    placeholders = ",".join(f":fid{i}" for i in range(len(file_ids)))
    params = {f"fid{i}": file_id for i, file_id in enumerate(file_ids)}
    db.query(UploadDownloadJob).filter(UploadDownloadJob.file_id.in_(file_ids)).delete(synchronize_session=False)
    db.execute(text(f"DELETE FROM raw_data WHERE file_id IN ({placeholders})"), params)
    db.execute(text(f"UPDATE dispatch_batches SET file_id = NULL WHERE file_id IN ({placeholders})"), params)
    db.query(UploadFileRecord).filter(UploadFileRecord.id.in_(file_ids)).delete(synchronize_session=False)
    db.commit()
    invalidate_rawdata_cache()
    return {"message": "已删除", "deleted_files": len(file_ids)}


@router.delete("/files/{file_id}")
def delete_upload_file(file_id: int, db: Session = Depends(get_db)):
    """删除上传文件记录及其原始数据；已有下游清洗任务时拒绝删除。"""
    record = db.query(UploadFileRecord).filter(UploadFileRecord.id == file_id).with_for_update().first()
    if not record:
        raise HTTPException(status_code=404, detail="文件记录不存在")

    raw_data_ids = select(RawDataRecord.id).filter(RawDataRecord.file_id == file_id)
    has_downstream_refs = (
        db.query(CleanJobItemRecord.id).filter(CleanJobItemRecord.raw_data_id.in_(raw_data_ids)).first()
        or db.query(CleanedDataRecord.id).filter(CleanedDataRecord.raw_data_id.in_(raw_data_ids)).first()
        or db.query(FilteredItem.id).filter(FilteredItem.raw_data_id.in_(raw_data_ids)).first()
        or db.query(CleanDuplicateRecord.id).filter(or_(CleanDuplicateRecord.raw_data_id.in_(raw_data_ids), CleanDuplicateRecord.kept_raw_data_id.in_(raw_data_ids))).first()
    )
    if has_downstream_refs:
        raise HTTPException(
            status_code=400,
            detail="该文件的数据已进入分发/清洗任务，不能直接删除。请先处理或保留相关清洗任务记录。",
        )

    # Download jobs reference the upload too; remove them in the same transaction.
    db.query(UploadDownloadJob).filter(UploadDownloadJob.file_id == file_id).delete(synchronize_session=False)

    # Batch-delete raw_data in one SQL — avoids 7000+ ORM cascade operations
    db.execute(text("DELETE FROM raw_data WHERE file_id = :fid"), {"fid": file_id})

    # Null out dispatch_batches.file_id to release FK before deleting the file record
    db.execute(text("UPDATE dispatch_batches SET file_id = NULL WHERE file_id = :fid"), {"fid": file_id})

    # Delete file record
    db.delete(record)
    db.commit()
    invalidate_rawdata_cache()

    return {"message": "已删除"}


# ─── P9: Two-phase upload ────────────────────────────────────

REQUIRED_FIELDS = {"item_id", "month", "platform", "item_name", "sales_qty", "sales_amount", "price"}
# A progress update opens a separate DB session so the long import transaction
# remains atomic.  Reporting every ten import batches is enough for a smooth UI
# while avoiding hundreds of extra SELECT/UPDATE/COMMIT round trips.
PROGRESS_BATCH_INTERVAL = 10


def _run_upload_confirm_thread(
    job_id: int,
    tmp_path: str,
    original_filename: str,
    mapping: dict,
    ignore_columns: list,
    save_template_name,
    template_id_use,
    data_region: str | None = None,
    country_code: str | None = None,
    batch_key: str | None = None,
    filename_month: int | None = None,
    filename_platform: str | None = None,
    filename_category_code: str | None = None,
    filename_category_name: str | None = None,
    data_year: int | None = None,
    data_month: int | None = None,
    period_type: str | None = None,
    default_week=None,
    selected_weeks=None,
):
    """后台线程：分块解析 Excel、去重、写库，更新 job 状态。"""
    db = SessionLocal()
    job = None
    try:
        job = db.query(UploadConfirmJob).filter_by(id=job_id).first()
        if not job:
            return
        _update_upload_job_progress(
            db,
            job,
            status="running",
            stage="reading",
            stage_label="正在读取文件",
            progress=5,
        )

        if _is_upload_job_cancelled(job_id):
            return

        # 1. 可选保存模板（只依赖 mapping，不依赖数据行）
        saved_template_id = template_id_use
        if save_template_name:
            from sqlalchemy.exc import IntegrityError

            fp = _col_fingerprint(list(mapping.keys()))
            existing = db.query(ColumnTemplate).filter(
                ColumnTemplate.col_fingerprint == fp,
                ColumnTemplate.is_builtin == 0,
            ).first()
            if not existing:
                existing = db.query(ColumnTemplate).filter(
                    ColumnTemplate.name == save_template_name,
                    ColumnTemplate.is_builtin == 0,
                ).first()
            if existing:
                existing.name = save_template_name
                existing.mapping = mapping
                existing.ignore_columns = ignore_columns
                existing.col_fingerprint = fp
                db.flush()
                saved_template_id = existing.id
            else:
                tmpl = ColumnTemplate(
                    name=save_template_name,
                    col_fingerprint=fp,
                    mapping=mapping,
                    ignore_columns=ignore_columns,
                    is_builtin=0,
                )
                db.add(tmpl)
                nested = db.begin_nested()
                try:
                    db.flush()
                    nested.commit()
                    saved_template_id = tmpl.id
                except IntegrityError:
                    nested.rollback()
                    db.expunge(tmpl)

        total_planned = count_data_rows(tmp_path)

        # 2. 创建 upload_files 记录（同一事务，失败会回滚）
        stored_filename, final_path = _new_upload_storage_path(original_filename)
        file_record = UploadFileRecord(
            filename=original_filename,
            stored_filename=stored_filename,
            platform=None,
            month_range=None,
            row_count=0,
            status="processing",
            template_id=saved_template_id,
            data_region=data_region,
            country_code=country_code,
            batch_key=batch_key,
            data_year=data_year,
            data_month=data_month,
        )
        db.add(file_record)
        db.flush()
        _update_upload_job_progress(
            db,
            job,
            stage="reading",
            stage_label="正在解析并写入数据",
            progress=10,
            total_rows=total_planned,
            processed_rows=0,
            inserted_rows=0,
            skipped_rows=0,
        )

        period_summary = inspect_upload_periods(
            tmp_path, mapping, ignore_columns, period_type=period_type,
            default_week=default_week, filename_month=filename_month, selected_weeks=selected_weeks,
        )
        selected = normalize_week_selection(selected_weeks)
        if selected:
            total_planned = period_summary["selected_rows"]
        file_record.period_type = period_summary["period_type"]
        file_record.weeks = period_summary["weeks"]
        seen_upload_keys: set = set()
        seen_kuaishou_values: dict = {}
        preview: list[dict] = []
        total_rows = 0
        inserted_total = 0
        skipped_total = 0
        platform = None
        months: set[int] = set()

        for chunk_records, chunk_platform, chunk_months in iter_mapped_chunks(
            tmp_path, mapping, ignore_columns, tolerate_invalid_numbers=True,
            **({"source_platform": filename_platform} if filename_platform in {"kuaishou", "tiktok"} else {}),
        ):
            if _is_upload_job_cancelled(job_id):
                db.rollback()
                return

            included_records = []
            for record in chunk_records:
                if selected and normalize_week(record.get("week"), required=True) not in selected:
                    continue
                if filename_month is not None:
                    record["month"] = filename_month
                if filename_platform:
                    record["platform"] = filename_platform
                apply_record_period(record, period_type=period_summary["period_type"], default_week=default_week)
                record["source_category_code"] = filename_category_code
                record["source_category_name"] = filename_category_name
                if filename_platform == "kuaishou" and not record.get("item_id"):
                    raise ValueError("快手商品链接缺少有效商品ID，请修正后重新上传")
                included_records.append(record)

            chunk_records = included_records
            chunk_months = {record["month"] for record in chunk_records if record.get("month") is not None}
            if selected:
                chunk_platform = next((str(record["platform"]).upper() for record in chunk_records if record.get("platform")), None)

            if not platform and chunk_platform and chunk_platform != "UNKNOWN":
                platform = chunk_platform
            months.update(chunk_months)

            # 文件内去重（跨 chunk 共享 seen 集合）
            candidate_records = []
            for record in chunk_records:
                item_id = record.get("item_id")
                if item_id is None:
                    candidate_records.append(record)
                    continue
                key = (country_code, str(item_id), record.get("month"), record.get("platform"), record.get("week_of_month", 0))
                if filename_platform == "kuaishou":
                    values = (record.get("source_category_code"), record.get("price_raw"), record.get("sales_qty"), record.get("sales_amount"))
                    if key in seen_kuaishou_values and seen_kuaishou_values[key] != values:
                        raise ValueError(f"快手商品{item_id}在文件内存在品类或量价冲突，请核对后重新上传")
                    seen_kuaishou_values[key] = values
                if key in seen_upload_keys:
                    continue
                seen_upload_keys.add(key)
                candidate_records.append(record)

            # 与数据库去重（按当前 chunk 分批查询）
            existing_set = _existing_upload_keys(
                db, candidate_records, country_code, filter_country=True
            )
            if filename_platform == "kuaishou" and existing_set:
                existing_rows = db.query(RawDataRecord).filter(
                    RawDataRecord.country_code == country_code,
                    RawDataRecord.platform == "kuaishou",
                    RawDataRecord.item_id.in_([str(r.get("item_id")) for r in candidate_records]),
                ).all()
                for old in existing_rows:
                    key = (country_code, old.item_id, old.month, old.platform, old.week_of_month)
                    old_values = (old.source_category_code, old.price_raw, old.sales_qty, float(old.sales_amount) if old.sales_amount is not None else None)
                    if key in seen_kuaishou_values and seen_kuaishou_values[key] != old_values:
                        raise ValueError(f"快手商品{old.item_id}与已上传数据存在品类或量价冲突，本文件未入库")
            to_insert = [
                record for record in candidate_records
                if (country_code, str(record.get("item_id")), record.get("month"), record.get("platform"), record.get("week_of_month", 0))
                not in existing_set
            ]

            for start in range(0, len(to_insert), 5000):
                if _is_upload_job_cancelled(job_id):
                    db.rollback()
                    return
                batch = to_insert[start:start + 5000]
                db.execute(
                    RawDataRecord.__table__.insert(),
                    [_raw_insert_row(file_record.id, country_code, record) for record in batch],
                )

            total_rows += len(chunk_records)
            inserted_total += len(to_insert)
            skipped_total += len(chunk_records) - len(to_insert)
            if len(preview) < 50:
                preview.extend(chunk_records[:50 - len(preview)])

            if total_planned:
                progress = 10 + int(80 * total_rows / max(total_planned, 1))
            else:
                progress = 10
            _update_upload_job_progress(
                db,
                job,
                stage="inserting",
                stage_label="正在解析并写入数据",
                progress=min(progress, 90),
                total_rows=total_planned or total_rows,
                processed_rows=total_rows,
                inserted_rows=inserted_total,
                skipped_rows=skipped_total,
            )

        # 3. 提交数据
        db.commit()
        invalidate_rawdata_cache()

        # 4. 更新 upload_files 记录
        file_record.row_count = total_rows
        file_record.platform = (
            filename_platform.upper() if filename_platform else (platform or "UNKNOWN")
        )
        file_record.month_range = (
            str(filename_month) if filename_month is not None else _month_range(months)
        )
        file_record.status = "done"
        db.commit()
        db.refresh(file_record)

        # 5. 移动临时文件
        shutil.move(str(tmp_path), str(final_path))
        _update_upload_job_progress(
            db,
            job,
            stage="finalizing",
            stage_label="正在生成结果",
            progress=95,
            processed_rows=total_rows,
            inserted_rows=inserted_total,
            skipped_rows=skipped_total,
        )

        # 6. 写 done
        result = {
            "file_id": file_record.id,
            "filename": original_filename,
            "platform": file_record.platform,
            "month_range": file_record.month_range,
            "period_type": file_record.period_type,
            "weeks": file_record.weeks or [],
            "row_count": total_rows,
            "total_rows": total_rows,
            "inserted": inserted_total,
            "skipped": skipped_total,
            "country_code": country_code,
            "batch_key": batch_key,
            "preview": preview,
            **({"excluded_rows": period_summary["excluded_rows"]} if selected else {}),
        }
        job.file_id = file_record.id
        job.status = "done"
        job.stage = "done"
        job.stage_label = "处理完成"
        job.progress = 100
        job.total_rows = total_rows
        job.processed_rows = total_rows
        job.inserted_rows = inserted_total
        job.skipped_rows = skipped_total
        job.result_data = result
        job.finished_at = datetime.utcnow()
        db.commit()
        _upload_progress[job_id] = 100

    except Exception as e:
        try:
            db.rollback()
            job = db.query(UploadConfirmJob).filter_by(id=job_id).first()
            if job:
                state = _get_upload_job_progress_state(job_id)
                current_stage = state.get("stage_label") or state.get("stage")
                _update_upload_job_progress(
                    db,
                    job,
                    status="error",
                    stage="error",
                    stage_label="处理失败",
                    progress=state.get("progress") or 0,
                    error_msg=f"{current_stage}: {e}",
                    finished_at=datetime.utcnow(),
                )
        except Exception:
            pass
    finally:
        _upload_progress.pop(job_id, None)
        db.close()

def _col_fingerprint(columns: list) -> str:
    return _ih_col_fingerprint(columns)



def _find_best_template(columns: list, db: Session):
    """Return (best_template, match_score 0-100). Tries exact fingerprint first, then Jaccard."""
    best, score = _ih_find_best_template(columns, "sales", db)
    normalized = {header_key(column) for column in columns}
    for template in db.query(ColumnTemplate).filter(
        ColumnTemplate.module == "sales", ColumnTemplate.platform.in_(["amazon", "shopee"]),
    ).all():
        keys = {header_key(column) for column in template.mapping}
        candidate = round(len(normalized & keys) / len(normalized | keys) * 100) if normalized | keys else 0
        if candidate > score:
            best, score = template, candidate
    return best, score


def _cleanup_old_tmp(tmp_dir: Path, max_age_hours: int = 24) -> None:
    """Remove temp files older than max_age_hours hours."""
    _ih_cleanup_old_tmp(tmp_dir, max_age_hours)


def _read_columns(file_path) -> list:
    from app.services.sales_workbook import is_amazon_file, sales_header, tabular_sales_header
    path = Path(file_path)
    if not is_amazon_file(path):
        return _ih_read_columns(path)
    from app.services.excel_parser import _detect_csv_encoding, _dedupe_columns
    if path.suffix.lower() in {'.xlsx', '.xlsm'}:
        from openpyxl import load_workbook
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            _, header = sales_header(workbook.worksheets[0])
            return _dedupe_columns(list(header))
        finally:
            workbook.close()
    encoding = _detect_csv_encoding(path) if path.suffix.lower() == '.csv' else None
    header_number, _ = tabular_sales_header(path, encoding=encoding)
    if header_number == 1:
        return _ih_read_columns(path)
    import pandas as pd
    frame = (pd.read_csv(path, encoding=encoding, header=header_number - 1, nrows=0, skip_blank_lines=False)
             if encoding else pd.read_excel(path, sheet_name=0, header=header_number - 1, nrows=0))
    return [str(column).strip() for column in frame.columns]


UPLOAD_SAMPLE_FILENAME = "数据上传示例.xlsx"
UPLOAD_SAMPLE_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/sample-template")
def download_upload_sample():
    """下载数据上传示例 Excel。"""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "上传示例"

    headers = [
        "平台", "月", "Lv0类目名称(逐月固定)", "Lv1类目名称(逐月固定)",
        "Lv2类目名称(逐月固定)", "宝贝ID", "宝贝名称", "宝贝图片",
        "宝贝链接", "参考价格", "宝贝品牌(bid)", "宝贝店铺名称",
        "销量", "销售额", "价格", "品牌", "机型",
    ]
    ws.append(headers)
    ws.append([
        "amazon", 202609, "Electronics", "Headphones", "Wireless Earbuds",
        "AMZ-US-10001", "Wireless Noise Cancelling Earbuds",
        "https://example.com/images/earbuds.jpg",
        "https://www.amazon.com/dp/AMZ-US-10001", 89.99, "SoundCore",
        "SoundCore Official", 1200, 107988.00, 89.99, "SoundCore", "A30",
    ])
    ws.append([
        "shopee", 202609, "Consumer Electronics", "Audio", "Bluetooth Speakers",
        "SHP-SG-20001", "Portable Bluetooth Speaker",
        "https://example.com/images/speaker.jpg",
        "https://shopee.sg/product/20001", 39.90, "JBL",
        "JBL Official Store", 860, 34314.00, 39.90, "JBL", "GO3",
    ])

    notes = wb.create_sheet("字段说明")
    notes.append(["字段", "是否必填", "说明"])
    notes.append(["平台", "是", "文件的平台字段，如 amazon / shopee / jd / tmall；也可以在文件名中体现"])
    notes.append(["月", "是", "数据月份，格式 YYYYMM，例如 202609"])
    notes.append(["宝贝ID", "是", "商品唯一 ID，同一国家+月份+平台下用于去重"])
    notes.append(["宝贝名称", "是", "商品标题"])
    notes.append(["销量", "是", "整数"])
    notes.append(["销售额", "是", "原币金额，不是人民币；币种由上传时选择的国家决定"])
    notes.append(["价格", "是", "原币单价"])
    notes.append(["参考价格", "否", "原币参考价，可留空"])
    notes.append(["宝贝品牌(bid)", "否", "原始品牌文本"])
    notes.append(["品牌", "否", "标准化品牌，可留空，后续在平台维护"])
    notes.append(["机型", "否", "型号编码/型号名称，可留空"])
    notes.append(["宝贝店铺名称", "否", "店铺名称"])
    notes.append(["宝贝链接", "否", "商品链接，强烈建议填写，便于 URL 映射复用"])
    notes.append(["宝贝图片", "否", "商品图片 URL"])
    notes.append(["Lv0-Lv2 类目名称", "否", "平台原始类目，可留空"])
    notes.append(["", "", ""])
    notes.append(["注意", "", "国家不在 Excel 中填写。上传多个文件后，在每个文件行单独选择国家。"])
    notes.append(["注意", "", "列名可以不同，上传后按页面提示完成列映射即可。"])
    notes.append(["注意", "", "同一文件只对应一个国家；海外金额请填写当地币种原币。"])
    notes.append(["文件命名", "", "推荐：YYYYMM_平台_国家_品类.xlsx，如 202609_amazon_US_运动相机.xlsx；带描述时用 [品类]，如 202609_amazon_US_[运动相机]_Fryers.xlsx"])

    for sheet in (ws, notes):
        for column_cells in sheet.columns:
            width = max(len(str(cell.value or "")) for cell in column_cells)
            sheet.column_dimensions[column_cells[0].column_letter].width = min(max(width + 2, 10), 60)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    filename = quote(UPLOAD_SAMPLE_FILENAME)
    return Response(
        content=buffer.getvalue(),
        media_type=UPLOAD_SAMPLE_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.post("/headers")
def upload_headers(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Phase 1: Save temp file, return column names + suggested template."""
    if not file.filename.endswith((".xlsx", ".xls", ".csv")):
        raise HTTPException(status_code=400, detail="只支持 .xlsx / .xls / .csv 格式文件")

    tmp_dir = Path(settings.UPLOAD_DIR) / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    _cleanup_old_tmp(tmp_dir)  # best-effort cleanup of stale temp files

    temp_file_id = str(uuid.uuid4())
    safe_filename = Path(file.filename).name  # strips any directory components
    save_path = tmp_dir / f"{temp_file_id}_{safe_filename}"
    with open(save_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        columns = _read_columns(save_path)
    except Exception as e:
        os.remove(save_path)
        raise HTTPException(status_code=422, detail=f"无法读取文件表头：{e}")

    best_tmpl, score = _find_best_template(columns, db)

    suggested = None
    if best_tmpl:
        suggested = {
            "id": best_tmpl.id,
            "name": best_tmpl.name,
            "platform": best_tmpl.platform,
            "mapping": adapt_mapping(columns, best_tmpl.mapping, best_tmpl.platform),
            "ignore_columns": best_tmpl.ignore_columns or [],
        }

    filename_hints = parse_filename_metadata(safe_filename, db).to_dict()
    if filename_hints["platform"] == "kuaishou" and is_kuaishou_columns(columns):
        suggested = {
            "id": best_tmpl.id if best_tmpl and best_tmpl.platform == "kuaishou" else None,
            "name": "快手飞瓜月榜", "platform": "kuaishou",
            "mapping": {column: KUAISHOU_MAPPING.get(column, "__ext__") for column in columns},
            "ignore_columns": [],
        }
        score = 100

    return {
        "temp_file_id": temp_file_id,
        "filename": file.filename,
        "columns": columns,
        "suggested_template": suggested,
        "match_score": score,
        "filename_hints": filename_hints,
    }


@router.post("/validate")
def validate_upload(payload: dict, db: Session = Depends(get_db)):
    """Read-only warnings after column mapping; users may still confirm import."""
    temp_file_id = payload.get("temp_file_id", "")
    try:
        uuid.UUID(temp_file_id)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=400, detail="临时文件标识无效，请重新上传")
    matches = list((Path(settings.UPLOAD_DIR) / "tmp").glob(f"{temp_file_id}_*"))
    if not matches:
        raise HTTPException(status_code=404, detail="临时文件不存在或已过期，请重新上传")
    tmp_path = matches[0]
    original_filename = tmp_path.name[len(temp_file_id) + 1:]
    hints = parse_filename_metadata(original_filename, db)
    if hints.platform == "kuaishou" and (not hints.month or not hints.category_code):
        raise HTTPException(status_code=422, detail="快手文件名须包含唯一月份和可识别的系统品类，请核对文件名及品类对应关系")
    # Release the metadata read connection while scanning a large source file.
    db.rollback()
    try:
        if hints.platform == "tiktok":
            check_tiktok_country(tmp_path, hints.country_code)
        summary = inspect_upload_periods(
            tmp_path, payload.get("mapping", {}), payload.get("ignore_columns", []),
            period_type=payload.get("period_type"), default_week=payload.get("week"), filename_month=hints.month,
            selected_weeks=payload.get("weeks"),
        )
        result = inspect_upload_values(
            tmp_path, payload.get("mapping", {}), payload.get("ignore_columns", []),
            filename_month=hints.month, filename_platform=hints.platform,
            selected_weeks=payload.get("weeks"),
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"无法检查文件数据：{exc}")
    return {"filename": original_filename, **result, **summary}


@router.post("/confirm", status_code=202)
def upload_confirm(payload: dict, db: Session = Depends(get_db)):
    """Phase 2: 异步处理——立即返回 job_id，后台线程解析+写库。"""
    temp_file_id: str = payload.get("temp_file_id", "")
    mapping: dict = payload.get("mapping", {})
    ignore_columns: list = payload.get("ignore_columns", [])
    save_template_name = payload.get("save_template_name")
    template_id_use = payload.get("template_id")
    data_region: str | None = payload.get("data_region")
    country_code: str | None = payload.get("country_code")
    country_code = country_code.strip().upper() if isinstance(country_code, str) and country_code.strip() else None
    batch_key: str | None = payload.get("batch_key")
    batch_key = batch_key.strip()[:64] if isinstance(batch_key, str) and batch_key.strip() else None

    if not temp_file_id:
        raise HTTPException(status_code=400, detail="temp_file_id 不能为空")

    # 找临时文件（同步检查，快）
    tmp_dir = Path(settings.UPLOAD_DIR) / "tmp"
    matches = list(tmp_dir.glob(f"{temp_file_id}_*"))
    if not matches:
        raise HTTPException(status_code=404, detail="临时文件不存在或已过期，请重新上传")
    tmp_path = matches[0]
    original_filename = tmp_path.name[len(temp_file_id) + 1:]
    filename_hints = parse_filename_metadata(original_filename, db)

    if not country_code and filename_hints.country_code:
        country_code = filename_hints.country_code
    if filename_hints.platform == "tiktok":
        if not country_code or country_code == "CN":
            raise HTTPException(status_code=400, detail="TK海外数据必须选择已启用的海外国家")
        try:
            check_tiktok_country(tmp_path, country_code)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if country_code:
        if country_code != "CN":
            country = get_country(db, country_code)
            if country is None or country.is_active != 1:
                raise HTTPException(status_code=400, detail="国家不存在或已停用")
        data_region = "domestic" if country_code == "CN" else "overseas"
    elif data_region == "overseas":
        raise HTTPException(status_code=400, detail="海外数据必须选择国家")
    else:
        country_code = "CN"
        data_region = "domestic"
    data_year_raw = payload.get("data_year")
    data_year: int | None = int(data_year_raw) if data_year_raw is not None else None
    data_month_raw = payload.get("data_month")
    data_month: int | None = int(data_month_raw) if data_month_raw is not None else None
    if filename_hints.month is not None:
        if data_year is None:
            data_year = filename_hints.month // 100
        if data_month is None:
            data_month = filename_hints.month % 100

    # 校验必填字段映射（同步校验，快）；文件名已识别的字段不再要求映射
    mapped_targets = {v for k, v in mapping.items() if k not in ignore_columns and v != "__ext__"}
    inferred_fields = set()
    if filename_hints.month is not None or "week" in mapped_targets:
        inferred_fields.add("month")
    if filename_hints.platform is not None:
        inferred_fields.add("platform")
    if filename_hints.platform == "kuaishou":
        if not filename_hints.month or not filename_hints.category_code:
            raise HTTPException(status_code=422, detail="快手文件名须包含唯一月份和可识别的系统品类")
        if not is_kuaishou_mapping({k: v for k, v in mapping.items() if k not in ignore_columns}):
            raise HTTPException(status_code=422, detail="请使用快手飞瓜字段映射：商品价格、预估直播销量、预估直播销售额、商品链接")
        inferred_fields.add("item_id")
    missing = REQUIRED_FIELDS - mapped_targets - inferred_fields
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"以下必填字段未映射：{', '.join(sorted(missing))}"
        )

    try:
        inspect_upload_periods(
            tmp_path, mapping, ignore_columns, period_type=payload.get("period_type"),
            default_week=payload.get("week"), filename_month=filename_hints.month,
            selected_weeks=payload.get("weeks"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Older open pages may submit directly without calling /validate. Keep
    # quality warnings optional, but require a review before importing them.
    if payload.get("quality_reviewed") is not True:
        report = validate_upload(payload, db)
        if report["issue_count"]:
            return JSONResponse(
                status_code=409,
                content={
                    "code": "upload_quality_review_required",
                    "detail": (f"发现 {report['affected_rows']} 行共 {report['issue_count']} 处数据问题，"
                               "请选择“返回检查”或“仍然上传”。"),
                    "report": report,
                },
            )

    # 创建 job 记录
    job = UploadConfirmJob(
        status="pending",
        stage="pending",
        stage_label="等待处理",
        progress=0,
        filename=original_filename,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    t = threading.Thread(
        target=_run_upload_confirm_thread,
        args=(
            job.id,
            str(tmp_path),
            original_filename,
            mapping,
            ignore_columns,
            save_template_name,
            template_id_use,
            data_region,
            country_code,
            batch_key,
            filename_hints.month,
            filename_hints.platform,
            filename_hints.category_code,
            filename_hints.category_name,
            data_year,
            data_month,
            payload.get("period_type"),
            payload.get("week"),
            payload.get("weeks"),
        ),
        daemon=True,
    )
    # Register before starting: polling must never mistake startup for a restart.
    _upload_progress[job.id] = 0
    try:
        t.start()
    except Exception:
        _upload_progress.pop(job.id, None)
        raise

    return {"job_id": job.id, "status": "pending"}


def _upload_job_response(job: UploadConfirmJob) -> dict:
    resp = {
        "job_id": job.id,
        "file_id": job.file_id,
        "filename": job.filename,
        "status": job.status,
        "stage": job.stage,
        "stage_label": job.stage_label,
        "progress": job.progress,
        "total_rows": job.total_rows,
        "processed_rows": job.processed_rows,
        "inserted_rows": job.inserted_rows,
        "skipped_rows": job.skipped_rows,
        "error_msg": job.error_msg,
        "created_at": format_beijing_datetime(job.created_at),
        "finished_at": format_beijing_datetime(job.finished_at),
    }
    if job.status == "done" and job.result_data:
        resp.update(job.result_data)
    return resp


@router.get("/confirm/jobs")
def list_upload_confirm_jobs(
    status: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    _mark_interrupted_upload_jobs(db)
    q = db.query(UploadConfirmJob).filter(
        UploadConfirmJob.filename.isnot(None),
        UploadConfirmJob.filename != "",
    )
    if status:
        q = q.filter(UploadConfirmJob.status == status)
    else:
        q = q.filter(UploadConfirmJob.status.in_(["pending", "running", "error"]))
    jobs = q.order_by(UploadConfirmJob.created_at.desc(), UploadConfirmJob.id.desc()).limit(limit).all()
    return [_upload_job_response(job) for job in jobs]


@router.get("/confirm/jobs/{job_id}")
def get_upload_confirm_job(job_id: int, db: Session = Depends(get_db)):
    """轮询上传确认任务状态和进度。"""
    _mark_interrupted_upload_jobs(db)
    job = db.query(UploadConfirmJob).filter_by(id=job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")

    return _upload_job_response(job)


@router.post("/confirm/jobs/{job_id}/cancel")
def cancel_upload_confirm_job(job_id: int, db: Session = Depends(get_db)):
    job = db.query(UploadConfirmJob).filter_by(id=job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job.status not in ("pending", "running"):
        raise HTTPException(status_code=409, detail="任务已结束，不能取消")

    job.status = "cancelled"
    job.stage = "cancelled"
    job.stage_label = "已取消"
    job.error_msg = "用户取消上传处理"
    job.finished_at = datetime.utcnow()
    db.commit()
    db.refresh(job)
    _upload_progress.pop(job_id, None)
    return _upload_job_response(job)


@router.delete("/confirm/jobs/{job_id}")
def delete_upload_confirm_job(job_id: int, db: Session = Depends(get_db)):
    job = db.query(UploadConfirmJob).filter_by(id=job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job.status not in ("error", "cancelled"):
        raise HTTPException(status_code=409, detail="任务处理中，不能删除")

    db.delete(job)
    db.commit()
    _upload_progress.pop(job_id, None)
    return {"message": "已删除"}
