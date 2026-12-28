"""
型号匹配 API
"""
import io
import json
import logging
import math
import time
import uuid
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from threading import Thread
from typing import Optional
from urllib.parse import quote

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.services import attribute_checks as checks
from app.services.url_mapping_enablement import confirmation_period
from app.models.schemas import AttributeCheck
from app.services.model_review import spec_version, row_version, valid_spec_value
from app.services.review_search import apply_ranges, contains_any, field_keywords
from app.services.brand_display import first_brand_text
from app.core.auth_deps import get_current_user
from app.core.permissions import visible_category_codes
from app.core.config import settings
from app.models.database import get_db, SessionLocal
from sqlalchemy import and_, case, exists, func, or_
from app.models.schemas import (
    MatchResult, MatchResultOut, MatchSummary,
    CleanJobRecord, RawDataRecord, ModelRecord, BrandRecord,
    MatchResultAttr, MatchResultCandidate, MatchCandidateOut, ItemUrlMapping, Category,
    MetadataSpec, ModelSpec, CleanedDataRecord,
    DispatchItem,
    PaginatedResponse,
    MatchTransferLog,
    User,
)
from app.services.clean_task_snapshot import ACTIVE_TASK_STATUSES, touch_clean_job
from app.services.data_cleaner import _load_brand_alias_map, manual_brand_std
from app.services.export_guards import ensure_export_row_limit
from app.services.export_completion import ensure_export_tasks_complete
from app.services.currency_service import build_rate_map, currency_amounts
from app.services.exclusion_store import (
    remove_exclusion_for_raw,
    upsert_exclusion_for_raw,
)
from app.services.url_mapping_periods import mapping_for_business_month, write_confirmed_mapping
from app.services.matcher import run_match, run_match_for_result
from app.services.custom_fields import (
    get_match_category_code,
    get_review_fields,
    load_all_export_fields,
    load_fields_by_category,
    resolve_effective_values,
    set_manual_value,
)
from app.services.price_auditor import audit_price
from app.services.price_values import price_range, display_price, record_price_range
from app.services.model_review import selection_status, model_spec_states, STAGED_STATUSES
from app.utils.text_utils import title_key


MAX_STORED_SALES_QTY = 2_147_483_647
MIN_STORED_SALES_QTY = -2_147_483_648
MAX_STORED_SALES_COEFFICIENT = Decimal("9999999999.9999")
MAX_STORED_SALES_AMOUNT = Decimal("999999999999.99")
SALES_COEFFICIENT_QUANTUM = Decimal("0.0001")
from app.utils.time_utils import format_beijing_datetime

from app.services.clean_task_queue import guard_queued_match_mutation, clean_execution_lock

router = APIRouter(prefix="/api/match", tags=["match"], dependencies=[Depends(guard_queued_match_mutation)])
logger = logging.getLogger(__name__)

# 可发布/可复核的匹配状态（发布与复核队列共用口径）
REVIEWABLE_MATCH_STATUSES = ("url_matched", "matched", "confirmed", "ai_confirmed")


def _visible_match_category_codes(db: Session, current_user: User) -> set[str] | None:
    if getattr(current_user, "is_admin", 0) == 1:
        return None
    if not getattr(current_user, "category_permissions", None):
        return None
    all_codes = [code for code, in db.query(Category.code).order_by(Category.sort_order, Category.name).all()]
    if not all_codes:
        return None
    return set(visible_category_codes(current_user, all_codes))


def _filter_match_clean_job_visible_categories(query, db: Session, current_user: User):
    visible_codes = _visible_match_category_codes(db, current_user)
    if visible_codes is None:
        return query
    return query.filter(or_(
        CleanJobRecord.category_code.in_(visible_codes),
        CleanJobRecord.dispatch_category_code.in_(visible_codes),
        and_(CleanJobRecord.category_code.is_(None), CleanJobRecord.dispatch_category_code.is_(None)),
    ))


def _filter_reviewed_visible_categories(query, db: Session, current_user: User):
    if _visible_match_category_codes(db, current_user) is None:
        return query
    visible_jobs = _filter_match_clean_job_visible_categories(db.query(CleanJobRecord.id), db, current_user)
    return query.filter(MatchResult.clean_job_id.in_(visible_jobs))


def _get_visible_match_clean_job_or_404(db: Session, current_user: User, clean_job_id: int) -> CleanJobRecord:
    q = db.query(CleanJobRecord).filter(CleanJobRecord.id == clean_job_id)
    q = _filter_match_clean_job_visible_categories(q, db, current_user)
    job = q.first()
    if not job:
        raise HTTPException(status_code=404, detail="清洗任务不存在")
    return job


def _get_visible_match_result_or_404(db: Session, current_user: User, match_id: int) -> MatchResult:
    q = (
        db.query(MatchResult)
        .outerjoin(CleanJobRecord, MatchResult.clean_job_id == CleanJobRecord.id)
        .filter(MatchResult.id == match_id)
    )
    q = _filter_match_clean_job_visible_categories(q, db, current_user)
    mr = q.first()
    if not mr:
        raise HTTPException(status_code=404, detail="匹配记录不存在")
    return mr

# ── 进度状态（内存，key=clean_job_id）────────────────────────────────
# {
#   clean_job_id: {
#     "status":    "running" | "done" | "error",
#     "total":     int,
#     "processed": int,
#     "matched":   int,
#     "started_at": float,
#     "finished_at": float | None,
#     "error":     str | None,
#   }
# }
_progress: dict[int, dict] = {}

SAME_TITLE_ACTIONABLE_STATUSES = {"pending", "text_only", "disputed"}


def _same_title_key(value: str | None) -> str:
    return title_key(value)


def _same_title_rows(
    db: Session,
    match_id: int,
    match_statuses: set[str] | None = None,
):
    current = (
        db.query(MatchResult, RawDataRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .filter(MatchResult.id == match_id)
        .first()
    )
    if not current:
        raise HTTPException(status_code=404, detail="匹配记录不存在")

    current_mr, current_raw = current
    key = _same_title_key(current_raw.item_name)
    if not key:
        return current_mr, []

    filters = [
        MatchResult.clean_job_id == current_mr.clean_job_id,
        RawDataRecord.item_name_norm == key,
    ]
    # Batch confirm/exclude only ever mutates actionable statuses.  Applying
    # that predicate in SQL avoids loading already-confirmed/excluded rows
    # when a title group is large; preview leaves it unset to preserve its
    # complete status_counts response.
    if match_statuses is not None:
        filters.append(MatchResult.match_status.in_(match_statuses))

    candidates = (
        db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        # ``item_name_norm`` is populated at ingest and indexed.  Filtering
        # by it here keeps the database from materializing every result in a
        # large clean job just to run title_key() in Python.
        .filter(*filters)
        .order_by(MatchResult.id)
        .all()
    )
    return current_mr, candidates


def _same_title_item_payload(mr: MatchResult, rd: RawDataRecord, model: ModelRecord | None) -> dict:
    return {
        "id": mr.id,
        "raw_data_id": mr.raw_data_id,
        "item_name": rd.item_name,
        "item_url": rd.item_url,
        "brand_raw": rd.brand_raw,
        "match_status": mr.match_status,
        "model_id": mr.model_id,
        "model_code": model.model_code if model else None,
        "brand_code": model.brand_code if model else None,
        "sales_qty": rd.sales_qty,
        "actionable": mr.match_status in SAME_TITLE_ACTIONABLE_STATUSES,
    }


def _allowed_same_title_statuses(payload: dict) -> set[str]:
    raw_statuses = payload.get("include_statuses")
    if raw_statuses is None:
        raw_statuses = list(SAME_TITLE_ACTIONABLE_STATUSES)
    if not isinstance(raw_statuses, list):
        raise HTTPException(status_code=400, detail="include_statuses 必须是数组")
    statuses = {str(status) for status in raw_statuses}
    invalid = statuses - SAME_TITLE_ACTIONABLE_STATUSES
    if invalid:
        raise HTTPException(status_code=400, detail=f"不支持批量处理状态: {sorted(invalid)[0]}")
    return statuses


def _upsert_url_mapping_for_raw(db: Session, rd: RawDataRecord, model: ModelRecord, source: str = "match_confirm") -> bool:
    return write_confirmed_mapping(db, rd, model, source)


def _clean_job_category_code(db: Session, clean_job_id: int | None) -> str | None:
    if not clean_job_id:
        return None
    job = db.query(CleanJobRecord).filter(CleanJobRecord.id == clean_job_id).first()
    if not job:
        return None
    return job.category_code or job.dispatch_category_code


def confirm_single_review(db: Session, mr: MatchResult, model: ModelRecord, *, auto_confirm_complete: bool = True) -> bool:
    """将一条 MatchResult 确认为指定型号；不做 commit，由调用方负责。"""
    mr.task_specs = None
    mr.model_id = model.id
    mr.match_status = selection_status(db, model, mr.clean_job_id, auto_confirm_complete=auto_confirm_complete)
    mr.matched_by = "manual"
    mr.match_source = "manual"
    mr.dispute_reason = None
    mr.review_note = None
    mr.reviewed_at = datetime.utcnow()

    mapping_changed = False
    if mr.raw_data_id:
        rd_for_url = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
        if rd_for_url and mr.match_status == "confirmed":
            mapping_changed = _upsert_url_mapping_for_raw(db, rd_for_url, model, source="match_confirm")

    db.query(MatchResultAttr).filter(MatchResultAttr.match_result_id == mr.id).delete()
    return mapping_changed


MANUAL_TERMINAL_STATUSES = {"ai_confirmed", "confirmed", "excluded", "ignored", "disputed", *STAGED_STATUSES}


def _snapshot_prev_state(mr: MatchResult) -> None:
    """记录当前状态作为撤销回滚点。人工三态之外（比如 pending / matched）也照录，
    这样从任意状态执行手工操作后都可以回到操作前的样子。"""
    mr.prev_task_specs = mr.task_specs
    mr.prev_match_status = mr.match_status
    mr.prev_model_id = mr.model_id
    mr.prev_matched_by = mr.matched_by
    mr.prev_match_source = mr.match_source
    mr.prev_dispute_reason = mr.dispute_reason
    mr.prev_review_note = mr.review_note
    mr.prev_reviewed_at = mr.reviewed_at


def _clear_prev_state(mr: MatchResult) -> None:
    mr.prev_task_specs = None
    mr.prev_match_status = None
    mr.prev_model_id = None
    mr.prev_matched_by = None
    mr.prev_match_source = None
    mr.prev_dispute_reason = None
    mr.prev_review_note = None
    mr.prev_reviewed_at = None


def _restore_prev_state(mr: MatchResult) -> None:
    mr.task_specs = mr.prev_task_specs
    if mr.prev_match_status is not None:
        mr.match_status = mr.prev_match_status
        mr.model_id = mr.prev_model_id
        mr.matched_by = mr.prev_matched_by or "auto"
        mr.match_source = mr.prev_match_source
        mr.dispute_reason = mr.prev_dispute_reason
        mr.review_note = mr.prev_review_note
        mr.reviewed_at = mr.prev_reviewed_at
    else:
        # 老数据没有快照（迁移前误操作的历史记录），兜底重置为 pending
        mr.match_status = "pending"
        mr.model_id = None
        mr.matched_by = "auto"
        mr.match_source = None
        mr.dispute_reason = None
        mr.review_note = None
        mr.reviewed_at = None
    _clear_prev_state(mr)


def _is_revertible(mr: MatchResult) -> bool:
    # 有 prev_* 快照就精准回滚到操作前状态；即便老数据没有快照，只要当前是人工三态，
    # 也允许撤销——按空快照兜底为 pending，让部署前的历史误操作也能修正
    return bool(mr and mr.match_status in MANUAL_TERMINAL_STATUSES)


def _run_post_confirm_hooks(db: Session, match_result_ids: list[int]) -> dict:
    db.flush()
    match_result_ids = [row.id for row in db.query(MatchResult.id).filter(
        MatchResult.id.in_(match_result_ids), MatchResult.match_status.in_(["confirmed", "ai_confirmed"]))]
    if not match_result_ids:
        return {"matched_attrs": 0, "items_processed": 0}
    from app.services.attribute_matcher import run_attribute_matching
    attr_result = run_attribute_matching(db, match_result_ids, commit=False)
    try:
        audit_price(db, match_result_ids, commit=False)
    except Exception:
        logger.exception("Price audit failed after batch confirming match_result_ids=%s", match_result_ids)
        raise
    return attr_result


def _run_match_thread(clean_job_id: int):
    """在独立线程中执行匹配，更新 _progress"""
    db = SessionLocal()
    try:
        _progress[clean_job_id].update(status="running", started_at=time.time())

        def on_progress(processed: int, total: int, matched: int):
            _progress[clean_job_id].update(
                processed=processed, total=total, matched=matched
            )

        with clean_execution_lock(db.get_bind()) as execution_connection:
            if execution_connection is None:
                raise RuntimeError("后台正在执行清洗任务，请稍后重试匹配")
            with SessionLocal(bind=execution_connection) as execution_db:
                stats = run_match(execution_db, clean_job_id, progress_cb=on_progress)
        _progress[clean_job_id].update(
            status="done",
            total=stats["total"],
            processed=stats["total"],
            matched=stats["matched"],
            finished_at=time.time(),
        )
    except Exception as e:
        _progress[clean_job_id].update(status="error", error=str(e), finished_at=time.time())
    finally:
        db.close()


@router.post("/run")
def run_match_job(payload: dict, db: Session = Depends(get_db)):
    """启动后台匹配任务，立即返回。通过 /progress/{id} 轮询进度。"""
    clean_job_id: int = payload.get("clean_job_id")
    if not clean_job_id:
        raise HTTPException(status_code=400, detail="clean_job_id 不能为空")

    job = db.query(CleanJobRecord).filter(CleanJobRecord.id == clean_job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="清洗任务不存在")

    # 若已在运行则拒绝重复触发
    if _progress.get(clean_job_id, {}).get("status") == "running":
        raise HTTPException(status_code=409, detail="该任务匹配正在进行中，请勿重复触发")

    _progress[clean_job_id] = {
        "status": "running",
        "total": 0,
        "processed": 0,
        "matched": 0,
        "started_at": time.time(),
        "finished_at": None,
        "error": None,
    }

    t = Thread(target=_run_match_thread, args=(clean_job_id,), daemon=True)
    t.start()

    return {"status": "started", "clean_job_id": clean_job_id}


@router.get("/progress/{clean_job_id}")
def get_match_progress(clean_job_id: int):
    """查询匹配进度"""
    p = _progress.get(clean_job_id)
    if not p:
        return {"status": "idle"}

    result = dict(p)
    if p["total"] > 0 and p["status"] == "running":
        elapsed = time.time() - p["started_at"]
        rate = p["processed"] / elapsed if elapsed > 0 else 0
        remaining_items = p["total"] - p["processed"]
        result["eta_seconds"] = int(remaining_items / rate) if rate > 0 else None
        result["rate"] = round(rate)
    else:
        result["eta_seconds"] = None
        result["rate"] = None

    return result


_REVIEW_SEARCH_FIELDS = {"item_name", "item_id", "brand_raw", "brand_code", "shop_name", "model_code", "series"}


def _apply_review_keyword_filter(q, fields: dict[str, str], *, group_brand: bool = False):
    columns = {
        "item_name": [RawDataRecord.item_name],
        "item_id": [RawDataRecord.item_id],
        "brand_raw": [RawDataRecord.brand_raw],
        "shop_name": [RawDataRecord.shop_name],
        "model_code": [ModelRecord.model_code],
        "series": [ModelRecord.series],
        "brand_code": [ModelRecord.brand_code, BrandRecord.brand_name],
    }
    if "brand_code" in fields:
        q = q.outerjoin(BrandRecord, BrandRecord.brand_code == ModelRecord.brand_code)
        if group_brand:
            q = q.group_by(BrandRecord.id)
    for field, value in fields.items():
        q = q.filter(contains_any(columns[field], value))
    return q


def _check_category(db, user, clean_job_id):
    job = _get_visible_match_clean_job_or_404(db, user, clean_job_id)
    category = job.category_code or job.dispatch_category_code
    visible = _visible_match_category_codes(db, user)
    if not category or (visible is not None and category not in visible):
        raise HTTPException(404, "任务品类不存在或无权限")
    return category


@router.get("/{clean_job_id}/attribute-checks")
def get_attribute_checks(clean_job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    category = _check_category(db, current_user, clean_job_id)
    return {
        "category": category,
        "fields": list(checks.definitions(db, category).values()),
        "rules": db.query(AttributeCheck).filter_by(category_code=category).order_by(AttributeCheck.id).all(),
    }


@router.post("/{clean_job_id}/attribute-checks")
@router.put("/{clean_job_id}/attribute-checks/{rule_id}")
def save_attribute_check(clean_job_id: int, payload: checks.RuleInput, rule_id: int | None = None,
                         db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    category = _check_category(db, current_user, clean_job_id)
    if rule_id is None:
        rule = AttributeCheck(category_code=category, version=1)
    else:
        rule = db.query(AttributeCheck).filter_by(category_code=category, id=rule_id).with_for_update().first()
        if not rule or payload.version != rule.version:
            raise HTTPException(409, "规则已变更，请重新打开设置")
        rule.version += 1
    if payload.condition_field in payload.requirements:
        raise HTTPException(422, "检查项不能与触发属性相同")
    if payload.enabled or rule_id is None:
        checks.validate_fields(checks.definitions(db, category),
                               {payload.condition_field: payload.condition_value, **payload.requirements}, rule=True)
    for name, value in payload.model_dump(exclude={"version"}).items():
        setattr(rule, name, value)
    db.add(rule)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "当前品类已有同名规则")
    db.refresh(rule)
    return rule


@router.delete("/{clean_job_id}/attribute-checks/{rule_id}")
def delete_attribute_check(clean_job_id: int, rule_id: int, version: int,
                           db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    category = _check_category(db, current_user, clean_job_id)
    if not db.query(AttributeCheck).filter_by(category_code=category, id=rule_id, version=version).delete():
        raise HTTPException(409, "规则已变更，请重新打开设置")
    db.commit()
    return {"deleted": True}


def _task_edit_context(db, user, match_id, model_id, *, lock=False):
    mr = _get_visible_match_result_or_404(db, user, match_id)
    if lock:
        mr = db.query(MatchResult).filter_by(id=match_id).populate_existing().with_for_update().one()
    category = _check_category(db, user, mr.clean_job_id)
    raw = db.get(RawDataRecord, mr.raw_data_id)
    if not raw or not confirmation_period(raw.month):
        raise HTTPException(422, "商品缺少有效业务月份，无法按月修改")
    if mr.match_status not in (*checks.CHECKABLE, "disputed"):
        raise HTTPException(409, "当前状态不允许修改，请刷新")
    q = db.query(ModelRecord).filter_by(id=model_id, category_code=category, status="active")
    model = (q.with_for_update() if lock else q).first()
    if not model:
        raise HTTPException(422, "请选择本品类的有效型号")
    fields = checks.definitions(db, category)
    shared = {s.spec_name: s.spec_value or "" for s in db.query(ModelSpec).filter_by(model_id=model.id)
              .order_by(ModelSpec.id)}
    shared = checks.current_specs(category, shared)
    version = json.dumps([mr.clean_job_id, row_version(mr, raw), mr.task_specs, spec_version(db, model)],
                         ensure_ascii=False, sort_keys=True)
    return mr, raw, model, fields, shared, version


@router.get("/items/{match_id}/task-edit")
def task_edit_preview(match_id: int, model_id: int, db: Session = Depends(get_db),
                      current_user: User = Depends(get_current_user)):
    mr, raw, model, fields, shared, version = _task_edit_context(db, current_user, match_id, model_id)
    local = mr.task_specs if mr.model_id == model.id else None
    return dict(month=raw.month, fields=list(fields.values()), version=version,
                shared=shared, specs={**shared, **(local or {})}, model_id=model.id)


@router.put("/items/{match_id}/task-edit")
def edit_task_item(match_id: int, payload: checks.TaskEdit, db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    mr, raw, model, fields, shared, version = _task_edit_context(db, current_user, match_id, payload.model_id, lock=True)
    if payload.version != version:
        raise HTTPException(409, "商品、型号或属性已变更，请重新打开修改")
    updates = {name: value.strip() for name, value in payload.specs.items()}
    checks.validate_fields(fields, updates)
    local = dict(mr.task_specs or {}) if mr.model_id == model.id else {}
    for name, value in updates.items():
        if value == shared.get(name, ""):
            local.pop(name, None)
        else:
            local[name] = value
    values = {**shared, **local}
    missing = [name for name, field in fields.items() if field.required and not valid_spec_value(field, values.get(name))]
    if missing:
        raise HTTPException(422, "请补齐必填属性：" + "、".join(missing))
    _snapshot_prev_state(mr)
    mr.model_id, mr.task_specs = model.id, local
    mr.match_status, mr.matched_by, mr.match_source = "confirmed", "manual", "task_edit"
    mr.reviewed_at = datetime.utcnow()
    mr.review_note = mr.dispute_reason = None
    mr.price_ref = mr.price_flag = None
    db.query(MatchResultAttr).filter_by(match_result_id=mr.id).delete(synchronize_session=False)
    _run_post_confirm_hooks(db, [mr.id])
    touch_clean_job(db, mr.clean_job_id)
    errors = checks.errors_for(checks.active_rules(db, model.category_code), values)
    db.commit()
    return {"id": match_id, "check_errors": errors}


@router.get("/{clean_job_id}/summary", response_model=MatchSummary)
def get_match_summary(
    clean_job_id: int,
    keyword: Optional[str] = Query(None),
    search_by: str = Query("item_name"),
    search_filters: Optional[str] = None,
    category_name: Optional[str] = Query(None),
    price_min: Optional[float] = Query(None, ge=0),
    price_max: Optional[float] = Query(None, ge=0),
    sales_min: Optional[int] = Query(None, ge=0),
    sales_max: Optional[int] = Query(None, ge=0),
    top_brands: Optional[int] = Query(None, ge=1, le=500, description="统计仅限当前任务内销量前 N 品牌"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """查看某次清洗任务的匹配统计，无记录时返回全零（不报错）。

    支持与复核队列一致的筛选（keyword/search_by/category_name/价格/销量/top_brands），
    传入时统计即为筛选后的条数。
    """
    clean_job = _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
    dispatch_batch_id = clean_job.dispatch_batch_id
    if dispatch_batch_id is not None:
        di_join_cond = (
            (DispatchItem.raw_data_id == MatchResult.raw_data_id) &
            (DispatchItem.batch_id == dispatch_batch_id)
        )
    else:
        di_join_cond = (DispatchItem.raw_data_id == None)  # noqa: E711

    fields = field_keywords(_REVIEW_SEARCH_FIELDS, search_by, keyword, search_filters)

    # The default summary has no row-level filters.  Keep that query on the
    # match_results job/status index and only add joins when a supplied filter
    # actually needs the related table.
    needs_raw = (
        bool(fields.keys() & {"item_name", "item_id", "brand_raw", "shop_name"})
        or price_min is not None
        or price_max is not None
        or sales_min is not None
        or sales_max is not None
    )
    needs_model = bool(fields.keys() & {"brand_code", "model_code", "series"})
    needs_dispatch = bool(category_name)

    q = db.query(MatchResult.id).filter(MatchResult.clean_job_id == clean_job_id)
    if needs_raw:
        q = q.join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
    if needs_model:
        q = q.outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
    if needs_dispatch:
        q = q.outerjoin(DispatchItem, di_join_cond).outerjoin(
            Category, DispatchItem.category_code == Category.code
        )

    q = _apply_review_keyword_filter(q, fields)
    if category_name:
        q = q.filter(Category.code == category_name)
    q = apply_ranges(q, dict(price_min=price_min, price_max=price_max, sales_min=sales_min, sales_max=sales_max))
    if top_brands and top_brands > 0:
        q = _apply_top_brands_filter(db, q, clean_job_id, top_brands)

    # Keep the filter semantics above (including the GROUP BY that collapses
    # duplicate dispatch-item joins), but do all counting in SQL.  The old
    # implementation materialised every matching ID and then every
    # MatchResult row in Python, which made opening a large review task read
    # the whole result set twice.
    filtered_id_query = q.with_entities(MatchResult.id)
    if needs_dispatch:
        # A raw row can have multiple dispatch rows; preserve the old
        # de-duplication semantics only when that join is present.
        filtered_id_query = filtered_id_query.group_by(MatchResult.id)
    filtered_ids = filtered_id_query.subquery()
    aggregate = (
        db.query(
            func.count(MatchResult.id).label("total"),
            func.sum(case((checks.check_filter(db, clean_job), 1), else_=0)).label("checks"),
            func.sum(case((MatchResult.match_status == "url_matched", 1), else_=0)).label("url_matched"),
            func.sum(case((MatchResult.match_status == "matched", 1), else_=0)).label("matched"),
            func.sum(case((MatchResult.match_status == "text_only", 1), else_=0)).label("text_only"),
            func.sum(case((MatchResult.match_status == "pending", 1), else_=0)).label("pending"),
            func.sum(case((MatchResult.match_status == "confirmed", 1), else_=0)).label("confirmed"),
            func.sum(case((MatchResult.match_status == "ai_confirmed", 1), else_=0)).label("ai_confirmed"),
            func.sum(case((MatchResult.match_status == "model_pending", 1), else_=0)).label("model_pending"),
            func.sum(case((MatchResult.match_status == "attrs_pending", 1), else_=0)).label("attrs_pending"),
            func.sum(case((MatchResult.match_status == "excluded", 1), else_=0)).label("excluded"),
            func.sum(case((MatchResult.match_status == "ignored", 1), else_=0)).label("ignored"),
            func.sum(case((MatchResult.match_status == "disputed", 1), else_=0)).label("disputed"),
            func.sum(case((MatchResult.is_disabled == 1, 1), else_=0)).label("disabled"),
            func.sum(case(
                (and_(MatchResult.match_status == "pending", MatchResult.brand_identified == 0), 1),
                else_=0,
            )).label("unidentified_brand"),
            func.sum(case(
                (
                    and_(
                        MatchResult.match_status.in_(("url_matched", "matched")),
                        MatchResult.match_source.in_(("s0", "historical", "previous_edit")),
                    ),
                    1,
                ),
                else_=0,
            )).label("precise_matched"),
            func.sum(case(
                (
                    and_(
                        MatchResult.match_status.in_(REVIEWABLE_MATCH_STATUSES),
                        ~exists().where(MatchResultAttr.match_result_id == MatchResult.id),
                    ),
                    1,
                ),
                else_=0,
            )).label("missing_attrs"),
            func.sum(case(
                (
                    and_(
                        MatchResult.match_status.in_(REVIEWABLE_MATCH_STATUSES),
                        or_(
                            MatchResult.model_id.is_(None),
                            ~exists().where(ModelRecord.id == MatchResult.model_id),
                        ),
                    ),
                    1,
                ),
                else_=0,
            )).label("invalid_model"),
            func.coalesce(func.sum(RawDataRecord.sales_qty), 0).label("total_sales_qty"),
        )
        .join(filtered_ids, MatchResult.id == filtered_ids.c.id)
        .outerjoin(RawDataRecord, RawDataRecord.id == MatchResult.raw_data_id)
        .one()
    )

    def count_value(name: str) -> int:
        # SUM returns NULL on an empty result set (and some drivers return a
        # decimal/integer wrapper), while the API has always exposed ints.
        return int(getattr(aggregate, name) or 0)

    return MatchSummary(
        clean_job_id=clean_job_id,
        total=count_value("total"),
        checks=count_value("checks"),
        url_matched=count_value("url_matched"),
        precise_matched=count_value("precise_matched"),
        matched=count_value("matched"),
        text_only=count_value("text_only"),
        pending=count_value("pending"),
        confirmed=count_value("confirmed"),
        ai_confirmed=count_value("ai_confirmed"),
        model_pending=count_value("model_pending"),
        attrs_pending=count_value("attrs_pending"),
        excluded=count_value("excluded"),
        ignored=count_value("ignored"),
        disputed=count_value("disputed"),
        disabled=count_value("disabled"),
        unidentified_brand=count_value("unidentified_brand"),
        missing_attrs=count_value("missing_attrs"),
        invalid_model=count_value("invalid_model"),
        total_sales_qty=count_value("total_sales_qty"),
    )


def _top_brand_stds(db: Session, clean_job_id: int, top_n: int) -> list[str]:
    """当前清洗任务内按清洗后标准品牌码汇总销量，返回销量前 top_n 的品牌码列表。

    品牌标准码取 cleaned_data.brand_std（清洗时由品牌写法库标准化，无命中回退品牌原名）；
    销量为空的品牌按 0 计；brand_std 为空 / 为 None 的行不参与排名。
    """
    sum_expr = func.coalesce(func.sum(CleanedDataRecord.sales_qty), 0)
    rows = (
        db.query(CleanedDataRecord.brand_std, sum_expr.label("total_sales"))
        .filter(
            CleanedDataRecord.clean_job_id == clean_job_id,
            CleanedDataRecord.brand_std.isnot(None),
            CleanedDataRecord.brand_std != "",
        )
        .group_by(CleanedDataRecord.brand_std)
        .order_by(sum_expr.desc())
        .limit(top_n)
        .all()
    )
    return [r[0] for r in rows if r[0]]


def _apply_top_brands_filter(
    db: Session,
    q,
    clean_job_id: int,
    top_brands: int,
):
    """给复核队列查询追加「仅看销量前 top_brands 品牌」过滤。

    raw_data.brand_std 全库为 NULL（品牌标准化写 cleaned_data.brand_std），
    故通过 cleaned_data 子查询取出前 N 品牌对应的 raw_data_id 再过滤。
    """
    top_stds = _top_brand_stds(db, clean_job_id, top_brands)
    if not top_stds:
        # Keep this independent of the caller's joins; summary can be built
        # from match_results alone when no row-level filter is active.
        return q.filter(MatchResult.id == -1)
    subq = (
        db.query(CleanedDataRecord.raw_data_id)
        .filter(
            CleanedDataRecord.clean_job_id == clean_job_id,
            CleanedDataRecord.brand_std.in_(top_stds),
        )
    )
    return q.filter(MatchResult.raw_data_id.in_(subq))


def _apply_queue_constraints(q, filters):
    if filters.get("white_label"):
        q = q.filter(exists().where(
            MatchResultCandidate.match_result_id == MatchResult.id,
            MatchResultCandidate.match_source == "white_label",
        ))
    return apply_ranges(q, filters)


def _build_review_queue_query(
    db: Session,
    clean_job_id: int,
    tab: str,
    keyword: Optional[str],
    search_by: str,
    category_name: Optional[str],
    sort_by: str,
    top_brands: Optional[int] = None,
    filters: Optional[dict] = None,
    current_user: Optional[User] = None,
):
    """构造复核队列基础查询（与 list_pending 使用相同过滤）。返回未 count/paginate 的 Query。"""
    if tab not in _BATCH_ALLOWED_STATUSES:
        raise HTTPException(status_code=400, detail="tab 只能为 text_only 或 pending")

    clean_job = (_get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
                 if current_user is not None else db.get(CleanJobRecord, clean_job_id))
    dispatch_batch_id = clean_job.dispatch_batch_id if clean_job else None
    if dispatch_batch_id is not None:
        di_join_cond = (
            (DispatchItem.raw_data_id == MatchResult.raw_data_id) &
            (DispatchItem.batch_id == dispatch_batch_id)
        )
    else:
        di_join_cond = (DispatchItem.raw_data_id == None)  # noqa: E711

    q = (
        db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(DispatchItem, di_join_cond)
        .outerjoin(Category, DispatchItem.category_code == Category.code)
        .filter(MatchResult.clean_job_id == clean_job_id, MatchResult.match_status == tab)
    )

    filters = filters or {}
    fields = field_keywords(_REVIEW_SEARCH_FIELDS, search_by, keyword, filters.get("search_filters"))
    q = _apply_review_keyword_filter(q, fields)
    q = _apply_queue_constraints(q, filters)
    if category_name:
        q = q.filter(Category.code == category_name)
    if top_brands and top_brands > 0:
        q = _apply_top_brands_filter(db, q, clean_job_id, top_brands)

    # DispatchItem is joined only for category filtering. A raw row may have
    # multiple dispatch_items in the same batch, so collapse duplicated matches
    # before count/pagination/batch filter processing.
    q = q.distinct()

    return _order_review_rows(q, sort_by)


def _order_review_rows(q, sort_by):
    # Stable ties keep checked IDs on the same page when sales quantities repeat.
    sort_columns = {
        "sales_amount": RawDataRecord.sales_amount,
        "sales_qty": RawDataRecord.sales_qty,
        "price": RawDataRecord.price,
        "updated_at": MatchResult.updated_at,
        "item_name": RawDataRecord.item_name,
    }
    field, _, direction = sort_by.rpartition("_")
    column = sort_columns.get(field)
    if column is not None and direction in {"asc", "desc"}:
        if field != "item_name":
            q = q.order_by(column.is_(None).asc())
        q = q.order_by(column.desc() if direction == "desc" else column.asc())
    return q.order_by(MatchResult.id.asc())


class ReviewQueuePage(PaginatedResponse):
    total_sales_qty: int


@router.get("/{clean_job_id}/pending", response_model=ReviewQueuePage)
def list_pending(
    clean_job_id: int,
    keyword: Optional[str] = Query(None),
    search_by: str = Query("item_name"),
    search_filters: Optional[str] = None,
    status: str = Query("pending"),
    brand_identified: Optional[int] = Query(None),
    white_label: Optional[int] = Query(None, description="只看白牌归类候选（1=是）"),
    category_name: Optional[str] = Query(None),
    sort_by: str = Query("default"),
    top_brands: Optional[int] = Query(None, ge=1, le=500, description="仅展示当前任务内销量前 N 品牌"),
    price_min: Optional[float] = Query(None, ge=0, description="价格下限（元）"),
    price_max: Optional[float] = Query(None, ge=0, description="价格上限（元）"),
    sales_min: Optional[int] = Query(None, ge=0, description="销量下限"),
    sales_max: Optional[int] = Query(None, ge=0, description="销量上限"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """分页查询复核队列条目。"""
    allowed_statuses = {"pending", "text_only", "disputed", "matched", "url_matched", "confirmed", "ai_confirmed", "excluded", "ignored", "invalid_model", "checks", *STAGED_STATUSES}
    if status not in allowed_statuses:
        status = "pending"

    # 获取 clean_job 的 dispatch_batch_id，用于关联 dispatch_items 取类目
    clean_job = _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
    dispatch_batch_id = clean_job.dispatch_batch_id

    # 构建 dispatch_items join 条件（仅在有 dispatch_batch_id 时关联）
    if dispatch_batch_id is not None:
        di_join_cond = (
            (DispatchItem.raw_data_id == MatchResult.raw_data_id) &
            (DispatchItem.batch_id == dispatch_batch_id)
        )
    else:
        di_join_cond = (DispatchItem.raw_data_id == None)  # noqa: E711 — 无派发批次时不关联

    q = (
        db.query(
            MatchResult, RawDataRecord, ModelRecord,
            # Multiple dispatch categories must not split a single checkbox into several rows.
            func.coalesce(
                func.min(case((Category.code == clean_job.dispatch_category_code, Category.name))),
                func.min(Category.name),
            ).label("category_name"),
            func.count(MatchResultAttr.id.distinct()).label("attr_count"),
        )
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(DispatchItem, di_join_cond)
        .outerjoin(Category, DispatchItem.category_code == Category.code)
        .outerjoin(MatchResultAttr, MatchResultAttr.match_result_id == MatchResult.id)
        .filter(MatchResult.clean_job_id == clean_job_id)
        .group_by(MatchResult.id, RawDataRecord.id, ModelRecord.id)
    )
    if status == "matched":
        q = q.filter(MatchResult.match_status.in_(["matched", "url_matched"]))
    elif status == "checks":
        q = q.filter(checks.check_filter(db, clean_job))
    elif status == "invalid_model":
        q = q.filter(MatchResult.match_status.in_(REVIEWABLE_MATCH_STATUSES))
        q = q.filter(or_(MatchResult.model_id.is_(None), ModelRecord.id.is_(None)))
    else:
        q = q.filter(MatchResult.match_status == status)

    fields = field_keywords(_REVIEW_SEARCH_FIELDS, search_by, keyword, search_filters)
    q = _apply_review_keyword_filter(q, fields, group_brand=True)
    if brand_identified is not None:
        q = q.filter(MatchResult.brand_identified == brand_identified)
    q = _apply_queue_constraints(q, dict(white_label=white_label, price_min=price_min, price_max=price_max,
                                         sales_min=sales_min, sales_max=sales_max))
    if category_name:
        q = q.filter(Category.code == category_name)
    if top_brands and top_brands > 0:
        q = _apply_top_brands_filter(db, q, clean_job_id, top_brands)

    # Aggregate the same grouped records before ordering or paging. Equal quantities
    # on different matches must each count, even with multiple joined attributes.
    queue = q.with_entities(MatchResult.id, RawDataRecord.sales_qty).subquery()
    total, total_sales_qty = db.query(
        func.count(), func.coalesce(func.sum(queue.c.sales_qty), 0),
    ).select_from(queue).one()

    q = _order_review_rows(q, sort_by)

    rows = q.offset((page - 1) * page_size).limit(page_size).all()

    # 批量查询候选
    mr_ids = [mr.id for mr, *_ in rows]
    candidates_by_mr: dict[int, list] = {}
    if mr_ids:
        cand_rows = (
            db.query(MatchResultCandidate, ModelRecord)
            .outerjoin(ModelRecord, MatchResultCandidate.model_id == ModelRecord.id)
            .filter(MatchResultCandidate.match_result_id.in_(mr_ids))
            .order_by(MatchResultCandidate.match_result_id, MatchResultCandidate.rank)
            .all()
        )
        for cand, model in cand_rows:
            candidates_by_mr.setdefault(cand.match_result_id, []).append(
                MatchCandidateOut(
                    model_id=cand.model_id,
                    model_code=model.model_code if model else None,
                    model_name=model.model_name if model else None,
                    brand_code=model.brand_code if model else None,
                    series=model.series if model else None,
                    match_source=cand.match_source,
                    score=cand.score,
                    rank=cand.rank,
                )
            )

    rates = build_rate_map(db)
    items = []
    for mr, rd, model, category, attr_count in rows:

        items.append(MatchResultOut(
            id=mr.id,
            clean_job_id=mr.clean_job_id,
            raw_data_id=mr.raw_data_id,
            model_id=mr.model_id,
            match_status=mr.match_status,
            matched_by=mr.matched_by,
            match_source=mr.match_source,
            brand_identified=mr.brand_identified,
            price_flag=mr.price_flag,
            price_ref=float(mr.price_ref) if mr.price_ref is not None else None,
            sales_coefficient=float(mr.sales_coefficient) if mr.sales_coefficient is not None else None,
            dispute_reason=mr.dispute_reason,
            review_note=mr.review_note,
            reviewed_at=mr.reviewed_at,
            item_name=rd.item_name,
            item_url=rd.item_url,
            brand_raw=rd.brand_raw,
            model_code=model.model_code if model else None,
            brand_code=model.brand_code if model else None,
            attr_count=attr_count,
            candidates=candidates_by_mr.get(mr.id, []),
            sales_qty=rd.sales_qty,
            category_name=category,
            country_code=rd.country_code,
            **currency_amounts(rd, rates, mr.adjusted_price),
            price_raw=rd.price_raw,
        ))

    return ReviewQueuePage(
        total=total, total_sales_qty=total_sales_qty, page=page, page_size=page_size, items=items,
    )


@router.get("/items/{match_id}/same-title-preview")
def preview_same_title_matches(match_id: int, db: Session = Depends(get_db)):
    _current_mr, rows = _same_title_rows(db, match_id)
    status_counts = Counter(mr.match_status for mr, _rd, _model in rows)
    actionable_count = sum(1 for mr, _rd, _model in rows if mr.match_status in SAME_TITLE_ACTIONABLE_STATUSES)
    return {
        "total": len(rows),
        "actionable_count": actionable_count,
        "status_counts": dict(sorted(status_counts.items())),
        "items": [
            _same_title_item_payload(mr, rd, model)
            for mr, rd, model in rows[:20]
        ],
    }


@router.post("/items/{match_id}/same-title-confirm")
def confirm_same_title_matches(match_id: int, payload: dict, db: Session = Depends(get_db),
                               current_user: User = Depends(get_current_user)):
    _get_visible_match_result_or_404(db, current_user, match_id)
    model_id = payload.get("model_id")
    if model_id is None:
        raise HTTPException(status_code=400, detail="model_id 不能为空")
    model = db.query(ModelRecord).filter(ModelRecord.id == int(model_id)).first()
    if not model:
        raise HTTPException(status_code=404, detail="型号不存在")

    include_statuses = _allowed_same_title_statuses(payload)
    _current_mr, rows = _same_title_rows(db, match_id, include_statuses)
    now = datetime.utcnow()
    affected_ids: list[int] = []
    url_mapping_count = 0

    for mr, rd, _old_model in rows:
        if mr.match_status not in include_statuses:
            continue
        _snapshot_prev_state(mr)
        mapping_changed = confirm_single_review(db, mr, model)
        affected_ids.append(mr.id)
        if mapping_changed:
            url_mapping_count += 1

    attr_result = _run_post_confirm_hooks(db, affected_ids)
    touch_clean_job(db, _current_mr.clean_job_id)
    db.commit()
    return {
        "affected_count": len(affected_ids),
        "model_pending": sum(mr.match_status == "model_pending" for mr, _, _ in rows),
        "url_mapping_count": url_mapping_count,
        "attr_result": attr_result,
    }


@router.post("/items/{match_id}/same-title-exclude")
def exclude_same_title_matches(match_id: int, payload: dict, db: Session = Depends(get_db)):
    include_statuses = _allowed_same_title_statuses(payload)
    reason = (payload.get("reason") or "").strip() or None
    _current_mr, rows = _same_title_rows(db, match_id, include_statuses)
    category_code = _clean_job_category_code(db, _current_mr.clean_job_id)
    now = datetime.utcnow()
    affected_ids: list[int] = []

    for mr, rd, _model in rows:
        if mr.match_status not in include_statuses:
            continue
        mr.match_status = "excluded"
        mr.model_id = None
        mr.matched_by = "manual"
        mr.match_source = "manual"
        mr.dispute_reason = None
        mr.review_note = reason
        mr.reviewed_at = now
        upsert_exclusion_for_raw(db, rd, category_code, reason=reason, source="same_title")
        affected_ids.append(mr.id)

    touch_clean_job(db, _current_mr.clean_job_id)
    db.commit()
    return {"affected_count": len(affected_ids)}


@router.get("/items/{match_id}/review-detail")
def get_match_review_detail(match_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _get_visible_match_result_or_404(db, current_user, match_id)
    row = (
        db.query(MatchResult, RawDataRecord, ModelRecord, Category)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(Category, ModelRecord.category_code == Category.code)
        .filter(MatchResult.id == match_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="匹配记录不存在")

    mr, rd, model, cat = row
    candidate_rows = (
        db.query(MatchResultCandidate, ModelRecord)
        .outerjoin(ModelRecord, MatchResultCandidate.model_id == ModelRecord.id)
        .filter(MatchResultCandidate.match_result_id == match_id)
        .order_by(MatchResultCandidate.rank)
        .all()
    )
    mapping = None
    if rd.platform and rd.item_id:
        mapping = mapping_for_business_month(db, rd.platform, rd.item_id, rd.month)

    cleaned = (
        db.query(CleanedDataRecord)
        .filter(
            CleanedDataRecord.clean_job_id == mr.clean_job_id,
            CleanedDataRecord.raw_data_id == mr.raw_data_id,
        )
        .first()
    )

    # 实时读取品牌写法库映射，按 brand_raw 即时归一化（不依赖清洗时快照）
    brand_alias_map = _load_brand_alias_map(db)
    live_brand_std = brand_alias_map.get(rd.brand_raw.upper()) if rd.brand_raw else None

    # 「只清洗品牌」人工设置的品牌：仅对待处理行生效，覆盖型号品牌
    manual_brand = (
        manual_brand_std(cleaned, rd, brand_alias_map)
        if mr.match_status in ("pending", "text_only", "disputed")
        else None
    )

    category_code = model.category_code if model and model.category_code else None
    if not category_code:
        clean_job = db.query(CleanJobRecord).filter(CleanJobRecord.id == mr.clean_job_id).first()
        category_code = (clean_job.category_code or clean_job.dispatch_category_code) if clean_job else None

    metadata_specs = []
    if category_code:
        metadata_specs = [
            {
                "id": spec.id,
                "spec_name": spec.spec_name,
                "spec_type": spec.spec_type,
                "spec_values": spec.spec_values,
                "required": bool(spec.required),
                "decimal_places": spec.decimal_places,
                "single_select": bool(spec.single_select),
            }
            for spec in db.query(MetadataSpec)
            .filter(MetadataSpec.category_code == category_code)
            .order_by(MetadataSpec.category_code, MetadataSpec.sort_order, MetadataSpec.spec_name, MetadataSpec.id)
            .all()
        ]

    model_specs = []
    if model:
        model_specs = [
            {"id": spec.id, "spec_name": spec.spec_name, "spec_value": spec.spec_value}
            for spec in db.query(ModelSpec).filter(ModelSpec.model_id == model.id).order_by(ModelSpec.id).all()
        ]

    by_name = {s["spec_name"]: s for s in model_specs}
    if model:
        for index, (name, value) in enumerate((mr.task_specs or {}).items(), 1):
            by_name.setdefault(name, {"id": -index, "spec_name": name})["spec_value"] = value
    effective = checks.current_specs(category_code, {name: spec["spec_value"] for name, spec in by_name.items()})
    check_errors = checks.errors_for(checks.active_rules(db, category_code), effective) if (
        model and mr.match_status in checks.CHECKABLE and category_code == _clean_job_category_code(db, mr.clean_job_id)
    ) else []
    state = model_spec_states(db, [model])[model.id] if model else {}
    if model and mr.task_specs:
        missing = [name for name, d in checks.definitions(db, category_code).items()
                   if d.required and not valid_spec_value(d, effective.get(name))]
        state.update(attributes_complete=not missing, missing_required_specs=missing)

    match_attrs = [
        {"id": attr.id, "attr_name": attr.attr_name, "attr_value": attr.attr_value, "rule_id": attr.rule_id}
        for attr in db.query(MatchResultAttr)
        .filter(MatchResultAttr.match_result_id == match_id)
        .order_by(MatchResultAttr.id)
        .all()
    ]

    if not cat and category_code:
        cat = db.query(Category).filter(Category.code == category_code).first()

    custom_fields = get_review_fields(db, mr, category_code, rd.item_name)

    rates = build_rate_map(db)


    return {
        "id": mr.id,
        "clean_job_id": mr.clean_job_id,
        "raw_data_id": mr.raw_data_id,
        "model_id": mr.model_id,
        "model_code": model.model_code if model else None,
        "brand_code": model.brand_code if model else None,
        "manual_brand_code": manual_brand,
        "series": model.series if model else None,
        "category_code": category_code,
        "category_name": cat.name if cat else None,
        "metadata_specs": metadata_specs,
        "model_specs": list(by_name.values()),
        "task_specs": mr.task_specs if model else None,
        "check_errors": check_errors,
        "month": rd.month,
        **state,
        "match_attrs": match_attrs,
        "custom_fields": custom_fields,
        "match_status": mr.match_status,
        "matched_by": mr.matched_by,
        "match_source": mr.match_source,
        "brand_identified": mr.brand_identified,
        "price_flag": mr.price_flag,
        "price_ref": float(mr.price_ref) if mr.price_ref is not None else None,
        "sales_coefficient": float(mr.sales_coefficient) if mr.sales_coefficient is not None else None,
        "dispute_reason": mr.dispute_reason,
        "review_note": mr.review_note,
        "reviewed_at": format_beijing_datetime(mr.reviewed_at),
        "revertible": _is_revertible(mr),
        "item_name": rd.item_name,
        "item_url": rd.item_url,
        "item_image": rd.item_image,
        "platform": rd.platform,
        "item_id": rd.item_id,
        "brand_raw": rd.brand_raw,
        "brand_std": (cleaned.brand_std if cleaned else None) or live_brand_std or rd.brand_std,
        "shop_name": rd.shop_name,
        "country_code": rd.country_code,
        **currency_amounts(rd, rates, mr.adjusted_price),
        "ref_price": float(rd.ref_price) if rd.ref_price is not None else None,
        "price": float(rd.price) if rd.price is not None else None,
        "price_raw": rd.price_raw,
        "sales_qty": rd.sales_qty,
        "sales_amount": float(rd.sales_amount) if rd.sales_amount is not None else None,
        "rates": rates,
        "url_mapping": {
            "id": mapping.id,
            "model_id": mapping.model_id,
            "brand_code": mapping.brand_code,
            "source": mapping.source,
            "data_year": mapping.data_year,
            "data_month": mapping.data_month,
        } if mapping else None,
        "candidates": [
            {
                "model_id": cand.model_id,
                "model_code": candidate_model.model_code if candidate_model else None,
                "brand_code": candidate_model.brand_code if candidate_model else None,
                "model_name": candidate_model.model_name if candidate_model else None,
                "series": candidate_model.series if candidate_model else None,
                "match_source": cand.match_source,
                "score": cand.score,
                "rank": cand.rank,
            }
            for cand, candidate_model in candidate_rows
        ],
    }


@router.patch("/items/{match_id}/custom-fields/{field_key}")
def update_match_custom_field(
    match_id: int,
    field_key: str,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """设置/清除单条匹配结果的人工扩展字段值（如「智能」= 是/否）。"""
    mr = db.query(MatchResult).filter(MatchResult.id == match_id).first()
    if not mr:
        raise HTTPException(status_code=404, detail="匹配记录不存在")
    _get_visible_match_clean_job_or_404(db, current_user, mr.clean_job_id)
    raw = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
    category_code = get_match_category_code(db, mr)
    try:
        set_manual_value(
            db,
            mr,
            category_code,
            field_key,
            payload.get("value"),
            commit=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {
        "id": mr.id,
        "custom_fields": get_review_fields(
            db, mr, category_code, raw.item_name if raw else None
        ),
    }


@router.get("/{clean_job_id}/missing-attrs", response_model=PaginatedResponse)
def list_missing_attrs(
    clean_job_id: int,
    category_name: Optional[str] = Query(None),
    sort_by: str = Query("default"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """
    列出已匹配/已确认但无属性标注的条目。
    match_status IN (matched, confirmed, url_matched) 且 match_result_attrs 为空。
    """
    subq = (
        db.query(MatchResultAttr.match_result_id)
        .filter(MatchResultAttr.match_result_id == MatchResult.id)
        .correlate(MatchResult)
        .exists()
    )
    q = (
        db.query(MatchResult, RawDataRecord, ModelRecord, Category)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(Category, ModelRecord.category_code == Category.code)
        .filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.match_status.in_(["matched", "confirmed", "url_matched", "ai_confirmed"]),
            MatchResult.is_disabled == 0,
            ~subq,
        )
    )
    if category_name:
        q = q.filter(Category.code == category_name)

    if sort_by in {"sales_amount_desc", "sales_amount_asc"}:
        # Original product amount; missing amounts always last, IDs stabilize pages.
        amount = RawDataRecord.sales_amount
        q = q.order_by(amount.is_(None).asc(),
                       amount.desc() if sort_by == "sales_amount_desc" else amount.asc(),
                       MatchResult.id.asc())
    elif sort_by == "sales_qty_desc":
        # MySQL 旧版不支持 NULLS LAST 语法，用 ISNULL() 模拟（NULL 排末尾）
        q = q.order_by(func.isnull(RawDataRecord.sales_qty).asc(), RawDataRecord.sales_qty.desc())
    elif sort_by == "sales_qty_asc":
        q = q.order_by(func.isnull(RawDataRecord.sales_qty).asc(), RawDataRecord.sales_qty.asc())
    elif sort_by == "updated_at_desc":
        q = q.order_by(func.isnull(MatchResult.updated_at).asc(), MatchResult.updated_at.desc())
    elif sort_by == "updated_at_asc":
        q = q.order_by(func.isnull(MatchResult.updated_at).asc(), MatchResult.updated_at.asc())
    elif sort_by == "price_desc":
        q = q.order_by(func.isnull(RawDataRecord.price).asc(), RawDataRecord.price.desc())
    elif sort_by == "price_asc":
        q = q.order_by(func.isnull(RawDataRecord.price).asc(), RawDataRecord.price.asc())

    total = q.count()
    rows = q.offset((page - 1) * page_size).limit(page_size).all()

    items = []
    for mr, rd, model, cat in rows:
        items.append({
            "id": mr.id,
            "raw_data_id": mr.raw_data_id,
            "match_status": mr.match_status,
            "item_name": rd.item_name,
            "brand_raw": rd.brand_raw,
            "model_code": model.model_code if model else None,
            "brand_code": model.brand_code if model else None,
            "sales_qty": rd.sales_qty,
            "category_name": cat.name if cat else None,
        })
    return PaginatedResponse(total=total, page=page, page_size=page_size, items=items)


@router.post("/{clean_job_id}/invalid-model/reassign")
def reassign_invalid_model(
    clean_job_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    将本任务内「型号失效」记录批量重新指定到同一型号。

    型号失效 = match_status IN (matched, url_matched, confirmed) 且 model_id 为空
    或指向已删除的型号（删除型号产生的悬空引用）。
    payload: { "model_id": 123 }
    """
    model_id = (payload or {}).get("model_id")
    if not model_id:
        raise HTTPException(status_code=400, detail="model_id 不能为空")
    model = db.query(ModelRecord).filter(ModelRecord.id == int(model_id)).first()
    if not model:
        raise HTTPException(status_code=404, detail="型号不存在")

    _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)

    model_exists = (
        db.query(ModelRecord.id)
        .filter(ModelRecord.id == MatchResult.model_id)
        .correlate(MatchResult)
        .exists()
    )
    targets = (
        db.query(MatchResult)
        .filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.match_status.in_(REVIEWABLE_MATCH_STATUSES),
            or_(MatchResult.model_id.is_(None), ~model_exists),
        )
        .all()
    )

    success = 0
    failures: list[dict] = []
    ok_ids: list[int] = []
    for mr in targets:
        rd = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
        item_name = rd.item_name if rd else None
        try:
            _snapshot_prev_state(mr)
            confirm_single_review(db, mr, model)
            db.commit()
            success += 1
            ok_ids.append(mr.id)
        except Exception:
            logger.exception("invalid-model reassign failed for mr_id=%s", mr.id)
            db.rollback()
            failures.append({"id": mr.id, "item_name": item_name, "reason": "系统错误"})

    if ok_ids:
        try:
            from app.services.attribute_matcher import run_attribute_matching
            run_attribute_matching(db, ok_ids)
        except Exception:
            logger.exception("post-reassign attribute matching failed for ids=%s", ok_ids)
            db.rollback()
        try:
            audit_price(db, ok_ids)
        except Exception:
            logger.exception("post-reassign price audit failed for ids=%s", ok_ids)
            db.rollback()

    touch_clean_job(db, clean_job_id)
    db.commit()
    return {"success": success, "failed": len(failures), "failures": failures}


@router.put("/confirm/{match_id}", response_model=MatchResultOut)
def confirm_match(
    match_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    人工确认、排除或忽略匹配结果。
    payload: { "model_id": 123 }  → 指定型号，status=confirmed
    payload: { "excluded": true } → 标记排除，status=excluded
    payload: { "ignored": true } → 仅忽略本任务，status=ignored；不会写入排除沉淀库
    payload: { "disputed": true, "reason": "..." } → 暂存争议，保留型号和属性
    """
    mr = _get_visible_match_result_or_404(db, current_user, match_id)
    raw = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
    category_code = _clean_job_category_code(db, mr.clean_job_id)

    if payload.get("disputed"):
        dispute_reason = payload.get("reason")
        if dispute_reason is not None and not isinstance(dispute_reason, str):
            raise HTTPException(status_code=400, detail="争议原因须为文字")
        if len((dispute_reason or "").strip()) > 500:
            raise HTTPException(status_code=400, detail="争议原因不能超过500字")
    reason = (payload.get("reason") or "").strip() or None

    if payload.get("ignored"):
        if mr.match_status in {"excluded", "ignored"}:
            raise HTTPException(status_code=400, detail="当前状态不能标记为已忽略")
        _snapshot_prev_state(mr)
        mr.match_status = "ignored"
        mr.model_id = None
        mr.matched_by = "manual"
        mr.match_source = "manual"
        mr.dispute_reason = None
        mr.review_note = reason
        mr.reviewed_at = datetime.utcnow()
    elif payload.get("excluded"):
        _snapshot_prev_state(mr)
        mr.match_status = "excluded"
        mr.model_id = None
        mr.matched_by = "manual"
        mr.dispute_reason = None
        mr.review_note = reason
        mr.reviewed_at = datetime.utcnow()
        upsert_exclusion_for_raw(db, raw, category_code, reason=reason, source="manual")
    elif payload.get("disputed"):
        _snapshot_prev_state(mr)
        mr.match_status = "disputed"
        mr.matched_by = "manual"
        mr.dispute_reason = reason
        mr.review_note = reason
        mr.reviewed_at = datetime.utcnow()
    elif payload.get("model_id") is not None:
        model_id = int(payload["model_id"])
        m = db.query(ModelRecord).filter(ModelRecord.id == model_id).first()
        if not m:
            raise HTTPException(status_code=404, detail="型号不存在")
        _snapshot_prev_state(mr)
        confirm_single_review(db, mr, m)
        remove_exclusion_for_raw(db, raw, category_code)
    else:
        raise HTTPException(status_code=400, detail="需提供 model_id、excluded=true、ignored=true 或 disputed=true")

    db.commit()

    # 型号确认后触发属性匹配和量价审核
    if mr.match_status in ("confirmed", "matched") and mr.model_id:
        from app.services.attribute_matcher import run_attribute_matching
        run_attribute_matching(db, [mr.id])
        try:
            audit_price(db, [mr.id])
        except Exception:
            logger.exception("Price audit failed after confirming match_id=%s", mr.id)
            db.rollback()

    db.refresh(mr)

    touch_clean_job(db, mr.clean_job_id)
    db.commit()

    rd = raw
    model_info = db.query(ModelRecord).filter(ModelRecord.id == mr.model_id).first() if mr.model_id else None

    return MatchResultOut(
        id=mr.id,
        clean_job_id=mr.clean_job_id,
        raw_data_id=mr.raw_data_id,
        model_id=mr.model_id,
        match_status=mr.match_status,
        matched_by=mr.matched_by,
        match_source=mr.match_source,
        price_flag=mr.price_flag,
        price_ref=mr.price_ref,
        sales_coefficient=mr.sales_coefficient,
        dispute_reason=mr.dispute_reason,
        review_note=mr.review_note,
        reviewed_at=mr.reviewed_at,
        item_name=rd.item_name if rd else None,
        item_url=rd.item_url if rd else None,
        brand_raw=rd.brand_raw if rd else None,
        model_code=model_info.model_code if model_info else None,
        brand_code=model_info.brand_code if model_info else None,
        sales_qty=rd.sales_qty if rd else None,
        revertible=_is_revertible(mr),
    )


# ── 批量确认：一键接受系统候选 ──────────────────────────────────────────

_BATCH_ALLOWED_STATUSES = {"text_only", "pending"}
_BATCH_IDS_LIMIT = 200
_BATCH_FILTER_LIMIT = 500
_INVALID_MODEL_CODES = {None, "", "-", "--"}

# Ignoring is deliberately separate from ``excluded``.  It is a one-task
# action and therefore never writes item_exclusions or changes another task.
_BATCH_IGNORE_ALLOWED_STATUSES = {
    "pending", "text_only", "disputed", "matched", "url_matched", "confirmed", "ai_confirmed", *STAGED_STATUSES,
}
_BATCH_IGNORE_MAX_IDS = 500

# 一键排除会把行写入排除沉淀库（item_exclusions），与单条「排除」一致。
# 已排除 / 已忽略的行不再参与，避免重复覆盖人工状态。
_BATCH_EXCLUDE_ALLOWED_STATUSES = {
    "pending", "text_only", "disputed", "matched", "url_matched", "confirmed", "ai_confirmed",
}


def _pick_top_candidate(db: Session, mr: MatchResult) -> Optional[ModelRecord]:
    """取该 mr 的首个候选型号（rank 最小），无候选返回 None。"""
    cand = (
        db.query(MatchResultCandidate)
        .filter(MatchResultCandidate.match_result_id == mr.id)
        .order_by(MatchResultCandidate.rank.asc(), MatchResultCandidate.id.asc())
        .first()
    )
    if not cand or not cand.model_id:
        return None
    return db.query(ModelRecord).filter(ModelRecord.id == cand.model_id).first()


def _fetch_top_candidates_bulk(
    db: Session, mr_ids: list[int]
) -> dict[int, ModelRecord]:
    """批量取多条 mr 的首个候选型号，返回 {mr_id: ModelRecord}。

    策略（O(1) queries，避免 N+1）：
      1. 子查询：按 match_result_id 分组取 min(rank)
      2. 关联 MatchResultCandidate 拿到 min(rank) 上的候选行；同 rank 多条时在 Python 里
         按 id 升序取第一条（与 `_pick_top_candidate` 的 order_by 一致）
      3. 一次性 IN 查询把候选对应的 ModelRecord 拉回来
    NULL model_id 语义与 `_pick_top_candidate` 保持一致：先按 (rank, id) 选出
    Top-1，再判 model_id 是否为空——同 rank 若 min-id 那条 model_id 为 NULL，
    则该 mr 视为无有效首候选（不后退到 rank 相同但 id 更大的其他候选）。
    """
    if not mr_ids:
        return {}
    min_rank_sq = (
        db.query(
            MatchResultCandidate.match_result_id.label("mr_id"),
            func.min(MatchResultCandidate.rank).label("min_rank"),
        )
        .filter(MatchResultCandidate.match_result_id.in_(mr_ids))
        .group_by(MatchResultCandidate.match_result_id)
        .subquery()
    )
    cands = (
        db.query(MatchResultCandidate)
        .join(
            min_rank_sq,
            (MatchResultCandidate.match_result_id == min_rank_sq.c.mr_id)
            & (MatchResultCandidate.rank == min_rank_sq.c.min_rank),
        )
        .all()
    )
    best: dict[int, MatchResultCandidate] = {}
    for c in cands:
        cur = best.get(c.match_result_id)
        if cur is None or c.id < cur.id:
            best[c.match_result_id] = c
    # 与 `_pick_top_candidate` 对齐：min-id 候选若 model_id 为 NULL 视为无首候选
    best = {mr_id: c for mr_id, c in best.items() if c.model_id is not None}
    model_ids = list({c.model_id for c in best.values()})
    if not model_ids:
        return {}
    models = db.query(ModelRecord).filter(ModelRecord.id.in_(model_ids)).all()
    by_model = {m.id: m for m in models}
    return {
        mr_id: by_model[c.model_id]
        for mr_id, c in best.items()
        if c.model_id in by_model
    }


def _candidate_is_valid(mr: MatchResult, model: Optional[ModelRecord]) -> bool:
    if not model:
        return False
    if getattr(mr, "brand_identified", 1) == 0:
        return False
    if model.brand_code in _INVALID_MODEL_CODES:
        return False
    if model.model_code in _INVALID_MODEL_CODES:
        return False
    return True


def _run_batch_confirm(
    db: Session, clean_job_id: int, targets: list[MatchResult], selected_model: ModelRecord
) -> dict:
    """按用户所选型号覆盖链接映射，失败批次拆分隔离并逐条反馈。"""
    from app.services.batch_review_confirm import confirm_review_batches
    ok_ids, failures = confirm_review_batches(
        db, clean_job_id, [mr.id for mr in targets], selected_model.id,
    )
    confirmed_ids = [row.id for row in db.query(MatchResult.id).filter(
        MatchResult.id.in_(ok_ids), MatchResult.match_status.in_(["confirmed", "ai_confirmed"]))]

    if ok_ids:
        try:
            from app.services.attribute_matcher import run_attribute_matching
            run_attribute_matching(db, confirmed_ids)
        except Exception:
            logger.exception("post-batch attribute matching failed for ids=%s", ok_ids)
            db.rollback()
        try:
            audit_price(db, confirmed_ids)
        except Exception:
            logger.exception("post-batch price audit failed for ids=%s", ok_ids)
            db.rollback()

    return {
        "success": len(ok_ids),
        "model_pending": len(ok_ids) - len(confirmed_ids),
        "failed": len(failures),
        "failures": failures,
    }


@router.post("/{clean_job_id}/batch-confirm")
def batch_confirm(clean_job_id: int, payload: dict, db: Session = Depends(get_db),
                  current_user: User = Depends(get_current_user)):
    """一键批量确认。支持 ids 模式与 filter 模式。"""
    mode = (payload or {}).get("mode")
    model_id = (payload or {}).get("model_id")
    if not model_id:
        raise HTTPException(status_code=400, detail="model_id 不能为空")
    selected_model = db.query(ModelRecord).filter(ModelRecord.id == model_id).first()
    if not selected_model:
        raise HTTPException(status_code=400, detail="型号不存在")

    if mode == "ids":
        ids = payload.get("ids") or []
        if not isinstance(ids, list) or not ids:
            raise HTTPException(status_code=400, detail="ids 不能为空")
        if len(ids) > _BATCH_IDS_LIMIT:
            raise HTTPException(status_code=400, detail=f"单次最多确认 {_BATCH_IDS_LIMIT} 条")
        targets = (
            db.query(MatchResult)
            .filter(
                MatchResult.clean_job_id == clean_job_id,
                MatchResult.id.in_(ids),
            )
            .all()
        )
        # 保持前端传入顺序（顺便标出请求里但库里查不到的 id）
        by_id = {mr.id: mr for mr in targets}
        ordered = [by_id[i] for i in ids if i in by_id]
        missing = [i for i in ids if i not in by_id]
        result = _run_batch_confirm(db, clean_job_id, ordered, selected_model)
        for i in missing:
            result["failures"].append({"id": i, "item_name": None, "reason": "状态已变更"})
            result["failed"] += 1
        touch_clean_job(db, clean_job_id)
        db.commit()
        return {
            "total": len(ids),
            "matched_total": len(ids),
            "truncated": False,
            **result,
        }
    if mode == "filter":
        f = payload.get("filter") or {}
        q = _build_review_queue_query(
            db, clean_job_id,
            tab=f.get("tab") or "",
            keyword=(f.get("keyword") or None),
            search_by=f.get("search_by") or "item_name",
            category_name=(f.get("category_name") or None),
            sort_by=f.get("sort_by") or "default",
            top_brands=(f.get("top_brands") or None),
            filters=f, current_user=current_user,
        )
        matched_total = q.count()
        truncated = matched_total > _BATCH_FILTER_LIMIT
        rows = q.limit(_BATCH_FILTER_LIMIT).all()
        candidates = [mr for mr, _rd, _model in rows]
        # 目标型号由用户统一选择，filter 模式不再依赖候选型号有效性；
        # 仅跳过未识别品牌，避免把不可确认品牌直接批量落库。
        targets = [mr for mr in candidates if getattr(mr, "brand_identified", 1) != 0]
        result = _run_batch_confirm(db, clean_job_id, targets, selected_model)
        touch_clean_job(db, clean_job_id)
        db.commit()
        return {
            "total": len(targets),
            "matched_total": matched_total,
            "truncated": truncated,
            **result,
        }
    raise HTTPException(status_code=400, detail="mode 必须为 ids 或 filter")


_WHITE_LABEL_BRAND_CODES = {
    "其他", "其他品牌", "无品牌", "未知品牌", "未知", "未识别品牌", "UNKNOWN", "OTHER",
}
_WHITE_LABEL_CLASSIFY_MAX = 500
_WHITE_LABEL_CLASSIFY_STATUSES = {"pending", "text_only", "disputed"}


@router.post("/{clean_job_id}/white-label-classify")
def white_label_classify(
    clean_job_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """把选中的未识别/待确认数据人工批量归为白牌占位型号。

    这是显式人工动作：会绕过「有品牌文字不自动归无品牌」的护栏，
    由操作人确认这些商品确实属于白牌/公模。
    """
    model_id = (payload or {}).get("model_id")
    if not model_id:
        raise HTTPException(status_code=400, detail="model_id 不能为空")
    selected_model = db.query(ModelRecord).filter(ModelRecord.id == model_id).first()
    if not selected_model:
        raise HTTPException(status_code=400, detail="型号不存在")
    if (selected_model.brand_code or "").upper() not in {
        code.upper() for code in _WHITE_LABEL_BRAND_CODES
    }:
        raise HTTPException(status_code=400, detail="只能选择无品牌/其他品牌下的占位型号")

    clean_job = _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
    job_category = clean_job.category_code or clean_job.dispatch_category_code
    if job_category and selected_model.category_code and selected_model.category_code != job_category:
        raise HTTPException(status_code=400, detail="占位型号不属于当前任务品类")

    mode = (payload or {}).get("mode")
    if mode == "ids":
        ids = payload.get("ids") or []
        if not isinstance(ids, list) or not ids:
            raise HTTPException(status_code=400, detail="ids 不能为空")
        if len(ids) > _WHITE_LABEL_CLASSIFY_MAX:
            raise HTTPException(status_code=400, detail=f"单次最多处理 {_WHITE_LABEL_CLASSIFY_MAX} 条")
        targets = (
            db.query(MatchResult)
            .filter(
                MatchResult.clean_job_id == clean_job_id,
                MatchResult.id.in_(ids),
                MatchResult.match_status.in_(list(_WHITE_LABEL_CLASSIFY_STATUSES)),
            )
            .all()
        )
    elif mode == "filter":
        f = payload.get("filter") or {}
        tab = f.get("tab") or "pending"
        if tab == "unidentified_brand":
            tab = "pending"
        q = _build_review_queue_query(
            db,
            clean_job_id,
            tab=tab,
            keyword=f.get("keyword") or None,
            search_by=f.get("search_by") or "item_name",
            category_name=f.get("category_name") or None,
            sort_by=f.get("sort_by") or "default",
            top_brands=f.get("top_brands") or None,
            filters=f, current_user=current_user,
        )
        if (payload.get("filter") or {}).get("tab") == "unidentified_brand":
            q = q.filter(MatchResult.brand_identified == 0)
        targets = [
            mr for mr, *_ in q.limit(_WHITE_LABEL_CLASSIFY_MAX).all()
            if mr.match_status in _WHITE_LABEL_CLASSIFY_STATUSES
        ]
    else:
        raise HTTPException(status_code=400, detail="mode 必须为 ids 或 filter")

    if not targets:
        return {"success": 0, "failed": 0, "failures": []}

    ok_ids: list[int] = []
    failures: list[dict] = []
    for mr in targets:
        try:
            _snapshot_prev_state(mr)
            confirm_single_review(db, mr, selected_model)
            mr.brand_identified = 1
            mr.match_source = "white_label"
            ok_ids.append(mr.id)
        except Exception as exc:  # keep processing the rest
            failures.append({"id": mr.id, "reason": str(exc)})
    db.commit()
    touch_clean_job(db, clean_job_id)
    db.commit()
    return {"success": len(ok_ids), "failed": len(failures), "failures": failures}


@router.get("/{clean_job_id}/batch-confirm/preview")
def batch_confirm_preview(
    clean_job_id: int,
    tab: str = Query(...),
    keyword: Optional[str] = Query(None),
    search_by: str = Query("item_name"),
    search_filters: Optional[str] = None,
    category_name: Optional[str] = Query(None),
    sort_by: str = Query("default"),
    top_brands: Optional[int] = Query(None, ge=1, le=500),
    price_min: Optional[float] = Query(None, ge=0),
    price_max: Optional[float] = Query(None, ge=0),
    sales_min: Optional[int] = Query(None, ge=0),
    sales_max: Optional[int] = Query(None, ge=0),
    white_label: Optional[int] = Query(None, ge=0, le=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _build_review_queue_query(
        db, clean_job_id, tab=tab, keyword=keyword, search_by=search_by,
        category_name=category_name, sort_by=sort_by, top_brands=top_brands,
        current_user=current_user,
        filters=dict(search_filters=search_filters, white_label=white_label,
                     price_min=price_min, price_max=price_max, sales_min=sales_min, sales_max=sales_max),
    )
    rows = q.all()  # preview 不做上限（只统计），若 review 反馈慢再加

    # 用 bulk 查询一次性拿到每条 mr 的首个候选，避免逐条 SELECT 造成 N+1。
    mrs = [mr for mr, _rd, _model in rows]
    top_map = _fetch_top_candidates_bulk(db, [mr.id for mr in mrs])
    dist: Counter = Counter()
    total_valid = 0
    total_invalid = 0
    for mr in mrs:
        cand_model = top_map.get(mr.id)
        if getattr(mr, "brand_identified", 1) == 0:
            total_invalid += 1
            continue
        total_valid += 1
        if cand_model and _candidate_is_valid(mr, cand_model):
            dist[(
                cand_model.brand_code,
                cand_model.model_code,
                cand_model.model_name,
                cand_model.series,
            )] += 1
    top = dist.most_common(20)
    return {
        "total_valid": total_valid,
        "total_invalid": total_invalid,
        "candidate_distribution": [
            {"brand_code": bc, "model_code": mc, "model_name": mn, "series": s, "count": c}
            for (bc, mc, mn, s), c in top
        ],
    }


def _batch_status_filter_query(
    db: Session, clean_job_id: int, filter_payload: dict, statuses: set[str]
):
    """Build a lightweight filtered query shared by batch review actions.

    The review UI normally sends explicit ids.  Filter mode is kept for
    select-all semantics and accepts the same common search fields as the
    review list.
    """
    clean_job = db.query(CleanJobRecord).filter(CleanJobRecord.id == clean_job_id).first()
    dispatch_batch_id = clean_job.dispatch_batch_id if clean_job else None
    if dispatch_batch_id is not None:
        di_join_cond = (
            (DispatchItem.raw_data_id == MatchResult.raw_data_id)
            & (DispatchItem.batch_id == dispatch_batch_id)
        )
    else:
        di_join_cond = (DispatchItem.raw_data_id == None)  # noqa: E711
    q = (
        db.query(MatchResult)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(DispatchItem, di_join_cond)
        .outerjoin(Category, DispatchItem.category_code == Category.code)
        .filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.match_status.in_(list(statuses)),
        )
    )
    fields = field_keywords(_REVIEW_SEARCH_FIELDS, filter_payload.get("search_by") or "item_name",
                            filter_payload.get("keyword"), filter_payload.get("search_filters"))
    q = _apply_review_keyword_filter(q, fields)
    q = _apply_queue_constraints(q, filter_payload)
    if filter_payload.get("category_name"):
        category_name = filter_payload["category_name"]
        if dispatch_batch_id is None:
            # Snapshot tasks without a dispatch batch carry the category on
            # clean_jobs rather than dispatch_items.
            job_category = (clean_job.category_code or clean_job.dispatch_category_code) if clean_job else None
            if category_name != job_category:
                q = q.filter(MatchResult.id == -1)
        else:
            q = q.filter(Category.code == category_name)
    if filter_payload.get("top_brands"):
        try:
            top_brands = int(filter_payload["top_brands"])
        except (TypeError, ValueError):
            top_brands = None
        if top_brands and top_brands > 0:
            q = _apply_top_brands_filter(db, q, clean_job_id, top_brands)
    sort_by = filter_payload.get("sort_by") or "default"
    # MySQL cannot order DISTINCT MatchResult rows by unselected raw data columns.
    filtered_ids = q.with_entities(MatchResult.id).distinct()
    rows = (db.query(MatchResult)
            .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
            .filter(MatchResult.id.in_(filtered_ids)))
    return _order_review_rows(rows, sort_by)


def _batch_ignore_filter_query(db: Session, clean_job_id: int, filter_payload: dict):
    """Build a filtered query for batch task-local ignores."""
    requested = filter_payload.get("status") or filter_payload.get("tab")
    if requested in (None, "", "all"):
        statuses = _BATCH_IGNORE_ALLOWED_STATUSES
    elif requested == "matched":
        statuses = {"matched", "url_matched"}
    elif requested in _BATCH_IGNORE_ALLOWED_STATUSES:
        statuses = {requested}
    else:
        raise HTTPException(status_code=400, detail="不支持批量忽略的状态")
    return _batch_status_filter_query(db, clean_job_id, filter_payload, statuses)


def _batch_restore_filter_query(db: Session, clean_job_id: int, filter_payload: dict):
    """Build a filtered query for batch restoring task-local ignored rows."""
    return _batch_status_filter_query(db, clean_job_id, filter_payload, {"ignored"})


def _batch_exclude_filter_query(db: Session, clean_job_id: int, filter_payload: dict):
    """Build a filtered query for batch exclusions."""
    requested = filter_payload.get("status") or filter_payload.get("tab")
    if requested in (None, "", "all"):
        statuses = _BATCH_EXCLUDE_ALLOWED_STATUSES
    elif requested == "matched":
        statuses = {"matched", "url_matched"}
    elif requested in _BATCH_EXCLUDE_ALLOWED_STATUSES:
        statuses = {requested}
    else:
        raise HTTPException(status_code=400, detail="不支持一键排除的状态")
    return _batch_status_filter_query(db, clean_job_id, filter_payload, statuses)


def _run_batch_ignore(db: Session, targets: list[MatchResult], reason: str | None) -> dict:
    success = 0
    failures: list[dict] = []
    now = datetime.utcnow()
    for mr in targets:
        rd = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
        item_name = rd.item_name if rd else None
        if mr.match_status not in _BATCH_IGNORE_ALLOWED_STATUSES:
            failures.append({"id": mr.id, "item_name": item_name, "reason": "状态已变更"})
            continue
        _snapshot_prev_state(mr)
        mr.match_status = "ignored"
        mr.model_id = None
        mr.matched_by = "manual"
        mr.match_source = "manual"
        mr.dispute_reason = None
        mr.review_note = reason
        mr.reviewed_at = now
        success += 1
    db.commit()
    return {"success": success, "failed": len(failures), "failures": failures}


@router.post("/{clean_job_id}/batch-ignore")
def batch_ignore(
    clean_job_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """将当前任务中的一批数据标为「已忽略」。

    ``ignored`` 只属于当前 clean_job，不写入人工排除沉淀库，也不会
    参与发布或其他任务匹配。支持显式 ``ids`` 和筛选器 ``filter`` 两种模式。
    """
    payload = payload or {}
    _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
    mode = payload.get("mode")
    reason = (payload.get("reason") or "").strip() or None
    if mode == "ids":
        ids = payload.get("ids") or []
        if not isinstance(ids, list) or not ids:
            raise HTTPException(status_code=400, detail="ids 不能为空")
        if len(ids) > _BATCH_IGNORE_MAX_IDS:
            raise HTTPException(status_code=400, detail=f"单次最多忽略 {_BATCH_IGNORE_MAX_IDS} 条")
        rows = db.query(MatchResult).filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.id.in_(ids),
        ).all()
        by_id = {mr.id: mr for mr in rows}
        targets = [by_id[i] for i in ids if i in by_id]
        result = _run_batch_ignore(db, targets, reason)
        for missing in [i for i in ids if i not in by_id]:
            result["failures"].append({"id": missing, "item_name": None, "reason": "状态已变更"})
            result["failed"] += 1
        touch_clean_job(db, clean_job_id)
        db.commit()
        return {
            "total": len(ids), "matched_total": len(ids), "truncated": False,
            "ignored": result["success"], **result,
        }
    if mode == "filter":
        f = payload.get("filter") or {}
        q = _batch_ignore_filter_query(db, clean_job_id, f)
        matched_total = q.count()
        truncated = matched_total > _BATCH_FILTER_LIMIT
        targets = q.limit(_BATCH_FILTER_LIMIT).all()
        result = _run_batch_ignore(db, targets, reason)
        touch_clean_job(db, clean_job_id)
        db.commit()
        return {
            "total": len(targets),
            "matched_total": matched_total,
            "truncated": truncated,
            "ignored": result["success"],
            **result,
        }
    raise HTTPException(status_code=400, detail="mode 必须为 ids 或 filter")


def _run_batch_exclude(
    db: Session, clean_job_id: int, targets: list[MatchResult], reason: str | None
) -> dict:
    success = 0
    failures: list[dict] = []
    now = datetime.utcnow()
    category_code = _clean_job_category_code(db, clean_job_id)
    for mr in targets:
        rd = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
        item_name = rd.item_name if rd else None
        if mr.match_status not in _BATCH_EXCLUDE_ALLOWED_STATUSES:
            failures.append({"id": mr.id, "item_name": item_name, "reason": "状态已变更"})
            continue
        _snapshot_prev_state(mr)
        mr.match_status = "excluded"
        mr.model_id = None
        mr.matched_by = "manual"
        mr.dispute_reason = None
        mr.review_note = reason
        mr.reviewed_at = now
        if rd is not None:
            upsert_exclusion_for_raw(db, rd, category_code, reason=reason, source="manual")
        success += 1
    db.commit()
    return {"success": success, "failed": len(failures), "failures": failures}


@router.post("/{clean_job_id}/batch-exclude")
def batch_exclude(
    clean_job_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """将当前任务中的一批数据标记为「已排除」，并写入排除沉淀库。

    与单条「排除」一致：排除后的数据不会发布，也不会写入 URL 映射库；
    后续同品类任务复核时会自动沿用。支持显式 ``ids`` 和筛选器 ``filter``。
    """
    payload = payload or {}
    _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
    mode = payload.get("mode")
    reason = (payload.get("reason") or "").strip() or None
    if mode == "ids":
        ids = payload.get("ids") or []
        if not isinstance(ids, list) or not ids:
            raise HTTPException(status_code=400, detail="ids 不能为空")
        if len(ids) > _BATCH_IGNORE_MAX_IDS:
            raise HTTPException(status_code=400, detail=f"单次最多排除 {_BATCH_IGNORE_MAX_IDS} 条")
        rows = db.query(MatchResult).filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.id.in_(ids),
        ).all()
        by_id = {mr.id: mr for mr in rows}
        targets = [by_id[i] for i in ids if i in by_id]
        result = _run_batch_exclude(db, clean_job_id, targets, reason)
        for missing in [i for i in ids if i not in by_id]:
            result["failures"].append({"id": missing, "item_name": None, "reason": "状态已变更"})
            result["failed"] += 1
        touch_clean_job(db, clean_job_id)
        db.commit()
        return {
            "total": len(ids), "matched_total": len(ids), "truncated": False,
            "excluded": result["success"], **result,
        }
    if mode == "filter":
        f = payload.get("filter") or {}
        q = _batch_exclude_filter_query(db, clean_job_id, f)
        matched_total = q.count()
        truncated = matched_total > _BATCH_FILTER_LIMIT
        targets = q.limit(_BATCH_FILTER_LIMIT).all()
        result = _run_batch_exclude(db, clean_job_id, targets, reason)
        touch_clean_job(db, clean_job_id)
        db.commit()
        return {
            "total": len(targets),
            "matched_total": matched_total,
            "truncated": truncated,
            "excluded": result["success"],
            **result,
        }
    raise HTTPException(status_code=400, detail="mode 必须为 ids 或 filter")


def _run_batch_restore(db: Session, targets: list[MatchResult]) -> dict:
    success = 0
    failures: list[dict] = []
    for mr in targets:
        rd = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
        item_name = rd.item_name if rd else None
        if mr.match_status != "ignored":
            failures.append({"id": mr.id, "item_name": item_name, "reason": "状态已变更"})
            continue
        _restore_prev_state(mr)
        success += 1
    db.commit()
    return {"success": success, "failed": len(failures), "failures": failures}


@router.post("/{clean_job_id}/batch-restore")
def batch_restore(
    clean_job_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """将「已忽略」队列中的一批数据恢复到忽略前状态。

    只处理当前任务中 ``match_status='ignored'`` 的记录；有 ``prev_*``
    快照时精准回滚，没有快照的老数据兜底回退为 pending。支持显式
    ``ids`` 和筛选器 ``filter`` 两种模式。
    """
    payload = payload or {}
    _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
    mode = payload.get("mode")
    if mode == "ids":
        ids = payload.get("ids") or []
        if not isinstance(ids, list) or not ids:
            raise HTTPException(status_code=400, detail="ids 不能为空")
        if len(ids) > _BATCH_IGNORE_MAX_IDS:
            raise HTTPException(status_code=400, detail=f"单次最多恢复 {_BATCH_IGNORE_MAX_IDS} 条")
        rows = db.query(MatchResult).filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.id.in_(ids),
        ).all()
        by_id = {mr.id: mr for mr in rows}
        targets = [by_id[i] for i in ids if i in by_id]
        result = _run_batch_restore(db, targets)
        for missing in [i for i in ids if i not in by_id]:
            result["failures"].append({"id": missing, "item_name": None, "reason": "状态已变更"})
            result["failed"] += 1
        touch_clean_job(db, clean_job_id)
        db.commit()
        return {
            "total": len(ids), "matched_total": len(ids), "truncated": False,
            "restored": result["success"], **result,
        }
    if mode == "filter":
        f = payload.get("filter") or {}
        q = _batch_restore_filter_query(db, clean_job_id, f)
        matched_total = q.count()
        truncated = matched_total > _BATCH_FILTER_LIMIT
        targets = q.limit(_BATCH_FILTER_LIMIT).all()
        result = _run_batch_restore(db, targets)
        touch_clean_job(db, clean_job_id)
        db.commit()
        return {
            "total": len(targets),
            "matched_total": matched_total,
            "truncated": truncated,
            "restored": result["success"],
            **result,
        }
    raise HTTPException(status_code=400, detail="mode 必须为 ids 或 filter")


# ── 单条撤销：回到操作前的原状态 ─────────────────────────────────────────

@router.post("/items/{match_id}/revert", response_model=MatchResultOut)
def revert_match(match_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """撤销最近一次人工操作，把该条记录还原到操作前的 status/model_id/review 字段。

    只有 status 为 confirmed/excluded/disputed 且有 prev_* 快照的记录支持撤销；
    执行成功后 prev_* 快照会清空（暂不支持多级撤销）。
    """
    mr = _get_visible_match_result_or_404(db, current_user, match_id)
    if mr.match_status not in MANUAL_TERMINAL_STATUSES:
        raise HTTPException(status_code=400, detail="当前记录没有可撤销的历史操作")

    # 撤销一条「已排除」记录时，同步从排除沉淀库删除，避免后续任务继续自动沿用。
    if mr.match_status == "excluded":
        raw = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
        remove_exclusion_for_raw(db, raw, _clean_job_category_code(db, mr.clean_job_id))

    # 已确认的记录如果之前把 URL 映射写成新型号，撤销时不动 URL 映射库——
    # 避免误伤后来同链接的匹配；如需一并回滚需要单独在页面上处理。
    was_model_confirmation = mr.matched_by == "llm" or mr.match_source == "task_edit" or mr.prev_task_specs is not None
    _restore_prev_state(mr)
    if was_model_confirmation:
        db.query(MatchResultAttr).filter_by(match_result_id=mr.id).delete(synchronize_session=False)
        mr.price_ref = mr.price_flag = None
        if mr.model_id:
            from app.services.attribute_matcher import run_attribute_matching
            run_attribute_matching(db, [mr.id], commit=False)
            audit_price(db, [mr.id], commit=False)

    # 撤销后如果又回到有 model_id 的 matched/confirmed，可以重新跑属性匹配；
    # 但为了避免撤销引起额外副作用，这里保持简单：不重跑属性/价格审核。
    touch_clean_job(db, mr.clean_job_id)
    db.commit()
    db.refresh(mr)

    rd = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
    model_info = db.query(ModelRecord).filter(ModelRecord.id == mr.model_id).first() if mr.model_id else None
    return MatchResultOut(
        id=mr.id,
        clean_job_id=mr.clean_job_id,
        raw_data_id=mr.raw_data_id,
        model_id=mr.model_id,
        match_status=mr.match_status,
        matched_by=mr.matched_by,
        match_source=mr.match_source,
        price_flag=mr.price_flag,
        price_ref=float(mr.price_ref) if mr.price_ref is not None else None,
        price=float(rd.price) if rd and rd.price is not None else None,
        price_raw=getattr(rd, "price_raw", None),
        adjusted_price=float(mr.adjusted_price) if mr.adjusted_price is not None else None,
        sales_coefficient=float(mr.sales_coefficient) if mr.sales_coefficient is not None else None,
        dispute_reason=mr.dispute_reason,
        review_note=mr.review_note,
        reviewed_at=mr.reviewed_at,
        item_name=rd.item_name if rd else None,
        item_url=rd.item_url if rd else None,
        brand_raw=rd.brand_raw if rd else None,
        model_code=model_info.model_code if model_info else None,
        brand_code=model_info.brand_code if model_info else None,
        sales_qty=rd.sales_qty if rd else None,
        revertible=False,
    )


# ── 禁用 / 启用 ────────────────────────────────────────────────────────────

from pydantic import BaseModel as _PydanticBase
from typing import Optional as _Opt


class _DisableIn(_PydanticBase):
    reason: _Opt[str] = None


class _AvgPriceDisableIn(_PydanticBase):
    threshold: float = 200.0


class _CoefficientIn(_PydanticBase):
    coefficient: object


def _normalize_sales_coefficient(value) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HTTPException(status_code=400, detail="coefficient 必须是数字或 null")
    if value < 0:
        raise HTTPException(status_code=400, detail="销量系数不能为负数")
    try:
        coefficient = Decimal(str(value)).quantize(
            SALES_COEFFICIENT_QUANTUM, rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(status_code=400, detail="coefficient 必须是有限数字或 null")
    if not coefficient.is_finite() or coefficient < 0:
        raise HTTPException(status_code=400, detail="销量系数不能为负数或非有限数字")
    if coefficient > MAX_STORED_SALES_COEFFICIENT:
        raise HTTPException(status_code=400, detail="销量系数超出数据库可保存范围")
    return coefficient


def _sales_adjustment_error(base_qty, coefficient, base_amount=None) -> str | None:
    """Use the same decimal arithmetic as the analytics publisher."""
    if coefficient is None:
        return None
    factor = Decimal(str(coefficient))
    if not factor.is_finite() or not 0 <= factor <= MAX_STORED_SALES_COEFFICIENT:
        return f"销量系数超出数据库可保存范围（0~{MAX_STORED_SALES_COEFFICIENT}）"
    if base_qty is not None:
        qty = round(base_qty * factor)
        if not MIN_STORED_SALES_QTY <= qty <= MAX_STORED_SALES_QTY:
            return f"调整后销量 {qty} 超出数据库可保存范围（{MIN_STORED_SALES_QTY}~{MAX_STORED_SALES_QTY}）"
    if base_amount is not None:
        amount = round(Decimal(str(base_amount)) * factor, 2)
        if abs(amount) > MAX_STORED_SALES_AMOUNT:
            return f"调整后销售额 {amount} 超出数据库可保存范围（绝对值上限 {MAX_STORED_SALES_AMOUNT}）"
    return None


def _match_base_sales_qty(db: Session, mr: MatchResult, rd: RawDataRecord | None = None):
    if rd is None:
        rd = db.get(RawDataRecord, mr.raw_data_id)
    cleaned_qty = (
        db.query(CleanedDataRecord.corrected_sales_qty)
        .filter(
            CleanedDataRecord.clean_job_id == mr.clean_job_id,
            CleanedDataRecord.raw_data_id == mr.raw_data_id,
        )
        .scalar()
    )
    return cleaned_qty if cleaned_qty is not None else (rd.sales_qty if rd else None)


def _match_base_sales_amount(db: Session, mr: MatchResult, rd: RawDataRecord | None = None):
    if rd is None:
        rd = db.get(RawDataRecord, mr.raw_data_id)
    cleaned_amount = (
        db.query(CleanedDataRecord.corrected_sales_amount)
        .filter(
            CleanedDataRecord.clean_job_id == mr.clean_job_id,
            CleanedDataRecord.raw_data_id == mr.raw_data_id,
        )
        .scalar()
    )
    return cleaned_amount if cleaned_amount is not None else (rd.sales_amount if rd else None)


def _quantity_preview(cleaned_qty: Optional[int], raw_qty: Optional[int], coefficient) -> tuple[Optional[int], Optional[int]]:
    corrected_qty = cleaned_qty if cleaned_qty is not None else raw_qty
    if corrected_qty is None:
        return None, None
    if coefficient is None:
        return corrected_qty, corrected_qty
    return corrected_qty, round(float(corrected_qty) * float(coefficient))


def _to_float(value):
    return float(value) if value is not None else None


def _round_amount(value: float) -> float:
    return round(float(value), 2)


def _summarize_match_results_query(db: Session, query) -> dict:
    """在数据库内完成匹配结果汇总，避免把几十万行明细拉回应用层。"""
    grouped = query.group_by(
        MatchResult.id,
        RawDataRecord.sales_qty,
        RawDataRecord.price,
        MatchResult.sales_coefficient,
        MatchResult.adjusted_price,
    ).subquery()

    corrected_qty = func.coalesce(grouped.c.corrected_sales_qty, grouped.c.raw_sales_qty, 0)
    row_adjusted_qty = case(
        (grouped.c.sales_coefficient.is_(None), corrected_qty),
        else_=func.round(corrected_qty * grouped.c.sales_coefficient),
    )
    effective_adjusted_price = func.coalesce(grouped.c.adjusted_price, grouped.c.price)

    result = db.query(
        func.coalesce(func.sum(grouped.c.price), 0).label("original_price"),
        func.coalesce(func.sum(effective_adjusted_price), 0).label("adjusted_price"),
        func.coalesce(func.sum(grouped.c.raw_sales_qty), 0).label("original_sales_qty"),
        func.coalesce(func.sum(row_adjusted_qty), 0).label("adjusted_sales_qty"),
        func.coalesce(
            func.sum(grouped.c.price * func.coalesce(grouped.c.raw_sales_qty, 0)),
            0,
        ).label("original_consumption_amount"),
        func.coalesce(
            func.sum(effective_adjusted_price * row_adjusted_qty),
            0,
        ).label("adjusted_consumption_amount"),
    ).select_from(grouped).one()

    return {
        "original_price": _round_amount(_to_float(result.original_price) or 0),
        "adjusted_price": _round_amount(_to_float(result.adjusted_price) or 0),
        "original_sales_qty": int(result.original_sales_qty or 0),
        "adjusted_sales_qty": int(result.adjusted_sales_qty or 0),
        "original_consumption_amount": _round_amount(_to_float(result.original_consumption_amount) or 0),
        "adjusted_consumption_amount": _round_amount(_to_float(result.adjusted_consumption_amount) or 0),
    }


def _reviewed_row_payload(mr, rd, model=None, cat=None, attr_count: int = 0, cleaned_qty: Optional[int] = None, rate_map=None) -> MatchResultOut:
    corrected_qty, adjusted_qty = _quantity_preview(cleaned_qty, rd.sales_qty if rd else None, mr.sales_coefficient)
    country_code = getattr(rd, "country_code", None) if rd else None

    return MatchResultOut(
        id=mr.id,
        clean_job_id=mr.clean_job_id,
        raw_data_id=mr.raw_data_id,
        model_id=mr.model_id,
        match_status=mr.match_status,
        matched_by=mr.matched_by,
        match_source=mr.match_source,
        is_disabled=mr.is_disabled,
        disable_reason=mr.disable_reason,
        brand_identified=mr.brand_identified,
        price_flag=mr.price_flag,
        price_ref=float(mr.price_ref) if mr.price_ref is not None else None,
        price=float(rd.price) if rd and rd.price is not None else None,
        price_raw=getattr(rd, "price_raw", None),
        adjusted_price=float(mr.adjusted_price) if mr.adjusted_price is not None else None,
        sales_coefficient=float(mr.sales_coefficient) if mr.sales_coefficient is not None else None,
        dispute_reason=mr.dispute_reason,
        review_note=mr.review_note,
        reviewed_at=mr.reviewed_at,
        item_name=rd.item_name if rd else None,
        item_url=rd.item_url if rd else None,
        brand_raw=rd.brand_raw if rd else None,
        model_code=model.model_code if model else None,
        brand_code=model.brand_code if model else None,
        attr_count=attr_count or 0,
        sales_qty=rd.sales_qty if rd else None,
        corrected_sales_qty=corrected_qty,
        adjusted_sales_qty=adjusted_qty,
        category_name=cat.name if cat else None,
        country_code=country_code,
        **currency_amounts(rd, rate_map or {}, mr.adjusted_price),
        revertible=_is_revertible(mr),
    )


@router.get("/{clean_job_id}/reviewed", response_model=PaginatedResponse)
def list_reviewed(
    clean_job_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """分页查询已匹配/已确认行，用于量价审核与销量系数调整。"""
    clean_job = _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
    dispatch_batch_id = clean_job.dispatch_batch_id if clean_job else None
    if dispatch_batch_id is not None:
        di_join_cond = (
            (DispatchItem.raw_data_id == MatchResult.raw_data_id) &
            (DispatchItem.batch_id == dispatch_batch_id)
        )
    else:
        di_join_cond = (DispatchItem.raw_data_id == None)  # noqa: E711

    q = (
        db.query(
            MatchResult,
            RawDataRecord,
            ModelRecord,
            Category,
            func.count(MatchResultAttr.id).label("attr_count"),
            func.max(CleanedDataRecord.corrected_sales_qty).label("corrected_sales_qty"),
        )
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(DispatchItem, di_join_cond)
        .outerjoin(Category, DispatchItem.category_code == Category.code)
        .outerjoin(MatchResultAttr, MatchResultAttr.match_result_id == MatchResult.id)
        .outerjoin(
            CleanedDataRecord,
            (CleanedDataRecord.clean_job_id == MatchResult.clean_job_id) &
            (CleanedDataRecord.raw_data_id == MatchResult.raw_data_id),
        )
        .filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.match_status.in_(["matched", "url_matched", "confirmed", "ai_confirmed"]),
        )
        .group_by(MatchResult.id, RawDataRecord.id, ModelRecord.id, Category.id)
    )
    total = q.count()
    rows = q.order_by(MatchResult.id).offset((page - 1) * page_size).limit(page_size).all()
    rates = build_rate_map(db)
    items = [
        _reviewed_row_payload(mr, rd, model, cat, attr_count, cleaned_qty, rates)
        for mr, rd, model, cat, attr_count, cleaned_qty in rows
    ]
    return PaginatedResponse(total=total, page=page, page_size=page_size, items=items)


@router.patch("/{match_id}/coefficient", response_model=MatchResultOut)
def update_sales_coefficient(match_id: int, payload: _CoefficientIn, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """设置或清除单条匹配结果的销量调整系数。"""
    mr = _get_visible_match_result_or_404(db, current_user, match_id)
    coefficient = _normalize_sales_coefficient(payload.coefficient)
    base_qty = _match_base_sales_qty(db, mr)
    base_amount = _match_base_sales_amount(db, mr)
    reason = _sales_adjustment_error(base_qty, coefficient, base_amount)
    if reason:
        raise HTTPException(status_code=400, detail=reason)

    mr.sales_coefficient = coefficient
    touch_clean_job(db, mr.clean_job_id)
    db.commit()
    db.refresh(mr)

    row = (
        db.query(
            MatchResult,
            RawDataRecord,
            ModelRecord,
            Category,
            func.count(MatchResultAttr.id).label("attr_count"),
            func.max(CleanedDataRecord.corrected_sales_qty).label("corrected_sales_qty"),
        )
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(Category, ModelRecord.category_code == Category.code)
        .outerjoin(MatchResultAttr, MatchResultAttr.match_result_id == MatchResult.id)
        .outerjoin(
            CleanedDataRecord,
            (CleanedDataRecord.clean_job_id == MatchResult.clean_job_id) &
            (CleanedDataRecord.raw_data_id == MatchResult.raw_data_id),
        )
        .filter(MatchResult.id == match_id)
        .group_by(MatchResult.id, RawDataRecord.id, ModelRecord.id, Category.id)
        .first()
    )
    return _reviewed_row_payload(*row, rate_map=build_rate_map(db))


@router.patch("/{match_id}/disable", response_model=MatchResultOut)
def disable_match(match_id: int, payload: _DisableIn, db: Session = Depends(get_db)):
    """单条禁用"""
    mr = db.query(MatchResult).filter(MatchResult.id == match_id).first()
    if not mr:
        raise HTTPException(status_code=404, detail="匹配记录不存在")
    mr.is_disabled = 1
    mr.disable_reason = payload.reason
    touch_clean_job(db, mr.clean_job_id)
    db.commit()
    db.refresh(mr)
    rd = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
    return MatchResultOut(
        id=mr.id, clean_job_id=mr.clean_job_id, raw_data_id=mr.raw_data_id,
        model_id=mr.model_id, match_status=mr.match_status, matched_by=mr.matched_by,
        match_source=mr.match_source, is_disabled=mr.is_disabled,
        disable_reason=mr.disable_reason,
        item_name=rd.item_name if rd else None,
        brand_raw=rd.brand_raw if rd else None,
    )


@router.patch("/{match_id}/enable", response_model=MatchResultOut)
def enable_match(match_id: int, db: Session = Depends(get_db)):
    """单条启用（清除禁用状态）"""
    mr = db.query(MatchResult).filter(MatchResult.id == match_id).first()
    if not mr:
        raise HTTPException(status_code=404, detail="匹配记录不存在")
    mr.is_disabled = 0
    mr.disable_reason = None
    touch_clean_job(db, mr.clean_job_id)
    db.commit()
    db.refresh(mr)
    rd = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
    return MatchResultOut(
        id=mr.id, clean_job_id=mr.clean_job_id, raw_data_id=mr.raw_data_id,
        model_id=mr.model_id, match_status=mr.match_status, matched_by=mr.matched_by,
        match_source=mr.match_source, is_disabled=mr.is_disabled,
        disable_reason=mr.disable_reason,
        item_name=rd.item_name if rd else None,
        brand_raw=rd.brand_raw if rd else None,
    )


@router.post("/{clean_job_id}/avg-price-disable")
def avg_price_disable(
    clean_job_id: int,
    payload: _AvgPriceDisableIn,
    db: Session = Depends(get_db),
):
    """批量均价禁用：price < threshold 的 matched/confirmed 行"""
    rows = (
        db.query(MatchResult)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.match_status.in_(["url_matched", "matched", "confirmed", "ai_confirmed"]),
            MatchResult.is_disabled == 0,
            RawDataRecord.price < payload.threshold,
        )
        .all()
    )
    for mr in rows:
        mr.is_disabled = 1
        mr.disable_reason = "avg_price"
    touch_clean_job(db, clean_job_id)
    db.commit()
    return {"disabled_count": len(rows)}


@router.get("/{clean_job_id}/disabled", response_model=PaginatedResponse)
def list_disabled(
    clean_job_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """分页查询禁用列表"""
    q = (
        db.query(MatchResult, RawDataRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .filter(
            MatchResult.clean_job_id == clean_job_id,
            MatchResult.is_disabled == 1,
        )
    )
    total = q.count()
    rows = q.offset((page - 1) * page_size).limit(page_size).all()
    items = [
        MatchResultOut(
            id=mr.id, clean_job_id=mr.clean_job_id, raw_data_id=mr.raw_data_id,
            model_id=mr.model_id, match_status=mr.match_status, matched_by=mr.matched_by,
            match_source=mr.match_source, is_disabled=mr.is_disabled,
            disable_reason=mr.disable_reason,
            item_name=rd.item_name, brand_raw=rd.brand_raw,
        )
        for mr, rd in rows
    ]
    return PaginatedResponse(total=total, page=page, page_size=page_size, items=items)


from typing import Literal

@router.get("/series")
def list_reviewed_series(
    category_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """按品类返回型号库中全部不重复的产品系列（用于匹配结果筛选下拉）。"""
    q = db.query(ModelRecord.series).filter(ModelRecord.series.isnot(None), ModelRecord.series != "")
    if category_code:
        q = q.filter(ModelRecord.category_code == category_code)
    return sorted({s for (s,) in q.all()})


@router.get("/reviewed", response_model=None)  # 使用 dict 返回以携带 counts
def list_reviewed_global(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    tab: Literal["all", "pending_review", "confirmed", "ai_confirmed"] = "all",
    clean_job_id: Optional[int] = None,
    month: Optional[int] = None,
    match_source: Optional[list[str]] = Query(None),
    price_flag: Optional[Literal["below", "above", "normal", "none"]] = None,
    keyword: Optional[str] = None,
    id_keyword: Optional[str] = None,
    platform: Optional[str] = None,
    brand_keyword: Optional[str] = None,
    model_keyword: Optional[str] = None,
    category_code: Optional[str] = None,
    series: Optional[str] = None,
    coefficient_filter: Optional[Literal["with", "without"]] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """跨任务的匹配结果查询，支持三 Tab 语义与筛选叠加。返回 counts 供 Tab 徽标。"""
    reviewable_statuses = ["matched", "url_matched", "confirmed", "ai_confirmed"]

    price_flag_map = {"below": "low", "above": "high", "normal": "ok"}

    def apply_common_filters(q, *, join_raw=False, join_model=False):
        q = _filter_reviewed_visible_categories(q, db, current_user)
        if join_raw:
            q = q.join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        q = q.filter(MatchResult.match_status.in_(reviewable_statuses))
        if clean_job_id is not None:
            q = q.filter(MatchResult.clean_job_id == clean_job_id)
        if month is not None:
            q = q.filter(RawDataRecord.month == month)
        if match_source:
            q = q.filter(MatchResult.match_source.in_(match_source))
        if price_flag is not None:
            if price_flag == "none":
                q = q.filter(MatchResult.price_flag.is_(None))
            else:
                q = q.filter(MatchResult.price_flag == price_flag_map[price_flag])
        if keyword:
            q = q.filter(RawDataRecord.item_name.like(f"%{keyword}%"))
        if id_keyword:
            pattern = f"%{id_keyword}%"
            q = q.filter(or_(
                RawDataRecord.item_id.ilike(pattern),
                RawDataRecord.item_url.ilike(pattern),
            ))
        needs_model_join = bool(brand_keyword or model_keyword or category_code or series)
        if needs_model_join and join_model:
            q = q.outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        if platform:
            q = q.filter(RawDataRecord.platform == platform)
        if brand_keyword:
            pattern = f"%{brand_keyword}%"
            q = q.filter(or_(
                RawDataRecord.brand_raw.ilike(pattern),
                RawDataRecord.brand_std.ilike(pattern),
                ModelRecord.brand_name.ilike(pattern),
            ))
        if model_keyword:
            pattern = f"%{model_keyword}%"
            q = q.filter(or_(
                ModelRecord.model_code.ilike(pattern),
                ModelRecord.model_name.ilike(pattern),
            ))
        if category_code:
            q = q.filter(ModelRecord.category_code == category_code)
        if series:
            q = q.filter(ModelRecord.series == series)
        if coefficient_filter == "with":
            q = q.filter(MatchResult.sales_coefficient.isnot(None))
        elif coefficient_filter == "without":
            q = q.filter(MatchResult.sales_coefficient.is_(None))
        return q

    def apply_tab(q, which: str):
        if which == "pending_review":
            q = q.filter(MatchResult.match_status.in_(["matched", "url_matched"]))
            # NULL 也算 pending_review（没经过人工过目）
            q = q.filter((MatchResult.match_source == None) |  # noqa: E711
                         (MatchResult.match_source != "manual"))
        elif which in {"confirmed", "ai_confirmed"}:
            q = q.filter(MatchResult.match_status == which)
        return q

    # counts：先建 base，再按 tab 分别 count
    counts = {}
    needs_raw_join = bool(keyword or id_keyword or platform or brand_keyword or model_keyword or month is not None)
    for which in ("all", "pending_review", "confirmed", "ai_confirmed"):
        q_count = apply_common_filters(db.query(MatchResult.id), join_raw=needs_raw_join, join_model=True)
        q_count = apply_tab(q_count, which)
        counts[which] = q_count.distinct().count()

    summary_q = (
        db.query(
            MatchResult.id.label("match_id"),
            RawDataRecord.sales_qty.label("raw_sales_qty"),
            func.max(CleanedDataRecord.corrected_sales_qty).label("corrected_sales_qty"),
            MatchResult.sales_coefficient.label("sales_coefficient"),
            RawDataRecord.price.label("price"),
            MatchResult.adjusted_price.label("adjusted_price"),
        )
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(
            CleanedDataRecord,
            (CleanedDataRecord.clean_job_id == MatchResult.clean_job_id) &
            (CleanedDataRecord.raw_data_id == MatchResult.raw_data_id)
        )
    )
    summary_q = apply_common_filters(summary_q, join_raw=False, join_model=False)
    summary_q = apply_tab(summary_q, tab)
    summary = _summarize_match_results_query(db, summary_q)

    # items：查询绑定当前 tab
    q = (
        db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
    )
    q = apply_common_filters(q, join_raw=False)
    q = apply_tab(q, tab)
    total = counts[tab]
    rows = q.order_by(MatchResult.id.desc()).offset((page - 1) * page_size).limit(page_size).all()

    items = []
    for mr, rd, model in rows:
        items.append(MatchResultOut(
            id=mr.id, clean_job_id=mr.clean_job_id, raw_data_id=mr.raw_data_id,
            model_id=mr.model_id, match_status=mr.match_status, matched_by=mr.matched_by,
            match_source=mr.match_source,
            is_disabled=mr.is_disabled or 0,
            disable_reason=mr.disable_reason,
            brand_identified=1 if mr.brand_identified is None else mr.brand_identified,
            price_flag=mr.price_flag,
            price_ref=float(mr.price_ref) if mr.price_ref is not None else None,
            price=float(rd.price) if rd.price is not None else None,
            price_raw=rd.price_raw,
            adjusted_price=float(mr.adjusted_price) if mr.adjusted_price is not None else None,
            sales_coefficient=float(mr.sales_coefficient) if mr.sales_coefficient is not None else None,
            reviewed_at=mr.reviewed_at,
            item_name=rd.item_name, item_id=rd.item_id, item_url=rd.item_url, brand_raw=rd.brand_raw,
            model_code=model.model_code if model else None,
            brand_code=model.brand_code if model else None,
            series=model.series if model else None,
            sales_qty=rd.sales_qty,
        ))

    return {
        "total": total, "page": page, "page_size": page_size,
        "items": [item.model_dump() for item in items],
        "counts": counts,
        "summary": summary,
    }


# ── 单条转移到其他清洗任务 ─────────────────────────────────────────────────


class TransferNoticeOut(_PydanticBase):
    clean_job_id: int
    new_count: int
    latest_transfer_at: Optional[datetime] = None
    checked_at: datetime


class TransferPayload(_PydanticBase):
    target_clean_job_id: int


@router.get("/{clean_job_id}/transfer-notice", response_model=TransferNoticeOut)
def get_transfer_notice(
    clean_job_id: int,
    since: datetime = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _get_visible_match_clean_job_or_404(db, current_user, clean_job_id)
    checked_at = datetime.utcnow()
    q = db.query(MatchTransferLog).filter(
        MatchTransferLog.to_clean_job_id == clean_job_id,
        MatchTransferLog.transferred_at > since,
    )
    new_count = q.count()
    latest = q.order_by(MatchTransferLog.transferred_at.desc()).first()
    return TransferNoticeOut(
        clean_job_id=clean_job_id,
        new_count=new_count,
        latest_transfer_at=latest.transferred_at if latest else None,
        checked_at=checked_at,
    )


@router.post("/items/{match_id}/transfer", response_model=MatchResultOut)
def transfer_match(match_id: int, payload: TransferPayload, db: Session = Depends(get_db)):
    """把单条 match_result 转移到其他清洗任务：
    - 预检：目标存在且未归档、与当前任务不同、目标任务未有相同 raw_data
    - 执行：清空 prev_*/dispute/review 状态、清空 candidates+attrs、改 clean_job_id、按目标品类跑单条匹配
    - 审计：写 match_transfer_logs
    """
    # 加行锁避免并发转移
    mr = (
        db.query(MatchResult)
        .filter(MatchResult.id == match_id)
        .with_for_update()
        .first()
    )
    if not mr:
        raise HTTPException(status_code=404, detail="匹配记录不存在")
    if mr.match_status == "ignored":
        raise HTTPException(status_code=400, detail="已忽略的数据不能直接转移，请先恢复处理")

    target_id = payload.target_clean_job_id
    if target_id == mr.clean_job_id:
        raise HTTPException(status_code=400, detail="不能转移到当前任务")

    target = db.query(CleanJobRecord).filter(CleanJobRecord.id == target_id).first()
    if not target or target.status not in ACTIVE_TASK_STATUSES:
        raise HTTPException(status_code=400, detail="目标清洗任务不存在或已归档")

    raw = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
    if raw and (raw.week_of_month or target.week_of_month):
        months = (target.source_scope or {}).get("months", [])
        if raw.week_of_month != target.week_of_month or raw.month not in months:
            raise HTTPException(400, "目标任务与原始数据的月份或周次不一致，不能跨周期转移")

    dup = (
        db.query(MatchResult)
        .filter(
            MatchResult.clean_job_id == target_id,
            MatchResult.raw_data_id == mr.raw_data_id,
        )
        .first()
    )
    if dup:
        raise HTTPException(
            status_code=400,
            detail=f"目标任务已有该商品记录 (match_result_id={dup.id})",
        )

    from_job_id = mr.clean_job_id
    raw_data_id = mr.raw_data_id

    # 清空候选与属性
    db.query(MatchResultCandidate).filter(
        MatchResultCandidate.match_result_id == mr.id
    ).delete(synchronize_session=False)
    db.query(MatchResultAttr).filter(
        MatchResultAttr.match_result_id == mr.id
    ).delete(synchronize_session=False)

    # 归属 + 状态重置（不动 is_disabled/disable_reason，rerun 会重设 brand_identified）
    mr.clean_job_id = target_id
    mr.task_specs = None
    mr.match_status = "pending"
    mr.model_id = None
    mr.matched_by = "auto"
    mr.match_source = None
    mr.dispute_reason = None
    mr.review_note = None
    mr.reviewed_at = None
    mr.prev_task_specs = None
    mr.prev_match_status = None
    mr.prev_model_id = None
    mr.prev_matched_by = None
    mr.prev_match_source = None
    mr.prev_dispute_reason = None
    mr.prev_review_note = None
    mr.prev_reviewed_at = None
    mr.price_flag = None
    mr.price_ref = None
    mr.sales_coefficient = None
    mr.updated_at = datetime.utcnow()
    db.flush()

    # 按目标品类跑单条匹配
    run_match_for_result(db, mr.id, commit=False)

    # 审计日志（每次转移写一条）
    db.add(MatchTransferLog(
        match_result_id=mr.id,
        raw_data_id=raw_data_id,
        from_clean_job_id=from_job_id,
        to_clean_job_id=target_id,
        operator=None,
    ))

    touch_clean_job(db, from_job_id)
    touch_clean_job(db, target_id)
    db.commit()
    db.refresh(mr)

    rd = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
    model_info = (
        db.query(ModelRecord).filter(ModelRecord.id == mr.model_id).first()
        if mr.model_id
        else None
    )

    return MatchResultOut(
        id=mr.id,
        clean_job_id=mr.clean_job_id,
        raw_data_id=mr.raw_data_id,
        model_id=mr.model_id,
        match_status=mr.match_status,
        matched_by=mr.matched_by,
        match_source=mr.match_source,
        price_flag=mr.price_flag,
        price_ref=float(mr.price_ref) if mr.price_ref is not None else None,
        sales_coefficient=(
            float(mr.sales_coefficient) if mr.sales_coefficient is not None else None
        ),
        dispute_reason=mr.dispute_reason,
        review_note=mr.review_note,
        reviewed_at=mr.reviewed_at,
        item_name=rd.item_name if rd else None,
        item_url=rd.item_url if rd else None,
        brand_raw=rd.brand_raw if rd else None,
        model_code=model_info.model_code if model_info else None,
        brand_code=model_info.brand_code if model_info else None,
        sales_qty=rd.sales_qty if rd else None,
        revertible=_is_revertible(mr),
    )


# ─────────────────────────── 匹配结果批量调数与修正 ───────────────────────────

_BULK_REVIEWABLE_STATUSES = ("matched", "url_matched", "confirmed", "ai_confirmed")
_BULK_PRICE_FLAG_MAP = {"below": "low", "above": "high", "normal": "ok"}


def _apply_reviewed_filters(
    q,
    *,
    clean_job_id=None,
    month=None,
    match_source=None,
    price_flag=None,
    keyword=None,
    id_keyword=None,
    platform=None,
    brand_keyword=None,
    model_keyword=None,
    category_code=None,
    series=None,
    coefficient_filter=None,
):
    q = q.filter(MatchResult.match_status.in_(_BULK_REVIEWABLE_STATUSES))
    if clean_job_id is not None:
        q = q.filter(MatchResult.clean_job_id == clean_job_id)
    if month is not None:
        q = q.filter(RawDataRecord.month == month)
    if match_source:
        q = q.filter(MatchResult.match_source.in_(match_source))
    if price_flag is not None:
        if price_flag == "none":
            q = q.filter(MatchResult.price_flag.is_(None))
        else:
            q = q.filter(MatchResult.price_flag == _BULK_PRICE_FLAG_MAP[price_flag])
    if keyword:
        q = q.filter(RawDataRecord.item_name.like(f"%{keyword}%"))
    if id_keyword:
        pattern = f"%{id_keyword}%"
        q = q.filter(or_(
            RawDataRecord.item_id.ilike(pattern),
            RawDataRecord.item_url.ilike(pattern),
        ))
    if platform:
        q = q.filter(RawDataRecord.platform == platform)
    if brand_keyword:
        pattern = f"%{brand_keyword}%"
        q = q.filter(or_(
            RawDataRecord.brand_raw.ilike(pattern),
            RawDataRecord.brand_std.ilike(pattern),
            ModelRecord.brand_name.ilike(pattern),
        ))
    if model_keyword:
        pattern = f"%{model_keyword}%"
        q = q.filter(or_(
            ModelRecord.model_code.ilike(pattern),
            ModelRecord.model_name.ilike(pattern),
        ))
    if category_code:
        q = q.filter(ModelRecord.category_code == category_code)
    if series:
        q = q.filter(ModelRecord.series == series)
    if coefficient_filter == "with":
        q = q.filter(MatchResult.sales_coefficient.isnot(None))
    elif coefficient_filter == "without":
        q = q.filter(MatchResult.sales_coefficient.is_(None))
    return q


def _apply_reviewed_tab_filter(q, tab: str):
    if tab == "pending_review":
        q = q.filter(MatchResult.match_status.in_(["matched", "url_matched"]))
        q = q.filter((MatchResult.match_source == None) | (MatchResult.match_source != "manual"))  # noqa: E711
    elif tab in {"confirmed", "ai_confirmed"}:
        q = q.filter(MatchResult.match_status == tab)
    return q


def _reviewed_correction_base_query(db: Session):
    return (
        db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
    )


class _BulkCoefficientIn(_PydanticBase):
    clean_job_id: Optional[int] = None
    month: Optional[int] = None
    tab: Literal["all", "pending_review", "confirmed", "ai_confirmed"] = "all"
    match_source: Optional[list[str]] = None
    price_flag: Optional[Literal["below", "above", "normal", "none"]] = None
    keyword: Optional[str] = None
    id_keyword: Optional[str] = None
    platform: Optional[str] = None
    brand_keyword: Optional[str] = None
    model_keyword: Optional[str] = None
    category_code: Optional[str] = None
    series: Optional[str] = None
    coefficient_filter: Optional[Literal["with", "without"]] = None
    target: Literal["price", "sales"]
    coefficient: Optional[float] = None
    exclude_ids: list[int] = []


@router.post("/reviewed/bulk-coefficient")
def bulk_update_reviewed_coefficient(
    payload: _BulkCoefficientIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """按当前筛选条件批量设置价格系数或销量系数。"""
    coefficient = payload.coefficient
    if payload.target == "sales":
        coefficient = _normalize_sales_coefficient(coefficient)
    elif coefficient is not None and (coefficient < 0 or coefficient > 999.9999):
        raise HTTPException(status_code=400, detail="价格系数必须在 0 到 999.9999 之间")

    q = _filter_reviewed_visible_categories(_reviewed_correction_base_query(db), db, current_user)
    q = _apply_reviewed_filters(
        q,
        clean_job_id=payload.clean_job_id,
        month=payload.month,
        match_source=payload.match_source,
        price_flag=payload.price_flag,
        keyword=payload.keyword,
        id_keyword=payload.id_keyword,
        platform=payload.platform,
        brand_keyword=payload.brand_keyword,
        model_keyword=payload.model_keyword,
        category_code=payload.category_code,
        series=payload.series,
        coefficient_filter=payload.coefficient_filter,
    )
    if payload.exclude_ids:
        q = q.filter(~MatchResult.id.in_(payload.exclude_ids))
    q = _apply_reviewed_tab_filter(q, payload.tab)
    rows = q.all()
    skipped_range_count = 0
    skipped_sales_limit_count = 0
    if payload.target == "price":
        skipped_range_count = sum(record_price_range(rd) is not None for _mr, rd, _model in rows)
        rows = [(mr, rd, model) for mr, rd, model in rows if record_price_range(rd) is None]
    elif coefficient is not None and rows:
        job_ids = {mr.clean_job_id for mr, _rd, _model in rows}
        raw_ids = {mr.raw_data_id for mr, _rd, _model in rows}
        corrected_values = {
            (job_id, raw_id): (corrected_qty, corrected_amount)
            for job_id, raw_id, corrected_qty, corrected_amount in db.query(
                CleanedDataRecord.clean_job_id,
                CleanedDataRecord.raw_data_id,
                CleanedDataRecord.corrected_sales_qty,
                CleanedDataRecord.corrected_sales_amount,
            ).filter(
                CleanedDataRecord.clean_job_id.in_(job_ids),
                CleanedDataRecord.raw_data_id.in_(raw_ids),
            ).all()
        }
        valid_rows = []
        for mr, rd, model in rows:
            corrected_qty, corrected_amount = corrected_values.get(
                (mr.clean_job_id, mr.raw_data_id), (None, None)
            )
            base_qty = corrected_qty
            if base_qty is None:
                base_qty = rd.sales_qty
            base_amount = corrected_amount
            if base_amount is None:
                base_amount = rd.sales_amount
            if _sales_adjustment_error(base_qty, coefficient, base_amount):
                skipped_sales_limit_count += 1
            else:
                valid_rows.append((mr, rd, model))
        rows = valid_rows
    if not rows:
        result = {
            "updated_count": 0,
            "skipped_range_count": skipped_range_count,
        }
        if payload.target == "sales":
            result["skipped_sales_limit_count"] = skipped_sales_limit_count
        return result

    job_ids = {mr.clean_job_id for mr, _rd, _model in rows}
    if payload.target == "sales":
        ids = [mr.id for mr, _rd, _model in rows]
        db.query(MatchResult).filter(MatchResult.id.in_(ids)).update(
            {MatchResult.sales_coefficient: coefficient},
            synchronize_session=False,
        )
    else:
        mappings = []
        for mr, rd, _model in rows:
            adjusted = (
                None
                if coefficient is None or rd.price is None
                else round(float(rd.price) * coefficient, 2)
            )
            mappings.append({"id": mr.id, "adjusted_price": adjusted})
        if mappings:
            db.bulk_update_mappings(MatchResult, mappings)

    for job_id in job_ids:
        touch_clean_job(db, job_id)
    db.commit()
    result = {
        "updated_count": len(rows),
        "skipped_range_count": skipped_range_count,
    }
    if payload.target == "sales":
        result["skipped_sales_limit_count"] = skipped_sales_limit_count
    return result


# ─────────────────────────── 匹配结果导出 / 按 URL 批量改量价 ───────────────────────────

_REVIEWED_PRICE_FLAG_LABELS = {"low": "偏低", "high": "偏高", "ok": "正常"}
_REVIEWED_STATUS_LABELS = {
    "matched": "已匹配",
    "url_matched": "URL映射命中",
    "confirmed": "已人工确认",
}

MAX_MATCH_EXPORT_ROWS = 200_000

_REVIEWED_EXPORT_COLUMNS = [
    ("task_name",             "任务"),
    ("category_name",         "品类"),
    ("platform",              "平台"),
    ("month",                 "月份"),
    ("item_id",               "商品ID"),
    ("item_url",              "商品链接"),
    ("item_name",             "商品名称"),
    ("brand_raw",             "原品牌"),
    ("brand_name",            "入库品牌"),
    ("model_code",            "匹配型号"),
    ("series",                "产品系列"),
    ("price_flag_label",      "价格预警"),
    ("price",                 "原价格"),
    ("price_coefficient",     "价格调整系数"),
    ("adjusted_price",        "调整后价格"),
    ("sales_qty",             "原销量"),
    ("corrected_sales_qty",   "修正后销量"),
    ("sales_coefficient",     "销量调整系数"),
    ("adjusted_sales_qty",    "调整后销量"),
    ("adjusted_sales_amount", "调整后销售额"),
    ("match_status_label",    "匹配状态"),
]


def _reviewed_export_base_query(db: Session):
    return (
        db.query(MatchResult, RawDataRecord, ModelRecord, CleanedDataRecord, CleanJobRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(
            CleanedDataRecord,
            and_(
                CleanedDataRecord.clean_job_id == MatchResult.clean_job_id,
                CleanedDataRecord.raw_data_id == MatchResult.raw_data_id,
            ),
        )
        .outerjoin(CleanJobRecord, MatchResult.clean_job_id == CleanJobRecord.id)
    )


def _reviewed_category_code(model, job) -> Optional[str]:
    return (
        (model.category_code if model else None)
        or (job.category_code if job else None)
        or (job.dispatch_category_code if job else None)
    )


def _reviewed_export_row(mr, rd, model, cleaned, job, cat_map) -> dict:
    cat_code = _reviewed_category_code(model, job)
    price = _to_float(rd.price) if rd else None
    adjusted_price = _to_float(mr.adjusted_price)
    effective_price = adjusted_price if adjusted_price is not None else price
    price_coefficient = (
        round(effective_price / price, 4)
        if price not in (None, 0) and effective_price is not None
        else None
    )

    corrected_qty = (
        cleaned.corrected_sales_qty
        if cleaned and cleaned.corrected_sales_qty is not None
        else (rd.sales_qty if rd else None)
    )
    sales_coefficient = _to_float(mr.sales_coefficient)
    adjusted_sales_qty = (
        round(corrected_qty * sales_coefficient)
        if corrected_qty is not None and sales_coefficient is not None
        else corrected_qty
    )
    base_amount = (
        cleaned.corrected_sales_amount
        if cleaned and cleaned.corrected_sales_amount is not None
        else (rd.sales_amount if rd else None)
    )
    adjusted_sales_amount = (
        round(float(base_amount) * sales_coefficient, 2)
        if base_amount is not None and sales_coefficient is not None
        else (float(base_amount) if base_amount is not None else None)
    )

    return {
        "task_name": job.task_name if job else None,
        "category_name": cat_map.get(cat_code, cat_code) if cat_code else None,
        "platform": rd.platform if rd else None,
        "month": rd.month if rd else None,
        "item_id": rd.item_id if rd else None,
        "item_url": rd.item_url if rd else None,
        "item_name": rd.item_name if rd else None,
        "brand_raw": rd.brand_raw if rd else None,
        # 存量/自动建号可能只保存品牌码，和页面显示及常规导出的兜底口径一致。
        "brand_name": first_brand_text(model.brand_name, model.brand_code) if model else None,
        "model_code": model.model_code if model else None,
        "series": model.series if model else None,
        "price_flag_label": _REVIEWED_PRICE_FLAG_LABELS.get(mr.price_flag or "", "无预警"),
        "price": display_price(rd) if rd else None,
        "price_coefficient": price_coefficient,
        "adjusted_price": effective_price,
        "sales_qty": rd.sales_qty if rd else None,
        "corrected_sales_qty": corrected_qty,
        "sales_coefficient": sales_coefficient,
        "adjusted_sales_qty": adjusted_sales_qty,
        "adjusted_sales_amount": adjusted_sales_amount,
        "match_status_label": _REVIEWED_STATUS_LABELS.get(mr.match_status, mr.match_status),
    }


@router.get("/reviewed/export")
def export_reviewed_matches(
    tab: Literal["all", "pending_review", "confirmed", "ai_confirmed"] = Query("all"),
    clean_job_id: Optional[int] = Query(None),
    month: Optional[int] = Query(None),
    match_source: Optional[list[str]] = Query(None),
    price_flag: Optional[Literal["below", "above", "normal", "none"]] = Query(None),
    keyword: Optional[str] = Query(None),
    id_keyword: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    brand_keyword: Optional[str] = Query(None),
    model_keyword: Optional[str] = Query(None),
    category_code: Optional[str] = Query(None),
    series: Optional[str] = Query(None),
    coefficient_filter: Optional[Literal["with", "without"]] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """按匹配结果页当前筛选条件导出清洗后的数据，包含品类列。"""
    q = _filter_reviewed_visible_categories(_reviewed_export_base_query(db), db, current_user)
    q = _apply_reviewed_filters(
        q,
        clean_job_id=clean_job_id,
        month=month,
        match_source=match_source,
        price_flag=price_flag,
        keyword=keyword,
        id_keyword=id_keyword,
        platform=platform,
        brand_keyword=brand_keyword,
        model_keyword=model_keyword,
        category_code=category_code,
        series=series,
        coefficient_filter=coefficient_filter,
    )
    q = _apply_reviewed_tab_filter(q, tab)

    total = q.count()
    if total == 0:
        raise HTTPException(status_code=400, detail="当前筛选条件无可导出数据")
    ensure_export_tasks_complete(db, [job_id for job_id, in q.with_entities(MatchResult.clean_job_id).distinct().all()])
    ensure_export_row_limit(total, max_rows=MAX_MATCH_EXPORT_ROWS, label="匹配结果导出")

    cat_map = {c.code: c.name for c in db.query(Category).all()}
    custom_export_fields = load_all_export_fields(db)
    custom_fields_by_category = load_fields_by_category(db, export_only=True)
    export_columns = list(_REVIEWED_EXPORT_COLUMNS) + [
        (f"custom_{field.field_key}", field.field_label)
        for field in custom_export_fields
    ]
    workbook = Workbook(write_only=True)
    worksheet = workbook.create_sheet("匹配结果")
    worksheet.append([cn for _, cn in export_columns])

    last_id = None
    while True:
        page_q = q.filter(MatchResult.id > last_id) if last_id is not None else q
        rows = page_q.order_by(MatchResult.id).limit(500).all()
        if not rows:
            break
        page_custom_values = resolve_effective_values(
            db,
            [
                {
                    "match_result_id": mr.id,
                    "category_code": _reviewed_category_code(model, job) or "",
                    "item_name": rd.item_name if rd else None,
                }
                for mr, rd, model, _cleaned, job in rows
            ],
            custom_fields_by_category,
        )
        for mr, rd, model, cleaned, job in rows:
            row = _reviewed_export_row(mr, rd, model, cleaned, job, cat_map)
            values = page_custom_values.get(mr.id, {})
            for field in custom_export_fields:
                row[f"custom_{field.field_key}"] = values.get(field.field_key, {}).get("value")
            worksheet.append([row.get(field) for field, _ in export_columns])
        last_id = rows[-1][0].id
        if len(rows) < 500:
            break

    output = io.BytesIO()
    workbook.save(output)
    filename = "匹配结果_清洗数据.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get("/reviewed/bulk-update-template")
def download_reviewed_bulk_update_template():
    """下载按 URL 批量改销量/价格的 Excel 模板。"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "批量改销量价格"
    sheet.append(["商品链接", "销量", "价格"])
    sheet.column_dimensions["A"].width = 62
    sheet.column_dimensions["B"].width = 14
    sheet.column_dimensions["C"].width = 14

    info = workbook.create_sheet("填写说明")
    info.append(["说明"])
    info.append(["1. 「商品链接」必填，按链接匹配已有匹配结果。"])
    info.append(["2. 「销量」「价格」至少填写一项；填写后系统按原值自动计算调整系数。"])
    info.append(["3. 销量=调整后销量；价格=调整后价格，均填数字，可留空表示不调整该项。"])
    info.append(["4. 未匹配到匹配结果的链接会跳过，并在导入结果中列出。"])
    info.column_dimensions["A"].width = 80

    output = io.BytesIO()
    workbook.save(output)
    filename = "批量改销量价格模板.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


def _chunked(items, size: int):
    for index in range(0, len(items), size):
        yield items[index:index + size]


def _clean_upload_cell(value) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _parse_upload_number(value) -> Optional[float]:
    text = _clean_upload_cell(value)
    if not text:
        return None
    for symbol in (",", "，", "¥", "￥", "$", "€", "£", " "):
        text = text.replace(symbol, "")
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("非有限数字")
    return number


def _find_upload_column(columns: list[str], candidates: list[str]) -> Optional[str]:
    exact = {str(col).strip().lower(): col for col in columns}
    for candidate in candidates:
        if candidate.lower() in exact:
            return exact[candidate.lower()]
    for col in columns:
        normalized = str(col).strip().lower()
        if any(candidate.lower() in normalized for candidate in candidates):
            return col
    return None


def _load_upload_match_targets(db: Session, urls: set[str], clean_job_id: Optional[int], month: Optional[int], current_user: User):
    """按上传链接加载可调整的匹配结果。

    有任务筛选时先按 ``clean_job_id`` 走索引，避免对千万级 raw_data 做
    item_url 全表扫描；链接解析出的 platform+item_id 仅作为兜底。
    """
    from app.utils.url_utils import extract_item_id

    url_list = sorted(urls)
    parsed_keys: set[tuple[str, str]] = set()
    for url in url_list:
        info = extract_item_id(url)
        if info:
            parsed_keys.add((info[0].lower(), info[1]))
    item_ids = sorted({item_id for _, item_id in parsed_keys})

    base_q = (
        db.query(MatchResult, RawDataRecord, CleanedDataRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(
            CleanedDataRecord,
            and_(
                CleanedDataRecord.clean_job_id == MatchResult.clean_job_id,
                CleanedDataRecord.raw_data_id == MatchResult.raw_data_id,
            ),
        )
        .filter(MatchResult.match_status.in_(_BULK_REVIEWABLE_STATUSES))
    )
    if clean_job_id is not None:
        base_q = base_q.filter(MatchResult.clean_job_id == clean_job_id)
    if month is not None:
        base_q = base_q.filter(RawDataRecord.month == month)

    base_q = _filter_reviewed_visible_categories(base_q, db, current_user)
    matched: dict[int, tuple] = {}
    for chunk in _chunked(url_list, 500):
        for mr, rd, cleaned in base_q.filter(RawDataRecord.item_url.in_(chunk)).all():
            matched[mr.id] = (mr, rd, cleaned)
    for chunk in _chunked(item_ids, 500):
        for mr, rd, cleaned in base_q.filter(RawDataRecord.item_id.in_(chunk)).all():
            matched[mr.id] = (mr, rd, cleaned)

    by_url: dict[str, list[tuple]] = {}
    by_item_key: dict[tuple[str, str], list[tuple]] = {}
    for target in matched.values():
        mr, rd, _cleaned = target
        if rd.item_url:
            by_url.setdefault(rd.item_url.strip(), []).append(target)
        if rd.item_id:
            by_item_key.setdefault(
                (str(rd.platform or "").lower(), str(rd.item_id)), []
            ).append(target)
    return by_url, by_item_key


_BULK_PREVIEW_TTL_SECONDS = 3600


def _bulk_preview_dir() -> Path:
    path = Path(settings.UPLOAD_DIR) / "bulk_update_previews"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cleanup_bulk_previews() -> None:
    cutoff = time.time() - _BULK_PREVIEW_TTL_SECONDS
    for path in _bulk_preview_dir().glob("*.json"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            pass


def _save_bulk_url_preview(payload: dict) -> str:
    _cleanup_bulk_previews()
    preview_id = uuid.uuid4().hex
    path = _bulk_preview_dir() / f"{preview_id}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return preview_id


def _load_bulk_url_preview(preview_id: str, user_id: int) -> dict:
    if (
        not preview_id
        or len(preview_id) != 32
        or any(ch not in "0123456789abcdef" for ch in preview_id.lower())
    ):
        raise HTTPException(status_code=400, detail="预览 ID 无效")
    path = _bulk_preview_dir() / f"{preview_id}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="预览已过期，请重新上传")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="预览数据损坏，请重新上传") from exc
    if data.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="无权使用该预览")
    return data


def _delete_bulk_url_preview(preview_id: str) -> None:
    try:
        (_bulk_preview_dir() / f"{preview_id}.json").unlink()
    except OSError:
        pass


def _empty_bulk_url_result(errors: list[str], warnings: list[str]) -> dict:
    return {
        "rows": 0,
        "matched_urls": 0,
        "updated_count": 0,
        "skipped_rows": len(errors),
        "errors": errors[:50],
        "failed_items": [],
        "failed_items_total": 0,
        "failed_items_truncated": False,
        "warnings": warnings[:50],
        "updated_items": [],
        "updated_items_total": 0,
        "updated_items_truncated": False,
    }


def _parse_bulk_url_file(contents: bytes, suffix: str) -> tuple[list[dict], list[str], list[str]]:
    try:
        if suffix == ".csv":
            try:
                df = pd.read_csv(io.BytesIO(contents), dtype=str, skip_blank_lines=False, keep_default_na=False, encoding="utf-8-sig")
            except Exception:
                df = pd.read_csv(io.BytesIO(contents), dtype=str, skip_blank_lines=False, keep_default_na=False, encoding="gbk")
        else:
            df = pd.read_excel(io.BytesIO(contents), sheet_name=0, dtype=str, keep_default_na=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"文件解析失败：{exc}") from exc

    df.columns = [str(col).strip() for col in df.columns]
    columns = list(df.columns)
    url_col = _find_upload_column(columns, ["商品链接", "链接", "url", "item_url", "网址"])
    sales_col = _find_upload_column(columns, ["销量", "sales_qty", "sales"])
    price_col = _find_upload_column(columns, ["价格", "price", "现价格"])
    if not url_col:
        raise HTTPException(status_code=400, detail="缺少必需列：商品链接")
    if not sales_col and not price_col:
        raise HTTPException(status_code=400, detail="缺少必需列：销量或价格（至少一列）")

    upload_rows: list[dict] = []
    for row_no, row in enumerate(df.to_dict("records"), start=2):
        url = _clean_upload_cell(row.get(url_col))
        sales = _clean_upload_cell(row.get(sales_col))
        price = _clean_upload_cell(row.get(price_col))
        if not any((url, sales, price)) and not any(_clean_upload_cell(v) for v in row.values()):
            continue
        item = {"row_no": row_no, "url": url}
        reasons = []
        if not url:
            reasons.append("商品链接为空")
        if not sales and not price:
            reasons.append("销量和价格均为空")
        for key, label, text in (("sales", "销量", sales), ("price", "价格", price)):
            try:
                value = _parse_upload_number(text)
                if value is not None and value < 0:
                    reasons.append(f"{label}不能为负数")
                item[key] = value
            except ValueError:
                reasons.append(f"{label}不是有效数字")
        if reasons:
            # Preserve invalid cells through confirmation. Never write a malformed row.
            item.update(sales=sales or None, price=price or None, parse_error="；".join(reasons))
        upload_rows.append(item)
    return upload_rows, [], []


def _apply_bulk_url_rows(
    db: Session,
    upload_rows: list[dict],
    errors: list[str],
    warnings: list[str],
    clean_job_id: Optional[int],
    month: Optional[int],
    *,
    dry_run: bool,
    current_user: User,
) -> dict:
    if not upload_rows:
        return _empty_bulk_url_result(errors, warnings)

    by_url, by_item_key = _load_upload_match_targets(
        db, {row["url"] for row in upload_rows if row["url"]}, clean_job_id, month, current_user
    )

    touched_job_ids: set[int] = set()
    matched_urls = 0
    skipped_rows = len(errors)
    updated_details: dict[int, dict] = {}
    failed_items: list[dict] = []

    for item in upload_rows:
        targets = by_url.get(item["url"])
        if not targets and item["url"]:
            from app.utils.url_utils import extract_item_id

            info = extract_item_id(item["url"])
            if info:
                targets = by_item_key.get((info[0].lower(), info[1]))
        source = {
            "upload_row_no": item["row_no"],
            "item_url": item["url"] or None,
            "requested_sales_qty": item["sales"],
            "requested_price": item["price"],
        }
        if not targets:
            reason = item.get("parse_error") or "未找到该链接对应的匹配结果"
            errors.append(f"第 {item['row_no']} 行：{reason}，已跳过")
            failed_items.append({
                **source, "item_id": None, "item_name": None, "base_sales_qty": None,
                "calculated_sales_coefficient": None, "reason": reason,
            })
            skipped_rows += 1
            continue
        matched_urls += 1
        row_applied = False
        for mr, rd, cleaned in targets:
            base_qty = (
                cleaned.corrected_sales_qty
                if cleaned and cleaned.corrected_sales_qty is not None
                else rd.sales_qty
            )
            old_price = _to_float(rd.price)
            old_adjusted_price = _to_float(mr.adjusted_price)
            old_coefficient = _to_float(mr.sales_coefficient)
            coefficient = None
            applied_sales = False
            applied_price = False
            reasons = [item["parse_error"]] if item.get("parse_error") else []
            if not item.get("parse_error") and item["sales"] is not None:
                if base_qty in (None, 0):
                    reasons.append("原销量为空或为 0，无法计算销量系数")
                elif base_qty < 0 and item["sales"] > 0:
                    reasons.append("销量基数为负，无法换算非负销量系数")
                else:
                    coefficient = round(float(item["sales"]) / base_qty, 4)
                    base_amount = (
                        cleaned.corrected_sales_amount
                        if cleaned and cleaned.corrected_sales_amount is not None
                        else rd.sales_amount
                    )
                    reason = _sales_adjustment_error(base_qty, coefficient, base_amount)
                    if item["sales"] > MAX_STORED_SALES_QTY:
                        reason = f"上传销量超出数据库可保存范围（上限 {MAX_STORED_SALES_QTY}）"
                    if reason:
                        reasons.append(reason)
                    else:
                        mr.sales_coefficient = coefficient
                        applied_sales = True

            if not item.get("parse_error") and item["price"] is not None:
                if item["price"] > 99_999_999.99:
                    reasons.append("价格超出可保存范围（上限 99999999.99）")
                else:
                    mr.adjusted_price = round(float(item["price"]), 2)
                    applied_price = True

            if reasons:
                reason = "；".join(reasons)
                errors.append(f"第 {item['row_no']} 行：{reason}")
                failed_items.append({
                    **source,
                    "match_result_id": mr.id,
                    "clean_job_id": mr.clean_job_id,
                    "item_id": rd.item_id,
                    "item_name": rd.item_name,
                    "base_sales_qty": base_qty,
                    "calculated_sales_coefficient": coefficient,
                    "applied_field": "price" if applied_price else "sales" if applied_sales else None,
                    "reason": reason,
                })

            if not applied_sales and not applied_price:
                continue

            mr.updated_at = datetime.utcnow()
            touched_job_ids.add(mr.clean_job_id)
            row_applied = True

            detail = updated_details.get(mr.id)
            if detail is None:
                detail = {
                    "match_result_id": mr.id,
                    "clean_job_id": mr.clean_job_id,
                    "item_id": rd.item_id,
                    "item_url": rd.item_url,
                    "item_name": rd.item_name,
                    "price": old_price,
                    "adjusted_price": (
                        old_adjusted_price if old_adjusted_price is not None else old_price
                    ),
                    "original_sales_qty": rd.sales_qty,
                    "base_sales_qty": base_qty,
                    "sales_coefficient": old_coefficient,
                    "adjusted_sales_qty": (
                        round(float(base_qty) * old_coefficient)
                        if base_qty is not None and old_coefficient is not None
                        else base_qty
                    ),
                    "upload_row_no": item["row_no"],
                }
                updated_details[mr.id] = detail
            if applied_price:
                detail["adjusted_price"] = mr.adjusted_price
            if applied_sales:
                detail["sales_coefficient"] = mr.sales_coefficient
                detail["adjusted_sales_qty"] = (
                    round(float(base_qty) * float(mr.sales_coefficient))
                    if base_qty is not None
                    else None
                )
        if not row_applied:
            skipped_rows += 1

    if dry_run:
        db.rollback()
    else:
        for job_id in touched_job_ids:
            touch_clean_job(db, job_id)
        db.commit()

    errors = list(dict.fromkeys(errors))
    updated_items = sorted(updated_details.values(), key=lambda row: row["match_result_id"])
    updated_items_total = len(updated_items)
    updated_items = updated_items[:500]

    return {
        "rows": len(upload_rows),
        "matched_urls": matched_urls,
        "updated_count": updated_items_total,
        "skipped_rows": skipped_rows,
        "errors": errors[:50],
        "failed_items": failed_items,
        "failed_items_total": len(failed_items),
        "failed_items_truncated": False,
        "warnings": warnings[:50],
        "updated_items": updated_items,
        "updated_items_total": updated_items_total,
        "updated_items_truncated": updated_items_total > len(updated_items),
    }


@router.post("/reviewed/bulk-update-by-url/preview")
def preview_bulk_update_reviewed_by_url(
    file: UploadFile = File(...),
    clean_job_id: Optional[int] = Form(None),
    month: Optional[int] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """解析并预览按商品链接批量改销量/价格，不写库；返回 preview_id 供确认导入。"""
    suffix = Path(file.filename or "").suffix.lower()
    contents = file.file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="文件为空")

    upload_rows, errors, warnings = _parse_bulk_url_file(contents, suffix)
    parse_errors = list(errors)
    result = _apply_bulk_url_rows(
        db, upload_rows, errors, warnings, clean_job_id, month, current_user=current_user, dry_run=True
    )

    preview_id = None
    if any(not row.get("parse_error") for row in upload_rows):
        preview_id = _save_bulk_url_preview({
            "user_id": current_user.id,
            "clean_job_id": clean_job_id,
            "month": month,
            "rows": upload_rows,
            "errors": parse_errors,
            "warnings": warnings,
            "created_at": time.time(),
        })

    return {**result, "preview_id": preview_id}


class _BulkUrlConfirmIn(_PydanticBase):
    preview_id: str


@router.post("/reviewed/bulk-update-by-url/confirm")
def confirm_bulk_update_reviewed_by_url(
    payload: _BulkUrlConfirmIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """确认导入：按 preview_id 取回预览数据并正式写库。"""
    data = _load_bulk_url_preview(payload.preview_id, current_user.id)
    result = _apply_bulk_url_rows(
        db,
        data.get("rows", []),
        list(data.get("errors", [])),
        list(data.get("warnings", [])),
        data.get("clean_job_id"),
        data.get("month"),
        current_user=current_user,
        dry_run=False,
    )
    _delete_bulk_url_preview(payload.preview_id)
    return result


@router.post("/reviewed/bulk-update-by-url")
def bulk_update_reviewed_by_url(
    file: UploadFile = File(...),
    clean_job_id: Optional[int] = Form(None),
    month: Optional[int] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """兼容旧接口：按商品链接批量改销量/价格，解析后立即写库。

    新前端使用 preview + confirm 两步流程；此接口保留给直接 API 调用。
    """
    suffix = Path(file.filename or "").suffix.lower()
    contents = file.file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="文件为空")

    upload_rows, errors, warnings = _parse_bulk_url_file(contents, suffix)
    return _apply_bulk_url_rows(
        db, upload_rows, errors, warnings, clean_job_id, month, current_user=current_user, dry_run=False
    )
