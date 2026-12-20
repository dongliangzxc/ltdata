"""
规则引擎管理 API
- /api/rules/noise-words     干扰词库
- /api/rules/brand-aliases   品牌写法库
- /api/rules/match-rules     显式匹配规则
- /api/rules/filtered-items  干扰项存档（含恢复）
- /api/rules/attr-rules      属性关键词规则（含 P10 批量导入）
"""
import io
import math
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing import Annotated
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.core.auth_deps import get_current_user
from app.core.permissions import visible_category_codes, user_has_permission, PERMISSION_PROCESSING_WORKBENCH
from app.models.database import get_db
from app.services.review_search import apply_ranges, contains_any, field_keywords
from app.services.currency_service import build_rate_map, currency_amounts
from app.models.schemas import (
    NoiseWord, FilteredItem, BrandAlias, MatchRule, CleanJobRecord,
    AttrRule, MatchResultAttr, MatchResult,
    RawDataRecord, CleanedDataRecord, ModelRecord,
    AttrRuleIn, AttrRuleOut,
    Category, InterventionRule, InterventionRuleIn,
    InterventionRulePatch, InterferenceLink,
    User,
)
from app.services.import_helper import save_tmp_file, read_columns, find_best_template, col_fingerprint
from app.utils.time_utils import format_beijing_datetime
from app.services.rawdata_cache import invalidate_rawdata_cache
from app.services.clean_task_queue import lock_idle_clean_jobs
from app.services.matcher import run_match
from app.services.sales_condition import validate_sales_condition, sales_condition_summary

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "./uploads")

router = APIRouter(prefix="/api/rules", tags=["rules"])


def _visible_rule_category_codes(db: Session, current_user: User) -> set[str] | None:
    if getattr(current_user, "is_admin", 0) == 1:
        return None
    if not getattr(current_user, "category_permissions", None):
        return None
    all_codes = [code for code, in db.query(Category.code).order_by(Category.sort_order, Category.name).all()]
    if not all_codes:
        return None
    return set(visible_category_codes(current_user, all_codes))


def _ensure_rule_category_visible(db: Session, current_user: User, category_code: str | None) -> None:
    if not category_code:
        return
    visible_codes = _visible_rule_category_codes(db, current_user)
    if visible_codes is not None and category_code not in visible_codes:
        raise HTTPException(status_code=403, detail="无权限访问该品类")


def _filter_rule_category(query, model, db: Session, current_user: User):
    visible_codes = _visible_rule_category_codes(db, current_user)
    if visible_codes is None:
        return query
    return query.filter(model.category_code.in_(visible_codes))


class _BulkDeleteIn(BaseModel):
    category_code: str


ALLOWED_PRICE_OPS = {"gt", "gte", "lt", "lte", "between"}
ALLOWED_CONDITION_KEYS = {
    "sales_qty",
    "brand_in",
    "shop_name_in",
    "item_name_contains_any",
    "item_name_not_contains_any",
    "category_name_contains_any",
    "reference_price",
}


def _clean_string_list(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise HTTPException(400, "条件值必须是数组")
    return [str(item).strip() for item in value if str(item).strip()]


def _parse_price_number(value: object) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise HTTPException(400, "reference_price 数值必须是有效数字")
    if not math.isfinite(number):
        raise HTTPException(400, "reference_price 数值必须是有效数字")
    return number


def _validate_intervention_conditions(conditions: dict) -> dict:
    if not isinstance(conditions, dict):
        raise HTTPException(400, "conditions 必须是对象")

    unknown_keys = [key for key in conditions if key not in ALLOWED_CONDITION_KEYS]
    if unknown_keys:
        raise HTTPException(400, f"不支持的干预条件: {unknown_keys[0]}")

    cleaned: dict = {}
    for key in (
        "brand_in",
        "shop_name_in",
        "item_name_contains_any",
        "item_name_not_contains_any",
        "category_name_contains_any",
    ):
        values = _clean_string_list(conditions.get(key))
        if values:
            cleaned[key] = values

    price = conditions.get("reference_price")
    if price:
        if not isinstance(price, dict):
            raise HTTPException(400, "reference_price 必须是对象")
        op = price.get("op")
        if op not in ALLOWED_PRICE_OPS:
            raise HTTPException(400, "reference_price op 必须是 gt/gte/lt/lte/between")
        if op == "between":
            if price.get("min") is None or price.get("max") is None:
                raise HTTPException(400, "reference_price between 必须包含 min 和 max")
            min_price = _parse_price_number(price["min"])
            max_price = _parse_price_number(price["max"])
            if min_price > max_price:
                raise HTTPException(400, "reference_price between 最低价不能大于最高价")
            cleaned["reference_price"] = {"op": op, "min": min_price, "max": max_price}
        else:
            if price.get("value") is None:
                raise HTTPException(400, "reference_price 比较必须包含 value")
            cleaned["reference_price"] = {"op": op, "value": _parse_price_number(price["value"])}

    if "sales_qty" in conditions:
        try:
            cleaned["sales_qty"] = validate_sales_condition(conditions["sales_qty"])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    if not cleaned:
        raise HTTPException(400, "至少填写一个干预条件")
    return cleaned


def _validate_intervention_rule_payload(body: InterventionRuleIn | InterventionRulePatch, db: Session) -> dict:
    values = body.model_dump(exclude_unset=True)
    if "category_code" in values:
        values["category_code"] = (values["category_code"] or "").strip()
        if not values["category_code"]:
            raise HTTPException(400, "category_code 不能为空")
        if not db.query(Category).filter(Category.code == values["category_code"]).first():
            raise HTTPException(400, f"品类码 {values['category_code']} 不存在")
    if "name" in values:
        values["name"] = (values["name"] or "").strip()
        if not values["name"]:
            raise HTTPException(400, "规则名称不能为空")
    if "action" in values and values["action"] not in ("filter", "allow"):
        raise HTTPException(400, "action 必须是 filter 或 allow")
    if "is_active" in values and values["is_active"] not in (0, 1):
        raise HTTPException(400, "is_active 必须是 0 或 1")
    if "conditions" in values:
        values["conditions"] = _validate_intervention_conditions(values["conditions"])
    return values


def _intervention_condition_summary(conditions: dict) -> str:
    parts = []
    if conditions.get("brand_in"):
        parts.append(f"入库品牌 in [{', '.join(conditions['brand_in'])}]")
    if conditions.get("shop_name_in"):
        parts.append(f"店铺名称 in [{', '.join(conditions['shop_name_in'])}]")
    if conditions.get("item_name_contains_any"):
        parts.append(f"商品名称包含 [{', '.join(conditions['item_name_contains_any'])}]")
    if conditions.get("item_name_not_contains_any"):
        parts.append(f"商品名称不包含 [{', '.join(conditions['item_name_not_contains_any'])}]")
    if conditions.get("category_name_contains_any"):
        parts.append(f"类目名称包含 [{', '.join(conditions['category_name_contains_any'])}]")
    price = conditions.get("reference_price")
    if price:
        op_label = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "between": "区间"}[price["op"]]
        if price["op"] == "between":
            parts.append(f"参考价格 {price['min']} - {price['max']}")
        else:
            parts.append(f"参考价格 {op_label} {price['value']:g}")
    if "sales_qty" in conditions:
        parts.append(sales_condition_summary(conditions["sales_qty"]))
    return " 且 ".join(parts)


def _intervention_rule_to_dict(rule: InterventionRule) -> dict:
    return {
        "id": rule.id,
        "name": rule.name,
        "category_code": rule.category_code,
        "action": rule.action,
        "priority": rule.priority,
        "conditions": rule.conditions,
        "summary": _intervention_condition_summary(rule.conditions or {}),
        "is_active": rule.is_active,
        "created_at": format_beijing_datetime(rule.created_at),
        "updated_at": format_beijing_datetime(rule.updated_at),
    }


def _require_intervention_permission(current_user: User = Depends(get_current_user)) -> None:
    if not user_has_permission(current_user, PERMISSION_PROCESSING_WORKBENCH):
        raise HTTPException(403, "无权限访问处理工作台")


@router.get("/intervention-rules", dependencies=[Depends(_require_intervention_permission)])
def list_intervention_rules(
    category_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, category_code)
    q = db.query(InterventionRule).order_by(InterventionRule.priority, InterventionRule.id)
    q = _filter_rule_category(q, InterventionRule, db, current_user)
    if category_code:
        q = q.filter(InterventionRule.category_code == category_code)
    return [_intervention_rule_to_dict(rule) for rule in q.all()]


@router.get("/intervention-rules/category-count", dependencies=[Depends(_require_intervention_permission)])
def intervention_rule_category_count(
    category_code: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, category_code)
    count = db.query(InterventionRule).filter(InterventionRule.category_code == category_code).count()
    return {"category_code": category_code, "count": count}


@router.post("/intervention-rules/bulk-delete", dependencies=[Depends(_require_intervention_permission)])
def bulk_delete_intervention_rules(
    payload: _BulkDeleteIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, payload.category_code)
    deleted = db.query(InterventionRule).filter(
        InterventionRule.category_code == payload.category_code
    ).delete(synchronize_session=False)
    db.commit()
    return {"category_code": payload.category_code, "deleted": deleted}


@router.post("/intervention-rules", status_code=201, dependencies=[Depends(_require_intervention_permission)])
def create_intervention_rule(
    body: InterventionRuleIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, body.category_code)
    values = _validate_intervention_rule_payload(body, db)
    if "category_code" not in values or not values["category_code"]:
        raise HTTPException(400, "category_code 不能为空")
    rule = InterventionRule(**values)
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return _intervention_rule_to_dict(rule)


@router.patch("/intervention-rules/{rule_id}", dependencies=[Depends(_require_intervention_permission)])
def update_intervention_rule(
    rule_id: int,
    body: InterventionRulePatch,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rule = db.query(InterventionRule).filter(InterventionRule.id == rule_id).first()
    if not rule:
        raise HTTPException(404, "干预规则不存在")
    _ensure_rule_category_visible(db, current_user, rule.category_code)
    values = _validate_intervention_rule_payload(body, db)
    if "category_code" in values:
        _ensure_rule_category_visible(db, current_user, values["category_code"])
    for field, value in values.items():
        setattr(rule, field, value)
    db.commit()
    db.refresh(rule)
    return _intervention_rule_to_dict(rule)


@router.delete("/intervention-rules/{rule_id}", status_code=204, dependencies=[Depends(_require_intervention_permission)])
def delete_intervention_rule(
    rule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rule = db.query(InterventionRule).filter(InterventionRule.id == rule_id).first()
    if not rule:
        raise HTTPException(404, "干预规则不存在")
    _ensure_rule_category_visible(db, current_user, rule.category_code)
    db.delete(rule)
    db.commit()


# ═══════════════════════════════════════════════════════════
# 干扰链接库（按品类生效）
# ═══════════════════════════════════════════════════════════

def _resolve_link_category_code(db: Session, raw_value: object) -> str | None:
    """把 Excel 中的品类值（品类码或品类名称）解析为品类码；无法识别返回 None。"""
    raw = str(raw_value or "").strip()
    if not raw or raw.lower() in ("nan", "none"):
        return None
    cat = db.query(Category).filter(Category.code == raw).first()
    if cat:
        return cat.code
    cat = db.query(Category).filter(Category.name == raw).first()
    if cat:
        return cat.code
    return None


def _interference_link_to_dict(db: Session, link: InterferenceLink) -> dict:
    category_name = None
    if link.category_code:
        cat = db.query(Category).filter(Category.code == link.category_code).first()
        category_name = cat.name if cat else None
    return {
        "id": link.id,
        "url": link.url,
        "category_code": link.category_code,
        "category_name": category_name,
        "remark": link.remark,
        "created_by": link.created_by,
        "created_at": format_beijing_datetime(link.created_at),
    }


@router.get("/interference-links")
def list_interference_links(
    keyword: Optional[str] = Query(None),
    category_code: Optional[str] = Query(None),
    created_by: Optional[str] = Query(None),
    imported_at: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=2000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = _filter_rule_category(db.query(InterferenceLink), InterferenceLink, db, current_user)
    if keyword:
        q = q.filter(InterferenceLink.url.ilike(f"%{keyword}%"))
    if category_code:
        _ensure_rule_category_visible(db, current_user, category_code)
        q = q.filter(InterferenceLink.category_code == category_code)
    if created_by and created_by.strip():
        q = q.filter(InterferenceLink.created_by == created_by.strip())
    if imported_at:
        try:
            local_time = datetime.strptime(imported_at, "%Y-%m-%d %H:%M:%S")
            if local_time.strftime("%Y-%m-%d %H:%M:%S") != imported_at:
                raise ValueError()
            start = local_time - timedelta(hours=8)
            end = start + timedelta(seconds=1)
        except (ValueError, OverflowError):
            raise HTTPException(422, "导入时间请使用北京时间 YYYY-MM-DD HH:mm:ss")
        q = q.filter(InterferenceLink.created_at >= start, InterferenceLink.created_at < end)
    total = q.count()
    rows = (
        q.order_by(InterferenceLink.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_interference_link_to_dict(db, row) for row in rows],
    }


@router.get("/interference-links/category-count")
def interference_link_category_count(
    category_code: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, category_code)
    count = db.query(InterferenceLink).filter(InterferenceLink.category_code == category_code).count()
    return {"category_code": category_code, "count": count}


@router.post("/interference-links/bulk-delete")
def bulk_delete_interference_links(
    payload: _BulkDeleteIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, payload.category_code)
    deleted = db.query(InterferenceLink).filter(
        InterferenceLink.category_code == payload.category_code
    ).delete(synchronize_session=False)
    db.commit()
    invalidate_rawdata_cache()
    return {"category_code": payload.category_code, "deleted": deleted}


class _DeleteSelectedInterferenceLinksIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[Annotated[StrictInt, Field(gt=0)]] = Field(min_length=1, max_length=2000)


@router.post("/interference-links/delete-selected")
def delete_selected_interference_links(
    payload: _DeleteSelectedInterferenceLinksIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ids = set(payload.ids)
    rows = db.query(InterferenceLink).filter(InterferenceLink.id.in_(ids)).with_for_update().all()
    for category in {row.category_code for row in rows}:
        _ensure_rule_category_visible(db, current_user, category)
    if len(rows) != len(ids):
        raise HTTPException(409, "部分链接已不存在，请刷新列表后重新选择；本次未删除任何记录")
    deleted = db.query(InterferenceLink).filter(InterferenceLink.id.in_(ids)).delete(synchronize_session=False)
    if deleted != len(ids):
        db.rollback()
        raise HTTPException(409, "链接数据已变化，请刷新后重试；本次未删除任何记录")
    db.commit()
    invalidate_rawdata_cache()
    return {"deleted": deleted}


@router.post("/interference-links/import")
def import_interference_links(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """批量导入干扰链接。Excel/CSV 需包含「链接」「品类」列，可选「备注」列（品类必填）。"""
    if not file.filename.lower().endswith((".xlsx", ".xls", ".csv")):
        raise HTTPException(400, "只支持 .xlsx / .xls / .csv 格式文件")
    content = file.file.read()
    try:
        if file.filename.lower().endswith(".csv"):
            df = pd.read_csv(io.BytesIO(content), dtype=str, encoding="utf-8-sig")
        else:
            df = pd.read_excel(io.BytesIO(content), dtype=str)
    except Exception as e:
        raise HTTPException(422, f"读取文件失败: {e}")
    df.columns = [str(c).strip() for c in df.columns]

    url_col = next(
        (c for c in df.columns if c in ("链接", "链接地址", "商品链接", "url", "URL", "link", "Link")),
        None,
    )
    if url_col is None:
        raise HTTPException(400, "未找到「链接」列，请使用列名：链接")
    category_col = next(
        (c for c in df.columns if c in ("品类", "品类码", "category", "category_code")),
        None,
    )
    if category_col is None:
        raise HTTPException(400, "未找到「品类」列，品类为必填，请使用列名：品类")
    remark_col = next((c for c in df.columns if c in ("备注", "remark", "说明")), None)

    # 在写入任何一行前核对整份文件的品类权限，避免混合品类文件部分写入。
    for raw_cat in df[category_col].dropna().unique():
        resolved = _resolve_link_category_code(db, raw_cat)
        if resolved:
            _ensure_rule_category_visible(db, current_user, resolved)

    existing = {row.url for row in db.query(InterferenceLink).all()}
    imported = 0
    skipped = 0
    errors = []
    for i, row in df.iterrows():
        raw_url = row.get(url_col)
        url = str(raw_url or "").strip()
        if not url or url.lower() in ("nan", "none"):
            skipped += 1
            continue
        if url in existing:
            skipped += 1
            continue

        raw_cat = str(row.get(category_col) or "").strip()
        if not raw_cat or raw_cat.lower() in ("nan", "none"):
            errors.append(f"Row {i + 2}: 品类不能为空，已跳过")
            skipped += 1
            continue
        category_code = _resolve_link_category_code(db, raw_cat)
        if category_code is None:
            errors.append(f"Row {i + 2}: 无法识别品类「{raw_cat}」，已跳过")
            skipped += 1
            continue

        remark = None
        if remark_col is not None:
            remark = str(row.get(remark_col) or "").strip() or None
        db.add(InterferenceLink(
            url=url,
            category_code=category_code,
            remark=remark,
            created_by=current_user.username,
        ))
        existing.add(url)
        imported += 1

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(400, "部分链接写入失败（可能超长或重复），已回滚")
    invalidate_rawdata_cache()
    return {"imported": imported, "skipped": skipped, "errors": errors}


@router.delete("/interference-links/{link_id}", status_code=204)
def delete_interference_link(
    link_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    link = db.query(InterferenceLink).filter(InterferenceLink.id == link_id).first()
    if not link:
        raise HTTPException(404, "干扰链接不存在")
    _ensure_rule_category_visible(db, current_user, link.category_code)
    db.delete(link)
    db.commit()
    invalidate_rawdata_cache()


@router.get("/interference-links/template")
def download_interference_link_template():
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "链接"
    sheet.append(["链接", "品类", "备注"])
    sheet.append(["https://item.jd.com/100123456.html", "tv", "示例备注（品类必填）"])
    output = io.BytesIO()
    workbook.save(output)
    quoted_filename = quote("干扰链接库导入模板.xlsx")
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quoted_filename}"}
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


# ═══════════════════════════════════════════════════════════
# 干扰词库
# ═══════════════════════════════════════════════════════════

class NoiseWordIn(BaseModel):
    keyword: str
    match_field: str = "item_name"  # item_name / shop_name / brand_raw
    category_code: Optional[str] = None


@router.get("/noise-words")
def list_noise_words(
    category_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, category_code)
    q = db.query(NoiseWord).order_by(NoiseWord.created_at.desc())
    q = _filter_rule_category(q, NoiseWord, db, current_user)
    if category_code:
        q = q.filter(NoiseWord.category_code == category_code)
    rows = q.all()
    return [
        {
            "id": r.id,
            "keyword": r.keyword,
            "match_field": r.match_field,
            "is_active": r.is_active,
            "created_at": format_beijing_datetime(r.created_at),
            "category_code": r.category_code,
        }
        for r in rows
    ]


@router.post("/noise-words", status_code=201)
def create_noise_word(
    body: NoiseWordIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, body.category_code)
    if body.match_field not in ("item_name", "shop_name", "brand_raw"):
        raise HTTPException(400, "match_field 必须是 item_name / shop_name / brand_raw")
    existing = db.query(NoiseWord).filter(
        NoiseWord.keyword == body.keyword, NoiseWord.match_field == body.match_field
    ).first()
    if existing:
        raise HTTPException(400, "该关键词已存在")
    row = NoiseWord(
        keyword=body.keyword,
        match_field=body.match_field,
        category_code=body.category_code or None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "keyword": row.keyword, "match_field": row.match_field, "is_active": row.is_active}


@router.patch("/noise-words/{nw_id}")
def toggle_noise_word(
    nw_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    row = db.query(NoiseWord).filter(NoiseWord.id == nw_id).first()
    if not row:
        raise HTTPException(404, "干扰词不存在")
    _ensure_rule_category_visible(db, current_user, row.category_code)
    row.is_active = 0 if row.is_active else 1
    db.commit()
    return {"id": row.id, "is_active": row.is_active}


@router.delete("/noise-words/{nw_id}", status_code=204)
def delete_noise_word(
    nw_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    row = db.query(NoiseWord).filter(NoiseWord.id == nw_id).first()
    if not row:
        raise HTTPException(404, "干扰词不存在")
    _ensure_rule_category_visible(db, current_user, row.category_code)
    db.delete(row)
    db.commit()


# ═══════════════════════════════════════════════════════════
# 品牌写法库
# ═══════════════════════════════════════════════════════════

class BrandAliasIn(BaseModel):
    alias_name: str
    brand_code: str


@router.get("/brand-aliases")
def list_brand_aliases(db: Session = Depends(get_db)):
    rows = db.query(BrandAlias).order_by(BrandAlias.alias_name).all()
    return [
        {"id": r.id, "alias_name": r.alias_name, "brand_code": r.brand_code,
         "is_active": r.is_active, "created_at": format_beijing_datetime(r.created_at)}
        for r in rows
    ]


@router.post("/brand-aliases", status_code=201)
def create_brand_alias(body: BrandAliasIn, db: Session = Depends(get_db)):
    if db.query(BrandAlias).filter(BrandAlias.alias_name == body.alias_name).first():
        raise HTTPException(400, "该写法已存在")
    row = BrandAlias(alias_name=body.alias_name.strip(), brand_code=body.brand_code.strip().upper())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "alias_name": row.alias_name, "brand_code": row.brand_code}


@router.post("/brand-aliases/import")
def import_brand_aliases(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Excel 批量导入，需两列：alias_name / brand_code"""
    try:
        df = pd.read_excel(file.file, dtype=str)
    except Exception as e:
        raise HTTPException(400, f"Excel 解析失败：{e}")

    df.columns = [c.strip().lower() for c in df.columns]
    if "alias_name" not in df.columns or "brand_code" not in df.columns:
        raise HTTPException(400, "Excel 必须包含列：alias_name、brand_code")

    imported, skipped = 0, 0
    for _, row in df.iterrows():
        alias = str(row["alias_name"]).strip()
        brand = str(row["brand_code"]).strip().upper()
        if not alias or not brand:
            skipped += 1
            continue
        existing = db.query(BrandAlias).filter(BrandAlias.alias_name == alias).first()
        if existing:
            existing.brand_code = brand  # 已存在则更新
        else:
            db.add(BrandAlias(alias_name=alias, brand_code=brand))
        imported += 1

    db.commit()
    return {"imported": imported, "skipped": skipped}


@router.delete("/brand-aliases/{ba_id}", status_code=204)
def delete_brand_alias(ba_id: int, db: Session = Depends(get_db)):
    row = db.query(BrandAlias).filter(BrandAlias.id == ba_id).first()
    if not row:
        raise HTTPException(404, "品牌写法不存在")
    db.delete(row)
    db.commit()


# ═══════════════════════════════════════════════════════════
# 显式匹配规则
# ═══════════════════════════════════════════════════════════

class MatchRuleIn(BaseModel):
    keyword: str
    match_type: str = "contains"  # contains / exact
    model_id: int
    priority: int = 100


class MatchRuleUpdate(BaseModel):
    keyword: Optional[str] = None
    match_type: Optional[str] = None
    model_id: Optional[int] = None
    priority: Optional[int] = None
    is_active: Optional[int] = None


@router.get("/match-rules")
def list_match_rules(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(MatchRule, ModelRecord).join(
        ModelRecord, MatchRule.model_id == ModelRecord.id
    )
    visible_codes = _visible_rule_category_codes(db, current_user)
    if visible_codes is not None:
        q = q.filter(ModelRecord.category_code.in_(visible_codes))
    rows = q.order_by(MatchRule.priority).all()
    return [
        {
            "id": mr.id, "keyword": mr.keyword, "match_type": mr.match_type,
            "model_id": mr.model_id, "priority": mr.priority, "is_active": mr.is_active,
            "brand_code": m.brand_code, "model_code": m.model_code,
            "model_name": m.model_name, "created_at": format_beijing_datetime(mr.created_at),
        }
        for mr, m in rows
    ]


@router.post("/match-rules", status_code=201)
def create_match_rule(
    body: MatchRuleIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if body.match_type not in ("contains", "exact"):
        raise HTTPException(400, "match_type 必须是 contains 或 exact")
    model = db.query(ModelRecord).filter(ModelRecord.id == body.model_id).first()
    if not model:
        raise HTTPException(404, "型号不存在")
    _ensure_rule_category_visible(db, current_user, model.category_code)
    if db.query(MatchRule).filter(MatchRule.keyword == body.keyword).first():
        raise HTTPException(400, "该关键词规则已存在")
    row = MatchRule(
        keyword=body.keyword.strip(),
        match_type=body.match_type,
        model_id=body.model_id,
        priority=body.priority,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "keyword": row.keyword, "match_type": row.match_type,
            "model_id": row.model_id, "priority": row.priority}


@router.patch("/match-rules/{rule_id}")
def update_match_rule(
    rule_id: int,
    body: MatchRuleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    row = db.query(MatchRule).filter(MatchRule.id == rule_id).first()
    if not row:
        raise HTTPException(404, "规则不存在")
    current_model = db.query(ModelRecord).filter(ModelRecord.id == row.model_id).first()
    if current_model:
        _ensure_rule_category_visible(db, current_user, current_model.category_code)
    if body.keyword is not None:
        row.keyword = body.keyword.strip()
    if body.match_type is not None:
        if body.match_type not in ("contains", "exact"):
            raise HTTPException(400, "match_type 必须是 contains 或 exact")
        row.match_type = body.match_type
    if body.model_id is not None:
        model = db.query(ModelRecord).filter(ModelRecord.id == body.model_id).first()
        if not model:
            raise HTTPException(404, "型号不存在")
        _ensure_rule_category_visible(db, current_user, model.category_code)
        row.model_id = body.model_id
    if body.priority is not None:
        row.priority = body.priority
    if body.is_active is not None:
        row.is_active = body.is_active
    db.commit()
    return {"id": row.id, "keyword": row.keyword, "priority": row.priority, "is_active": row.is_active}


@router.delete("/match-rules/{rule_id}", status_code=204)
def delete_match_rule(
    rule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    row = db.query(MatchRule).filter(MatchRule.id == rule_id).first()
    if not row:
        raise HTTPException(404, "规则不存在")
    model = db.query(ModelRecord).filter(ModelRecord.id == row.model_id).first()
    if model:
        _ensure_rule_category_visible(db, current_user, model.category_code)
    db.delete(row)
    db.commit()


# ═══════════════════════════════════════════════════════════
# 干扰项存档
# ═══════════════════════════════════════════════════════════

def _filter_visible_filtered_items(query, db: Session, current_user: User):
    if not user_has_permission(current_user, PERMISSION_PROCESSING_WORKBENCH):
        raise HTTPException(403, "无权限访问该功能")
    visible_codes = _visible_rule_category_codes(db, current_user)
    if visible_codes is None:
        return query
    visible_jobs = db.query(CleanJobRecord.id).filter(or_(
        CleanJobRecord.category_code.in_(visible_codes),
        CleanJobRecord.dispatch_category_code.in_(visible_codes),
        and_(CleanJobRecord.category_code.is_(None), CleanJobRecord.dispatch_category_code.is_(None)),
    ))
    return query.filter(FilteredItem.clean_job_id.in_(visible_jobs))


@router.get("/filtered-items")
def list_filtered_items(
    clean_job_id: Optional[int] = Query(None),
    keyword: Optional[str] = Query(None),
    reason_keyword: Optional[str] = Query(None, max_length=500),
    search_filters: Optional[str] = None,
    price_min: Optional[float] = Query(None, ge=0),
    price_max: Optional[float] = Query(None, ge=0),
    sales_min: Optional[int] = Query(None, ge=0),
    sales_max: Optional[int] = Query(None, ge=0),
    search_by: str = Query("item_name"),
    sort_by: str = Query("default"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = (
        db.query(FilteredItem, RawDataRecord)
        .join(RawDataRecord, FilteredItem.raw_data_id == RawDataRecord.id)
        .filter(FilteredItem.is_recovered == 0)
    )
    if clean_job_id:
        q = q.filter(FilteredItem.clean_job_id == clean_job_id)
    q = _filter_visible_filtered_items(q, db, current_user)

    search_columns = {
        "item_name": RawDataRecord.item_name,
        "brand_raw": RawDataRecord.brand_raw,
        "item_id": RawDataRecord.item_id,
        "matched_reason": FilteredItem.matched_reason,
    }
    fields = field_keywords(set(search_columns), search_by, keyword, search_filters)
    for field, value in fields.items():
        q = q.filter(contains_any([search_columns[field]], value))
    q = apply_ranges(q, dict(price_min=price_min, price_max=price_max, sales_min=sales_min, sales_max=sales_max))

    # Search the historical reason snapshot literally; %, _ and / are text.
    reason = (reason_keyword or "").strip()
    if reason:
        q = q.filter(FilteredItem.matched_reason.contains(reason, autoescape=True))

    total, total_sales_qty = q.with_entities(
        func.count(FilteredItem.id), func.coalesce(func.sum(RawDataRecord.sales_qty), 0),
    ).one()
    # Sort the entire search result before paging; preserve legacy default order.
    # Archive time is the filtering time, not a match-processing timestamp.
    sort_columns = {
        "item_name": RawDataRecord.item_name,
        "sales_qty": RawDataRecord.sales_qty,
        "sales_amount": RawDataRecord.sales_amount,
        "price": RawDataRecord.price,
        "updated_at": FilteredItem.created_at,
    }
    field, _, direction = sort_by.rpartition("_")
    column = sort_columns.get(field)
    ordering = [FilteredItem.id.desc()]
    if column is not None and direction in {"asc", "desc"}:
        value_order = column.asc() if direction == "asc" else column.desc()
        ordering = [column.is_(None).asc(), value_order, FilteredItem.id.desc()]
    rows = q.order_by(*ordering).offset((page - 1) * page_size).limit(page_size).all()
    rates = build_rate_map(db)

    items = [
        {
            "id": fi.id,
            "raw_data_id": fi.raw_data_id,
            "clean_job_id": fi.clean_job_id,
            "matched_keyword": fi.matched_keyword,
            "intervention_rule_id": fi.intervention_rule_id,
            "intervention_rule_name": fi.intervention_rule_name,
            "matched_reason": fi.matched_reason,
            "item_name": rd.item_name,
            "item_url": rd.item_url,
            "item_image": rd.item_image,
            "brand_raw": rd.brand_raw,
            "shop_name": rd.shop_name,
            "platform": rd.platform,
            "item_id": rd.item_id,
            "country_code": rd.country_code,
            **currency_amounts(rd, rates),
            "price": float(rd.price) if rd.price is not None else None,
            "price_raw": rd.price_raw,
            "sales_qty": rd.sales_qty,
            "sales_amount": float(rd.sales_amount) if rd.sales_amount is not None else None,
            "created_at": format_beijing_datetime(fi.created_at),
        }
        for fi, rd in rows
    ]
    return {"total": total, "total_sales_qty": int(total_sales_qty),
            "page": page, "page_size": page_size, "items": items}


def _recover_one(fi: FilteredItem, db: Session) -> None:
    """Restore the cleaned row once; the caller matches all restored gaps atomically."""
    raw = db.query(RawDataRecord).filter(RawDataRecord.id == fi.raw_data_id).first()
    if not raw:
        raise HTTPException(404, f"raw_data_id={fi.raw_data_id} 不存在")

    existing = db.query(CleanedDataRecord).filter_by(
        clean_job_id=fi.clean_job_id, raw_data_id=raw.id,
    ).first()
    if existing:
        existing.is_recovered = 1
        fi.is_recovered = 1
        fi.recovered_at = datetime.utcnow()
        return
    from app.services.data_cleaner import _load_brand_alias_map
    aliases = _load_brand_alias_map(db)
    brand_std = aliases.get((raw.brand_raw or "").upper()) or raw.brand_std or raw.brand_raw
    db.add(CleanedDataRecord(
        raw_data_id=raw.id,
        clean_job_id=fi.clean_job_id,
        country_code=raw.country_code,
        platform=raw.platform,
        month=raw.month,
        week=raw.week,
        week_of_month=raw.week_of_month,
        category_lv0=raw.category_lv0,
        category_lv1=raw.category_lv1,
        category_lv2=raw.category_lv2,
        category_lv3=raw.category_lv3,
        category_lv4=raw.category_lv4,
        category_lv5=raw.category_lv5,
        item_id=raw.item_id,
        item_url=raw.item_url,
        item_name=raw.item_name,
        item_image=raw.item_image,
        ref_price=raw.ref_price,
        brand_raw=raw.brand_raw,
        shop_name=raw.shop_name,
        sales_qty=raw.sales_qty,
        sales_amount=raw.sales_amount,
        price=raw.price,
        brand_std=brand_std,
        model_std=raw.model_std,
        calc_price=(round(float(raw.sales_amount) / int(raw.sales_qty), 2)
                    if raw.sales_amount is not None and raw.sales_qty is not None and raw.sales_qty > 0 else None),
        corrected_sales_qty=raw.sales_qty,
        corrected_sales_amount=raw.sales_amount,
        is_recovered=1,
    ))

    fi.is_recovered = 1
    fi.recovered_at = datetime.utcnow()


def _recover_filtered_items(db: Session, current_user: User, ids: list[int], *, single=False, clean_job_id=None, exclude=False) -> int:
    def pending():
        query = _filter_visible_filtered_items(db.query(FilteredItem), db, current_user).filter(
            FilteredItem.id.in_(ids), FilteredItem.is_recovered == 0,
        )
        return query.filter(FilteredItem.clean_job_id == clean_job_id) if clean_job_id is not None else query

    rows = pending().all()
    if single and not rows:
        raise HTTPException(404, "干扰项不存在或已恢复")
    if any(fi.clean_job_id is None for fi in rows):
        raise HTTPException(404, "清洗任务不存在")
    # Serialize with task rebuilds and other recovery requests, then read again:
    # an earlier request may have recovered this archive while we waited.
    jobs = lock_idle_clean_jobs(db, [fi.clean_job_id for fi in rows]) if rows else []
    rows = pending().populate_existing().all()
    if single and not rows:
        raise HTTPException(404, "干扰项不存在或已恢复")
    restored_by_job: dict[int, set[int]] = {}
    for fi in rows:
        _recover_one(fi, db)
        restored_by_job.setdefault(fi.clean_job_id, set()).add(fi.raw_data_id)
    db.flush()
    for job in jobs:
        raw_ids = restored_by_job.get(job.id, set())
        existing = {raw_id for raw_id, in db.query(MatchResult.raw_data_id).filter(
            MatchResult.clean_job_id == job.id, MatchResult.raw_data_id.in_(raw_ids),
        )}
        missing = sorted(raw_ids - existing)
        if missing:
            # Never rebuild the whole task or replace an existing manual result.
            run_match(db, job.id, raw_data_ids=missing, commit=False, strict_audit=True)
        if exclude:
            # Use the same snapshot/store semantics as the review queue, without
            # committing between restoration and exclusion.
            from app.api.match_api import _snapshot_prev_state, _clean_job_category_code
            from app.services.exclusion_store import upsert_exclusion_for_raw
            for mr in db.query(MatchResult).filter(
                MatchResult.clean_job_id == job.id, MatchResult.raw_data_id.in_(raw_ids),
            ).all():
                if mr.match_status != 'excluded':
                    _snapshot_prev_state(mr)
                    mr.match_status = 'excluded'
                    mr.model_id = None
                    mr.matched_by = 'manual'
                    mr.dispute_reason = None
                    mr.review_note = '干扰项人工排除'
                    mr.reviewed_at = datetime.utcnow()
                raw = db.get(RawDataRecord, mr.raw_data_id)
                upsert_exclusion_for_raw(db, raw, _clean_job_category_code(db, job.id),
                                         reason=mr.review_note, source='manual')
            # Legacy duplicate archives must not keep an excluded row visible.
            for archive in db.query(FilteredItem).filter(
                FilteredItem.clean_job_id == job.id, FilteredItem.raw_data_id.in_(raw_ids),
                FilteredItem.is_recovered == 0,
            ).all():
                archive.is_recovered = 1
                archive.recovered_at = datetime.utcnow()
            db.flush()
        job.row_out = db.query(CleanedDataRecord).filter_by(clean_job_id=job.id).count()
        job.row_filtered = db.query(FilteredItem).filter_by(clean_job_id=job.id, is_recovered=0).count()
        job.updated_at = datetime.utcnow()
    db.commit()
    return len(rows)


class BatchRecoverIn(BaseModel):
    ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(max_length=500)
    clean_job_id: Optional[Annotated[int, Field(strict=True, gt=0)]] = None


@router.post("/filtered-items/recover-batch")
def recover_filtered_items_batch(body: BatchRecoverIn, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        return {"recovered": _recover_filtered_items(db, current_user, body.ids, clean_job_id=body.clean_job_id)}
    except Exception:
        db.rollback()
        raise


@router.post("/filtered-items/{fi_id}/recover")
def recover_filtered_item(fi_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        return {"recovered": _recover_filtered_items(db, current_user, [fi_id], single=True)}
    except Exception:
        db.rollback()
        raise


@router.post("/filtered-items/{fi_id}/exclude")
def exclude_filtered_item(fi_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        return {"excluded": _recover_filtered_items(db, current_user, [fi_id], single=True, exclude=True)}
    except Exception:
        db.rollback()
        raise


# ═══════════════════════════════════════════════════════════
# 属性关键词规则
# ═══════════════════════════════════════════════════════════

@router.get("/attr-rules/categories")
def list_attr_rule_categories(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """返回当前用户可见的品类列表，供前端属性规则品类下拉使用"""
    q = db.query(Category).order_by(Category.name)
    visible_codes = _visible_rule_category_codes(db, current_user)
    if visible_codes is not None:
        q = q.filter(Category.code.in_(visible_codes))
    rows = q.all()
    return [{"code": r.code, "name": r.name} for r in rows]


class AttrRulePatch(BaseModel):
    keyword:       Optional[str] = None
    match_type:    Optional[str] = None
    attr_name:     Optional[str] = None
    attr_value:    Optional[str] = None
    category_code: Optional[str] = None
    priority:      Optional[int] = None
    is_active:     Optional[int] = None


@router.post("/attr-rules/apply")
def apply_attr_rules(payload: dict, db: Session = Depends(get_db)):
    """对指定 match_job 的所有 matched/confirmed 结果重跑属性匹配"""
    from app.services.attribute_matcher import run_attribute_matching
    from app.models.schemas import MatchResult as MR

    match_job_id = payload.get("match_job_id")
    if not match_job_id:
        raise HTTPException(400, "match_job_id 不能为空")

    ids = [
        r.id for r in db.query(MR).filter(
            MR.clean_job_id == match_job_id,
            MR.match_status.in_(["matched", "confirmed", "url_matched"]),
        ).all()
    ]
    result = run_attribute_matching(db, ids)
    return result


@router.get("/attr-rules")
def list_attr_rules(
    category_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, None if category_code == "__global__" else category_code)
    q = db.query(AttrRule).order_by(AttrRule.priority, AttrRule.id)
    q = _filter_rule_category(q, AttrRule, db, current_user)
    if category_code == "__global__":
        q = q.filter(AttrRule.category_code.is_(None))
    elif category_code:
        q = q.filter(AttrRule.category_code == category_code)
    rows = q.all()
    return [
        {
            "id": r.id, "keyword": r.keyword, "match_type": r.match_type,
            "attr_name": r.attr_name, "attr_value": r.attr_value,
            "category_code": r.category_code, "priority": r.priority,
            "is_active": r.is_active, "created_at": format_beijing_datetime(r.created_at),
        }
        for r in rows
    ]


@router.get("/attr-rules/category-count")
def attr_rule_category_count(
    category_code: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, category_code)
    count = db.query(AttrRule).filter(AttrRule.category_code == category_code).count()
    return {"category_code": category_code, "count": count}


@router.post("/attr-rules/bulk-delete")
def bulk_delete_attr_rules(
    payload: _BulkDeleteIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, payload.category_code)
    deleted = db.query(AttrRule).filter(
        AttrRule.category_code == payload.category_code
    ).delete(synchronize_session=False)
    db.commit()
    return {"category_code": payload.category_code, "deleted": deleted}


@router.post("/attr-rules", status_code=201)
def create_attr_rule(
    body: AttrRuleIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_rule_category_visible(db, current_user, body.category_code)
    if body.match_type not in ("contains", "exact"):
        raise HTTPException(400, "match_type 必须是 contains 或 exact")
    if body.category_code:
        if not db.query(Category).filter(Category.code == body.category_code).first():
            raise HTTPException(400, f"品类码 {body.category_code} 不存在")
    existing = db.query(AttrRule).filter(
        AttrRule.keyword == body.keyword,
        AttrRule.attr_name == body.attr_name,
        AttrRule.category_code == body.category_code,
    ).first()
    if existing:
        raise HTTPException(400, "该关键词+属性名+品类组合已存在")
    row = AttrRule(
        keyword=body.keyword,
        match_type=body.match_type,
        attr_name=body.attr_name,
        attr_value=body.attr_value,
        category_code=body.category_code or None,
        priority=body.priority,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "keyword": row.keyword, "attr_name": row.attr_name,
            "attr_value": row.attr_value, "category_code": row.category_code,
            "priority": row.priority, "is_active": row.is_active}


@router.patch("/attr-rules/{rule_id}")
def update_attr_rule(
    rule_id: int,
    body: AttrRulePatch,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    row = db.query(AttrRule).filter(AttrRule.id == rule_id).first()
    if not row:
        raise HTTPException(404, "规则不存在")
    _ensure_rule_category_visible(db, current_user, row.category_code)
    if body.category_code:
        _ensure_rule_category_visible(db, current_user, body.category_code)
        if not db.query(Category).filter(Category.code == body.category_code).first():
            raise HTTPException(400, f"品类码 {body.category_code} 不存在")
    for field in ("keyword", "match_type", "attr_name", "attr_value", "priority", "is_active"):
        val = getattr(body, field)
        if val is not None:
            setattr(row, field, val)
    # category_code can be explicitly set to None (= global rule)
    if "category_code" in body.model_fields_set:
        row.category_code = body.category_code or None
    db.commit()
    return {"id": row.id, "keyword": row.keyword, "attr_name": row.attr_name,
            "attr_value": row.attr_value, "category_code": row.category_code,
            "priority": row.priority, "is_active": row.is_active}


@router.delete("/attr-rules/{rule_id}", status_code=204)
def delete_attr_rule(
    rule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    row = db.query(AttrRule).filter(AttrRule.id == rule_id).first()
    if not row:
        raise HTTPException(404, "规则不存在")
    _ensure_rule_category_visible(db, current_user, row.category_code)
    db.delete(row)
    db.commit()


# ─── P10: Attr-Rules Import ──────────────────────────────────────────────────

@router.post("/attr-rules/headers")
def attr_rules_headers(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Step 1: save temp file, read columns, suggest mapping template."""
    temp_file_id, save_path, filename = save_tmp_file(file, UPLOAD_DIR)
    columns = read_columns(save_path)
    best_tmpl, score = find_best_template(columns, "attr", db)
    return {
        "temp_file_id": temp_file_id,
        "filename": filename,
        "columns": columns,
        "suggested_template": {
            "id": best_tmpl.id,
            "name": best_tmpl.name,
            "mapping": best_tmpl.mapping,
            "ignore_columns": best_tmpl.ignore_columns or [],
        } if best_tmpl else None,
        "match_score": score,
    }


class AttrRulesConfirmPayload(BaseModel):
    temp_file_id: str
    mapping: dict
    ignore_columns: list = []
    category_code: str
    save_template_name: Optional[str] = None


@router.post("/attr-rules/confirm")
def attr_rules_confirm(
    payload: AttrRulesConfirmPayload,
    db: Session = Depends(get_db),
):
    """Step 2: parse file using mapping, insert attr_rules rows."""
    tmp_dir = Path(UPLOAD_DIR) / "tmp"
    # temp_file_id is the UUID prefix; find the actual file via glob
    matches = list(tmp_dir.glob(f"{payload.temp_file_id}_*"))
    if not matches:
        raise HTTPException(status_code=404, detail="临时文件不存在或已过期，请重新上传")
    file_path = matches[0]

    # Read file
    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        try:
            df = pd.read_csv(file_path, dtype=str, encoding="utf-8-sig")
        except Exception:
            df = pd.read_csv(file_path, dtype=str, encoding="gbk")
    else:
        df = pd.read_excel(file_path, sheet_name=0, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]

    # Apply column mapping (skip ignored columns)
    ignore_set = set(payload.ignore_columns)
    rename_map = {
        col: target
        for col, target in payload.mapping.items()
        if col in df.columns and col not in ignore_set
    }
    df = df.rename(columns=rename_map)

    inserted = 0
    skipped = 0
    errors = []

    for i, row in enumerate(df.itertuples(index=False), start=2):
        row_dict = row._asdict()

        keyword = str(row_dict.get("keyword") or "").strip()
        attr_name = str(row_dict.get("attr_name") or "").strip()
        attr_value = str(row_dict.get("attr_value") or "").strip()

        if not keyword or not attr_name or not attr_value:
            errors.append(f"Row {i}: missing required field (keyword/attr_name/attr_value)")
            skipped += 1
            continue

        # Dedup: skip if (keyword, attr_name, category_code) already exists
        existing = (
            db.query(AttrRule)
            .filter(
                AttrRule.keyword == keyword,
                AttrRule.attr_name == attr_name,
                AttrRule.category_code == payload.category_code,
            )
            .first()
        )
        if existing:
            skipped += 1
            continue

        match_type = str(row_dict.get("match_type") or "contains").strip() or "contains"
        priority_raw = row_dict.get("priority")
        try:
            priority = int(priority_raw) if priority_raw not in (None, "nan", "") else 0
        except (ValueError, TypeError):
            priority = 0

        db.add(AttrRule(
            keyword=keyword,
            match_type=match_type,
            attr_name=attr_name,
            attr_value=attr_value,
            category_code=payload.category_code,
            priority=priority,
        ))
        inserted += 1

    if inserted > 0:
        db.commit()

    # Save template if requested
    if payload.save_template_name and inserted > 0:
        from app.models.schemas import ColumnTemplate
        tmpl = ColumnTemplate(
            name=payload.save_template_name,
            module="attr",
            mapping=payload.mapping,
            ignore_columns=payload.ignore_columns,
            col_fingerprint=col_fingerprint(list(payload.mapping.keys())),
        )
        db.add(tmpl)
        try:
            db.commit()
        except Exception:
            db.rollback()

    return {"inserted": inserted, "skipped": skipped, "errors": errors}
