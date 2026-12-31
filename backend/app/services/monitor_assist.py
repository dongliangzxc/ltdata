"""Rule-based monitor suggestions and versioned manual review."""
import hashlib
import json
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import selectinload

from app.core.permissions import user_has_permission
from app.models.schemas import (BrandRecord, CleanJobRecord, MatchResult, MatchResultAttr, ModelRecord,
                                RawDataRecord, User)
from app.services.clean_task_queue import lock_idle_clean_jobs
from app.services.clean_task_snapshot import touch_clean_job
from app.services.match_evidence import accessory, compact, explicit_name
from app.services.monitor_evidence import Check, check_monitor, code_index, confirmation_problem, title_specs
from app.services.matcher import _is_pending_placeholder_model, _is_generic_brand_code
from app.services.model_review import model_spec_states, row_version

SOURCES = ("historical", "s0", "previous_edit")
PENDING = ("pending", "text_only")


def _scope(db, user, job_id):
    if not user or not user.is_active or not user_has_permission(user, "processing_workbench"):
        raise HTTPException(403, "无处理权限")
    job = db.get(CleanJobRecord, job_id)
    if (not job or (job.category_code or job.dispatch_category_code) != "monitor"
            or (not user.is_admin and user.category_permissions and "monitor" not in user.category_permissions)):
        raise HTTPException(404, "显示器任务不存在")
    return job


def _catalog(db):
    rows = db.query(ModelRecord).options(selectinload(ModelRecord.aliases), selectinload(ModelRecord.specs)).filter_by(
        category_code="monitor", status="active").order_by(ModelRecord.id)
    brands = dict(db.query(BrandRecord.brand_code, BrandRecord.brand_name).all())
    return {m.id: dict(id=m.id, brand=m.brand_name or brands.get(m.brand_code) or m.brand_code, brand_code=m.brand_code,
                       model_code=m.model_code, model_name=m.model_name, aliases=sorted(a.alias_code for a in m.aliases if a.alias_code),
                       specifications={s.spec_name: s.spec_value for s in m.specs})
            for m in rows if m.model_code and not _is_generic_brand_code(m.brand_code) and not _is_pending_placeholder_model(m)}


def _history(row):
    return row.match_source in SOURCES and row.match_status in ("matched", "url_matched", "disputed")


def _digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _version(row, raw, catalog_digest):
    data = [row_version(row, raw), row.clean_job_id, row.match_source, row.task_specs, row.dispute_reason,
            row.is_disabled, row.matched_by, row.review_note, raw.country_code, catalog_digest]
    return _digest(data)


def _previous(row, raw, catalog, index):
    if not _history(row):
        return None, Check()
    model = catalog.get(row.model_id)
    if not model:
        return "待核对", Check("原型号已停用、已移除或缺少有效型号码")
    snapshot = dict(model, specifications={**model["specifications"], **(row.task_specs or {})})
    check = check_monitor(raw.item_name, raw.brand_raw, snapshot, index[compact(model["brand_code"])])
    if row.match_status == "disputed" and not check.conflict:
        check = Check(row.dispute_reason or "原有争议仍需人工复核", check.hint)
    return model["model_code"], check


def _shortlist(raw, catalog, index=None):
    title = raw.item_name or ""
    if not title.strip() or accessory(title):
        return []
    if index is None:
        index = code_index(catalog.values())
    result = []
    attrs = title_specs(title)
    brand, title_key = compact(raw.brand_raw), compact(title)
    for m in catalog.values():
        brands = {compact(m["brand_code"]), compact(m["brand"])} - {""}
        brand_ok = brand in brands if brand else any(len(b) >= 2 and b in title_key for b in brands)
        if not brand_ok:
            continue
        check = check_monitor(title, brand, m, index[compact(m["brand_code"])], attrs)
        if check.conflict:
            continue
        exact = bool(explicit_name(m, title))
        # An explicitly named edition with multiple modes can still be useful as a read-only lead.
        if check.hint and not (exact and any(term in title for term in ("双模", "超频", "原生"))):
            continue
        if exact or check.agreement >= 2:
            result.append((int(exact), check.agreement, m))
    return sorted(result, key=lambda v: (-v[0], -v[1], v[2]["id"]))


def suggest(row, raw, catalog, catalog_digest, index=None):
    title = raw.item_name or ""
    if index is None:
        index = code_index(catalog.values())
    previous, check = _previous(row, raw, catalog, index)
    reason = check.conflict
    pool = _shortlist(raw, catalog, index)
    candidates = [entry[2] for entry in pool]
    choices = []
    for model in candidates[:3]:
        issue = confirmation_problem({"title": title, "brand": raw.brand_raw}, candidates, model["id"], title, index)
        choices.append(dict(id=model["id"], code=model["model_code"], brand=model["brand"],
                            evidence=explicit_name(model, title),
                            specs=model["specifications"], issue=issue))
    if not choices and not reason and not previous:
        reason = "疑似配件，请核对商品类型" if accessory(title) else "缺少可区分的型号或规格，请人工检索"
    return dict(id=row.id, title=title, status=row.match_status, source=row.match_source,
                previous=previous, conflict=reason, hint=check.hint, market=raw.country_code, month=raw.month,
                version=_version(row, raw, catalog_digest), brand=raw.brand_raw,
                attributes={k: sorted(v) for k,v in title_specs(title).items()},
                choices=choices)


def review_page(db, user, job_id, scope, page):
    _scope(db, user, job_id)
    q = db.query(MatchResult, RawDataRecord).join(RawDataRecord, RawDataRecord.id == MatchResult.raw_data_id).filter(
        MatchResult.clean_job_id == job_id, MatchResult.is_disabled == 0)
    if scope == "pending":
        q = q.filter(MatchResult.match_status.in_(PENDING))
    else:
        q = q.filter(MatchResult.match_source.in_(SOURCES),
                     MatchResult.match_status.in_(("matched", "url_matched", "disputed")))
    total = q.count()
    rows = q.order_by((MatchResult.match_status == "disputed").desc(), RawDataRecord.sales_amount.desc(), MatchResult.id).offset((page-1)*10).limit(10).all()
    catalog = _catalog(db) if rows else {}
    # Materialise input before releasing the connection for rule checks.
    for row, raw in rows:
        db.expunge(row)
        if raw in db:
            db.expunge(raw)
    db.rollback()
    digest = _digest(catalog)
    index = code_index(catalog.values())
    return {"total": total, "items": [suggest(row, raw, catalog, digest, index) for row,raw in rows]}


def apply_review(db, user, job_id, body):
    from app.api.match_api import _snapshot_prev_state, _run_post_confirm_hooks
    _scope(db, user, job_id)
    uid = user.id
    lock_idle_clean_jobs(db, [job_id])
    _scope(db, db.get(User, uid, populate_existing=True), job_id)
    row = db.query(MatchResult).filter_by(clean_job_id=job_id, id=body.match_id, is_disabled=0).populate_existing().with_for_update().first()
    if not row or (body.action != "undo" and row.match_status not in PENDING and not _history(row)):
        raise HTTPException(409, "商品状态已变化，请刷新建议")
    raw = db.query(RawDataRecord).filter_by(id=row.raw_data_id).populate_existing().with_for_update().first()
    catalog = _catalog(db)
    digest = _digest(catalog)
    if not raw or _version(row, raw, digest) != body.version:
        raise HTTPException(409, "商品、历史或型号库已变化，请重新核验")
    if body.action == "undo":
        if not (row.review_note or "").startswith(f"显示器辅助复核 · 操作人 {uid} ·"):
            raise HTTPException(409, "该操作已被更新，不能撤销")
        from app.api.match_api import revert_match
        result = revert_match(row.id, db=db, current_user=user)
        return {"id": row.id, "status": result.match_status}
    index = code_index(catalog.values())
    previous, check = _previous(row, raw, catalog, index)
    _snapshot_prev_state(row)
    if body.action == "dispute":
        if not previous or row.match_status == "disputed":
            raise HTTPException(409, "仅可将未复核的历史结果转入争议")
        row.match_status = "disputed"
        row.dispute_reason = check.conflict or check.hint or "分析师要求复核历史匹配"
    else:
        if previous and row.match_status != "disputed":
            raise HTTPException(409, "请先转入争议复核")
        candidates = [x[2] for x in _shortlist(raw, catalog, index)]
        if body.model_id not in {m["id"] for m in candidates[:3]}:
            raise HTTPException(422, "不可选用此型号")
        issue = confirmation_problem({"title":raw.item_name, "brand":raw.brand_raw}, candidates, body.model_id, raw.item_name, index)
        if issue:
            raise HTTPException(422, issue)
        model = db.get(ModelRecord, body.model_id)
        row.model_id = model.id
        row.task_specs = None
        row.match_status = "confirmed" if model_spec_states(db, [model])[model.id]["attributes_complete"] else "model_pending"
        row.match_source = "monitor_assist"
        row.dispute_reason = None
        row.price_flag = row.price_ref = None
        db.query(MatchResultAttr).filter_by(match_result_id=row.id).delete(synchronize_session=False)
    row.matched_by = "manual"
    row.reviewed_at = datetime.utcnow()
    row.review_note = f"显示器辅助复核 · 操作人 {uid} · {body.action} · 原型号 {previous or '无'}"[:490]
    if row.match_status == "confirmed":
        _run_post_confirm_hooks(db, [row.id])
    touch_clean_job(db, job_id)
    db.flush()
    db.refresh(row)
    result = dict(id=row.id, status=row.match_status, version=_version(row, raw, digest))
    db.commit()
    return result
