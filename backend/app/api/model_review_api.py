"""Task-scoped model review, export verification and shared specification editing."""
import io
import uuid
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from openpyxl import Workbook
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.api.match_api import (
    _get_visible_match_clean_job_or_404, _snapshot_prev_state, confirm_single_review,
    _upsert_url_mapping_for_raw, _run_post_confirm_hooks,
)
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.schemas import (
    MatchResult, ModelRecord, ModelReviewBatch, ModelSpec, MetadataSpec, RawDataRecord, User,
)
from app.services.spec_suggestions import spec_suggestions
from app.services.clean_task_queue import guard_queued_match_mutation
from app.services.clean_task_snapshot import touch_clean_job
from app.services.exclusion_store import remove_exclusion_for_raw
from app.services.model_review import (
    STAGED_STATUSES, MODEL_PENDING, ATTRS_PENDING, supports_model_review,
    model_spec_states, row_version, spec_version, valid_spec_value,
)

router = APIRouter(prefix="/api/match/{clean_job_id}/model-review", tags=["model-review"],
                   dependencies=[Depends(guard_queued_match_mutation)])
ALL_STATES = ("pending", "text_only", "disputed", MODEL_PENDING, ATTRS_PENDING, "confirmed", "ai_confirmed")
LIMIT = 5000


class GroupSelection(BaseModel):
    key: int
    status: Literal["pending", "text_only", "disputed", "model_pending", "attrs_pending", "confirmed", "ai_confirmed"]
    count: int | None = Field(default=None, ge=1, le=LIMIT)


class SelectionIn(BaseModel):
    groups: list[GroupSelection] = Field(min_length=1, max_length=100)
    keyword: str = Field(default="", max_length=500)


class AssignIn(SelectionIn):
    model_id: int
    auto_confirm_complete: bool = False


class ApproveIn(BaseModel):
    batch_id: str


class SpecsIn(SelectionIn):
    model_id: int
    version: str
    specs: dict[str, str | None]
    confirm: bool = False


def visible_job(db, user, job_id):
    job = _get_visible_match_clean_job_or_404(db, user, job_id)
    if not supports_model_review(job.category_code or job.dispatch_category_code):
        raise HTTPException(422, "任务缺少品类，请先补全任务品类")
    return job


def group_key():
    return case((MatchResult.match_status.in_((*STAGED_STATUSES, "confirmed", "ai_confirmed")),
                 func.coalesce(MatchResult.model_id, -MatchResult.id)), else_=-MatchResult.id)


def base_query(db, job_id):
    return db.query(MatchResult, RawDataRecord).join(RawDataRecord, RawDataRecord.id == MatchResult.raw_data_id) \
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id).filter(
        MatchResult.clean_job_id == job_id, MatchResult.is_disabled == 0,
        MatchResult.match_status.in_(ALL_STATES),
    )


def keyword_filter(q, keyword):
    if keyword.strip():
        pattern = f"%{keyword.strip()}%"
        return q.filter(or_(RawDataRecord.item_name.ilike(pattern), ModelRecord.model_code.ilike(pattern),
                            ModelRecord.series.ilike(pattern), ModelRecord.brand_code.ilike(pattern)))
    return q


def selected_query(db, job_id, groups, keyword=""):
    return keyword_filter(base_query(db, job_id), keyword).filter(or_(*[
        (group_key() == group.key) & (MatchResult.match_status == group.status) for group in groups
    ]))


def targets(db, job_id, groups, allowed, keyword=""):
    if any(group.status not in allowed for group in groups):
        raise HTTPException(409, "所选数据的状态不支持此操作，请刷新")
    rows = selected_query(db, job_id, groups, keyword).order_by(MatchResult.id).limit(LIMIT + 1).with_for_update().all()
    if len(rows) > LIMIT:
        raise HTTPException(422, f"单次最多处理 {LIMIT} 条商品，请缩小选择范围")
    actual = {(mr.model_id or -mr.id, mr.match_status) if mr.match_status in (*STAGED_STATUSES, "confirmed", "ai_confirmed")
              else (-mr.id, mr.match_status) for mr, _ in rows}
    if not rows or any((group.key, group.status) not in actual for group in groups):
        raise HTTPException(409, "所选记录已变化或不存在，请刷新后重试")
    for group in groups:
        if group.count is not None:
            count = sum(1 for mr, _ in rows if mr.match_status == group.status and
                        (mr.model_id or -mr.id if mr.match_status in (*STAGED_STATUSES, "confirmed", "ai_confirmed") else -mr.id) == group.key)
            if count != group.count:
                raise HTTPException(409, "所选组的商品数量已变化，请刷新后重试")
    return rows


def model_payload(db, model):
    if model is None:
        return None
    state = model_spec_states(db, [model])[model.id]
    return {"id": model.id, "brand_code": model.brand_code, "series": model.series,
            "model_code": model.model_code, "model_name": model.model_name, **state}


@router.get("")
def groups(clean_job_id: int, status: str = "all", keyword: str = "", page: int = Query(1, ge=1),
           page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db),
           current_user: User = Depends(get_current_user)):
    job = visible_job(db, current_user, clean_job_id)
    if status != "all" and status not in ALL_STATES:
        raise HTTPException(422, "不支持的处理状态")
    q = keyword_filter(base_query(db, clean_job_id), keyword)
    counts = dict(q.with_entities(MatchResult.match_status, func.count()).group_by(MatchResult.match_status).all())
    if status != "all":
        q = q.filter(MatchResult.match_status == status)
    grouped = q.with_entities(group_key().label("key"), MatchResult.model_id, MatchResult.match_status,
                              func.count().label("item_count"), func.sum(RawDataRecord.sales_qty).label("sales_qty"),
                              func.min(RawDataRecord.item_name).label("sample_title")) \
        .group_by(group_key(), MatchResult.model_id, MatchResult.match_status)
    total = grouped.count()
    rows = grouped.order_by(MatchResult.match_status, func.min(MatchResult.id)).offset((page - 1) * page_size).limit(page_size).all()
    models = {m.id: m for m in db.query(ModelRecord).filter(ModelRecord.id.in_({r.model_id for r in rows if r.model_id}))}
    states = model_spec_states(db, list(models.values()))
    items = []
    for row in rows:
        model = models.get(row.model_id)
        items.append({"key": row.key, "status": row.match_status, "item_count": row.item_count,
                      "sales_qty": row.sales_qty or 0, "sample_title": row.sample_title,
                      "model": ({"id": model.id, "brand_code": model.brand_code, "series": model.series,
                                 "model_code": model.model_code, "model_name": model.model_name, **states[model.id]}
                                if model else None)})
    return {"items": items, "total": total, "counts": counts, "page": page, "page_size": page_size,
            "category_code": job.category_code or job.dispatch_category_code}


@router.get("/items")
def group_items(clean_job_id: int, key: int,
                status: Literal["pending", "text_only", "disputed", "model_pending", "attrs_pending", "confirmed", "ai_confirmed"],
                keyword: str = "", page: int = Query(1, ge=1),
                db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    visible_job(db, current_user, clean_job_id)
    selection = GroupSelection(key=key, status=status)
    q = selected_query(db, clean_job_id, [selection], keyword).order_by(MatchResult.id)
    rows = q.offset((page - 1) * 20).limit(20).all()
    if not rows:
        raise HTTPException(404, "当前型号组不存在，请刷新")
    model = db.get(ModelRecord, rows[0][0].model_id) if rows[0][0].model_id else None
    return {"items": [{"id": mr.id, "item_id": raw.item_id, "item_name": raw.item_name,
                       "item_url": raw.item_url, "price": raw.price, "price_raw": raw.price_raw, "sales_qty": raw.sales_qty}
                      for mr, raw in rows], "total": q.count(), "model": model_payload(db, model),
            "version": spec_version(db, model) if model else None,
            "specs": {s.spec_name: s.spec_value for s in db.query(ModelSpec).filter_by(model_id=model.id)} if model else {},
            "definitions": [{"spec_name": s.spec_name, "spec_type": s.spec_type, "required": bool(s.required),
                             "spec_values": s.spec_values, "single_select": bool(s.single_select),
                             "decimal_places": s.decimal_places}
                            for s in db.query(MetadataSpec).filter_by(category_code=model.category_code).order_by(MetadataSpec.category_code, MetadataSpec.sort_order, MetadataSpec.spec_name, MetadataSpec.id)] if model else []}


@router.get("/spec-suggestions")
def suggest_specs(clean_job_id: int, model_id: int = Query(..., gt=0),
                  spec_name: str = Query(..., min_length=1, max_length=200),
                  keyword: str = Query("", max_length=200), db: Session = Depends(get_db),
                  current_user: User = Depends(get_current_user)):
    job = visible_job(db, current_user, clean_job_id)
    category = job.category_code or job.dispatch_category_code
    model = db.query(ModelRecord).filter_by(id=model_id, category_code=category, status='active').first()
    if not model:
        raise HTTPException(404, "当前品类的有效型号不存在")
    if not db.query(MatchResult.id).filter_by(clean_job_id=clean_job_id, model_id=model_id,
                                            match_status=ATTRS_PENDING, is_disabled=0).first():
        raise HTTPException(409, "当前型号没有待补属性商品，请刷新")
    definition = db.query(MetadataSpec).filter_by(category_code=category, spec_name=spec_name).first()
    if not definition:
        raise HTTPException(422, "当前品类未定义此属性")
    return {"items": spec_suggestions(db, model, definition, keyword)}


@router.post("/assign")
def assign(clean_job_id: int, payload: AssignIn, db: Session = Depends(get_db),
           current_user: User = Depends(get_current_user)):
    job = visible_job(db, current_user, clean_job_id)
    model = db.query(ModelRecord).filter_by(id=payload.model_id).with_for_update().first()
    if not model or model.category_code != (job.category_code or job.dispatch_category_code):
        raise HTTPException(422, "请选择当前品类的有效型号")
    rows = targets(db, clean_job_id, payload.groups, ALL_STATES, payload.keyword)
    for mr, raw in rows:
        _snapshot_prev_state(mr)
        confirm_single_review(db, mr, model, auto_confirm_complete=payload.auto_confirm_complete)
        remove_exclusion_for_raw(db, raw, job.category_code or job.dispatch_category_code)
    confirmed = [mr.id for mr, _ in rows if mr.match_status == "confirmed"]
    if confirmed:
        _run_post_confirm_hooks(db, confirmed)
    touch_clean_job(db, clean_job_id)
    db.commit()
    return {"updated": len(rows), "confirmed": len(confirmed), "model_pending": len(rows) - len(confirmed)}


def excel_text(value):
    # Do not allow untrusted product titles/URLs to turn into Excel formulas.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@router.post("/export")
def export_review(clean_job_id: int, payload: SelectionIn, db: Session = Depends(get_db),
                  current_user: User = Depends(get_current_user)):
    job = visible_job(db, current_user, clean_job_id)
    rows = targets(db, clean_job_id, payload.groups, {MODEL_PENDING}, payload.keyword)
    model_ids = {mr.model_id for mr, _ in rows}
    models = {m.id: m for m in db.query(ModelRecord).filter(ModelRecord.id.in_(model_ids), ModelRecord.status == 'active',
              ModelRecord.category_code == (job.category_code or job.dispatch_category_code)).with_for_update()}
    if len(models) != len(model_ids):
        raise HTTPException(409, "部分型号已停用或不属于当前品类，请重新选择型号")
    batch = ModelReviewBatch(id=uuid.uuid4().hex, clean_job_id=clean_job_id,
                             operator=current_user.username, snapshot={"rows": [row_version(mr, raw) for mr, raw in rows],
                             "models": {str(m.id): spec_version(db, m) for m in models.values()}})
    db.add(batch)
    book = Workbook(write_only=True)
    sheet = book.create_sheet("机型核对明细")
    sheet.append(["记录ID", "商品ID", "商品名称", "商品链接", "平台", "月份", "月内周", "入库品牌", "产品系列", "型号", "型号名称", "销量", "价格"])
    for mr, raw in rows:
        m = models[mr.model_id]
        sheet.append([excel_text(v) for v in [mr.id, raw.item_id, raw.item_name, raw.item_url, raw.platform,
                     raw.month, raw.week_of_month, m.brand_code, m.series, m.model_code, m.model_name, raw.sales_qty, raw.price_raw or raw.price]])
    summary = book.create_sheet("机型汇总")
    summary.append(["型号ID", "入库品牌", "产品系列", "型号", "关联商品条数", "销量", "缺失必填属性"])
    states = model_spec_states(db, list(models.values()))
    for m in models.values():
        raws = [raw for mr, raw in rows if mr.model_id == m.id]
        summary.append([excel_text(v) for v in [m.id, m.brand_code, m.series, m.model_code, len(raws),
                        sum(raw.sales_qty or 0 for raw in raws), "、".join(states[m.id]["missing_required_specs"])]])
    out = io.BytesIO()
    book.save(out)
    db.commit()
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('机型核对表.xlsx')}",
                             "X-Review-Batch": batch.id, "Access-Control-Expose-Headers": "X-Review-Batch, Content-Disposition"})


@router.get("/batches")
def batches(clean_job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    visible_job(db, current_user, clean_job_id)
    return [{"id": b.id, "count": len(b.snapshot["rows"]), "created_at": b.created_at.isoformat() + "Z"}
            for b in db.query(ModelReviewBatch).filter_by(clean_job_id=clean_job_id, operator=current_user.username)
            .filter(ModelReviewBatch.created_at >= datetime.utcnow() - timedelta(days=7))
            .order_by(ModelReviewBatch.created_at.desc()).limit(50) if not b.snapshot.get("approved")]


@router.post("/approve")
def approve(clean_job_id: int, payload: ApproveIn, db: Session = Depends(get_db),
            current_user: User = Depends(get_current_user)):
    job = visible_job(db, current_user, clean_job_id)
    batch = db.query(ModelReviewBatch).filter_by(id=payload.batch_id, clean_job_id=clean_job_id,
                                               operator=current_user.username).with_for_update().first()
    if not batch or batch.created_at < datetime.utcnow() - timedelta(days=7):
        raise HTTPException(409, "核对批次不存在或已过期，请重新导出")
    if batch.snapshot.get("approved"):
        raise HTTPException(409, "该批次已核对通过，请刷新")
    snapshots = batch.snapshot["rows"]
    rows = db.query(MatchResult, RawDataRecord).join(RawDataRecord, RawDataRecord.id == MatchResult.raw_data_id).filter(MatchResult.clean_job_id == clean_job_id,
                                       MatchResult.id.in_([s[0] for s in snapshots])).with_for_update().all()
    actual = {mr.id: (mr, raw) for mr, raw in rows}
    models = {m.id: m for m in db.query(ModelRecord).filter(ModelRecord.id.in_([s[1] for s in snapshots]), ModelRecord.status == 'active',
              ModelRecord.category_code == (job.category_code or job.dispatch_category_code)).with_for_update()}
    if any(s[0] not in actual or actual[s[0]][0].is_disabled or row_version(*actual[s[0]]) != s for s in snapshots) \
            or any(int(mid) not in models or spec_version(db, models[int(mid)]) != version
                   for mid, version in batch.snapshot["models"].items()):
        raise HTTPException(409, "导出后记录或型号已变化，请重新导出核对")
    states = model_spec_states(db, list(models.values()))
    confirmed = []
    for mr, raw in rows:
        _snapshot_prev_state(mr)
        model = models[mr.model_id]
        mr.match_status = "confirmed" if states[model.id]["attributes_complete"] else ATTRS_PENDING
        mr.reviewed_at = datetime.utcnow()
        if mr.match_status == "confirmed":
            mr.matched_by = mr.match_source = "manual"
            _upsert_url_mapping_for_raw(db, raw, model)
            remove_exclusion_for_raw(db, raw, model.category_code)
            confirmed.append(mr.id)
    if confirmed:
        _run_post_confirm_hooks(db, confirmed)
    batch.snapshot = {**batch.snapshot, "approved": True}
    touch_clean_job(db, clean_job_id)
    db.commit()
    return {"updated": len(rows), "confirmed": len(confirmed), "attrs_pending": len(rows) - len(confirmed)}


@router.put("/specs")
def save_specs(clean_job_id: int, payload: SpecsIn, db: Session = Depends(get_db),
               current_user: User = Depends(get_current_user)):
    job = visible_job(db, current_user, clean_job_id)
    model = db.query(ModelRecord).filter_by(id=payload.model_id).with_for_update().first()
    if not model or model.category_code != (job.category_code or job.dispatch_category_code):
        raise HTTPException(404, "型号不存在")
    if model.status != "active":
        raise HTTPException(409, "型号已停用，请重新选择")
    rows = targets(db, clean_job_id, payload.groups, {ATTRS_PENDING}, payload.keyword)
    if any(mr.model_id != model.id for mr, _ in rows):
        raise HTTPException(409, "所选商品不属于当前型号")
    if spec_version(db, model) != payload.version:
        raise HTTPException(409, "型号属性或字段要求已被修改，请刷新后重试")
    definitions = {s.spec_name: s for s in db.query(MetadataSpec).filter_by(category_code=model.category_code)}
    if set(payload.specs) - definitions.keys():
        raise HTTPException(422, "包含当前品类未定义的属性")
    current = {s.spec_name: s for s in db.query(ModelSpec).filter_by(model_id=model.id)}
    for name, value in payload.specs.items():
        value = (value or "").strip()
        if value and not valid_spec_value(definitions[name], value):
            raise HTTPException(422, f"属性「{name}」的值不符合字段要求")
    merged = {name: s.spec_value for name, s in current.items()}
    merged.update(payload.specs)
    missing = [s.spec_name for s in definitions.values() if s.required and not valid_spec_value(s, merged.get(s.spec_name))]
    if payload.confirm and missing:
        raise HTTPException(422, "请补齐必填属性：" + "、".join(missing))
    for name, value in payload.specs.items():
        if name in current:
            current[name].spec_value = (value or "").strip()
        else:
            db.add(ModelSpec(model_id=model.id, spec_name=name, spec_value=(value or "").strip()))
    model.updated_at = datetime.utcnow()
    db.flush()
    if payload.confirm:
        for mr, raw in rows:
            _snapshot_prev_state(mr)
            mr.match_status = "confirmed"
            mr.matched_by = mr.match_source = "manual"
            mr.reviewed_at = datetime.utcnow()
            _upsert_url_mapping_for_raw(db, raw, model)
            remove_exclusion_for_raw(db, raw, model.category_code)
        _run_post_confirm_hooks(db, [mr.id for mr, _ in rows])
    touch_clean_job(db, clean_job_id)
    db.commit()
    return {"updated": len(rows), "confirmed": len(rows) if payload.confirm else 0,
            "version": spec_version(db, model), "missing_required_specs": missing}
