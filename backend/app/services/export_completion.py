"""Task-wide completion checks shared by finished-data export entry points."""
from fastapi import HTTPException
from sqlalchemy import and_, exists, or_
from sqlalchemy.orm import Session
from app.models.schemas import MatchResult, ModelRecord
from app.services.clean_task_queue import lock_idle_clean_jobs
from app.services.exporter import ATTRS_SHEET, STAGED_HEADERS

BLOCKING_STATUSES = ('pending', 'text_only', 'disputed', 'model_pending', 'invalid_model')
READY_STATUSES = ('url_matched', 'matched', 'confirmed', 'ai_confirmed')
BLOCKING_QUEUES = '未识别品牌、URL映射待确认、待确认、争议复核、型号失效、机型待核对'


def ensure_export_tasks_complete(db: Session, job_ids, *, task_export: bool = False) -> bool:
    """Validate the locked scope and return whether its workbook may contain the attributes sheet."""
    ids = sorted(set(job_ids))
    if not ids:
        return False
    jobs = lock_idle_clean_jobs(db, ids)
    if any(job.status not in ('reviewing', 'done', 'published') for job in jobs):
        raise HTTPException(409, '清洗任务尚未处理完成，不能导出')
    # A filter that happens to resolve to one task is still a finished-data export.
    allow_attrs = False
    if task_export and len(jobs) == 1 and not jobs[0].week_of_month:
        scope = jobs[0].source_scope or {}
        months = scope.get('months') if isinstance(scope, dict) else None
        allow_attrs = not isinstance(months, list) or len(months) <= 1
    blocked = BLOCKING_STATUSES if allow_attrs else (*BLOCKING_STATUSES, 'attrs_pending')
    unfinished = db.query(MatchResult.id).filter(
        MatchResult.clean_job_id.in_(ids),
        or_(MatchResult.match_status.in_(blocked), and_(
            MatchResult.match_status.in_(READY_STATUSES),
            ~exists().where(ModelRecord.id == MatchResult.model_id),
        )),
    ).first()
    if unfinished:
        queues = BLOCKING_QUEUES if allow_attrs else BLOCKING_QUEUES + '、待补属性'
        raise HTTPException(409, f'请先完成整个任务中以下队列的处理：{queues}须全部清空后才能导出')
    return allow_attrs


def ensure_completed_workbook(path, pending_rows=None, *, allow_attrs: bool = False) -> None:
    """Reject legacy files containing unfinished sheets even after tasks are resolved."""
    from openpyxl import load_workbook
    if pending_rows:
        raise HTTPException(409, '该历史文件包含未完成数据，请重新导出')
    from zipfile import BadZipFile
    from openpyxl.utils.exceptions import InvalidFileException
    try:
        workbook = load_workbook(path, read_only=True)
    except (BadZipFile, InvalidFileException, OSError, ValueError):
        raise HTTPException(409, '该历史文件无法校验完成状态，请重新导出') from None
    try:
        for sheet in workbook:
            if sheet.title in ('已排除', '已忽略', '干扰项过滤'):
                continue
            headers = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
            if sheet.title == ATTRS_SHEET and allow_attrs and list(headers) == STAGED_HEADERS:
                continue
            # Old pending_rows counted only "pending". Check the actual format
            # as well: URL/staged sheets may have truncated or colliding titles.
            if not {'产品系列', '型号', '调整后价格'}.issubset(headers):
                raise HTTPException(409, '该历史文件包含未完成数据或格式过旧，请重新导出')
    finally:
        workbook.close()
