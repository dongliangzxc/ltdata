"""
查询工作台 API — 查询 luotu_analytics.published_items（已发布的分析数据）
支持多条件筛选、分页查询、异步导出 Excel（带进度）
"""
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from openpyxl import Workbook
from app.services.export_sources import is_dispatch_export_job
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator
from sqlalchemy import distinct
from sqlalchemy.orm import Session

from app.services.brand_display import first_brand_text
from app.core.config import settings
from app.core.auth_deps import get_current_user
from app.core.permissions import visible_category_codes
from app.models.analytics_db import get_analytics_db, AnalyticsSession, PublishedItem, PublishedItemSpec
from app.models.database import get_db, SessionLocal
from app.models.schemas import Category, MatchResult, ModelAlias, ModelRecord, RawDataRecord, User, WorkbenchExportJob
from app.utils.time_utils import format_beijing_datetime
from app.services.export_guards import reserve_async_export_capacity
from app.services.custom_fields import (
    load_all_export_fields,
    load_fields_by_category,
    resolve_effective_values,
)

router = APIRouter(prefix="/api/workbench", tags=["workbench"])


def _visible_workbench_category_names(db: Session, current_user: User) -> set[str] | None:
    if getattr(current_user, "is_admin", 0) == 1:
        return None
    if not getattr(current_user, "category_permissions", None):
        return None
    categories = db.query(Category).order_by(Category.sort_order, Category.name).all()
    if not categories:
        return None
    visible_codes = set(visible_category_codes(current_user, [category.code for category in categories]))
    return {category.name for category in categories if category.code in visible_codes}


def _filter_workbench_visible_categories(query, category_names: set[str] | None):
    if category_names is None:
        return query
    return query.filter(PublishedItem.category_name.in_(category_names))


def _ensure_workbench_category_visible(category_names: set[str] | None, category_name: str | None) -> None:
    if category_names is not None and category_name and category_name not in category_names:
        raise HTTPException(status_code=403, detail="无权限访问该品类")


from app.services.data_period import filter_period, normalize_week, export_week


class WorkbenchExportParams(BaseModel):
    period_type: str = "month"
    week: Optional[int] = None

    @field_validator("period_type")
    @classmethod
    def validate_period(cls, value):
        if value not in ("month", "week"):
            raise ValueError("数据粒度只能为月度或周度")
        return value

    @field_validator("week", mode="before")
    @classmethod
    def validate_week(cls, value):
        return normalize_week(value, required=True) if value is not None else None

    year:          Optional[int] = None
    month:         Optional[int] = None
    category_name: Optional[str] = None
    country_code:  Optional[str] = None
    platform:      Optional[str] = None
    brand_code:    Optional[str] = None
    model_code:    Optional[str] = None
    series:        Optional[str] = None
    item_url:      Optional[str] = None
    keyword:       Optional[str] = None
    clean_job_id:  Optional[int] = None
    quarter:       Optional[int] = None


# 内存进度表：job_id → 0-100，线程结束后清除
_wb_progress: dict[int, int] = {}


_MATCH_SOURCE_LABELS = {
    "s0": "URL映射命中",
    "historical": "历史库命中",
    "s0.5": "规则命中",
    "s1": "品牌字段匹配",
    "s2": "标题品牌码匹配",
    "s3": "标题品牌名匹配",
    "s4": "型号码兜底匹配",
    "manual": "人工确认",
}


def _match_source_label(source: str | None) -> str:
    if not source:
        return "-"
    return _MATCH_SOURCE_LABELS.get(source, source)


def _year_from_month(month: int | None) -> int | None:
    if not month:
        return None
    return month // 100


def _series_by_match_result(luotu_db: Session, match_result_ids: list[int]) -> dict[int, str]:
    """按 match_result_id 取关联型号的产品系列（models.series），无系列不返回。"""
    if not match_result_ids:
        return {}
    rows = (
        luotu_db.query(MatchResult.id, ModelRecord.series)
        .join(ModelRecord, ModelRecord.id == MatchResult.model_id)
        .filter(MatchResult.id.in_(match_result_ids), ModelRecord.series.isnot(None), ModelRecord.series != "")
        .all()
    )
    return {mr_id: series for mr_id, series in rows}


def _series_match_result_ids(luotu_db: Session, series: str) -> list[int]:
    """产品系列筛选：取该系列下全部型号对应的 match_result_id。

    语义与匹配结果页一致（系列属于型号，按 ``match_results.model_id`` 判定）：
    先按 ``models.series`` 取型号 ID（小集合），再按 ``match_results.model_id``
    索引取匹配结果 ID。避免原先先对 ``published_items`` 做
    ``SELECT DISTINCT match_result_id`` 全表扫描、再去 luotu 库加载全量型号。
    """
    model_ids = [
        model_id
        for (model_id,) in luotu_db.query(ModelRecord.id).filter(ModelRecord.series == series).all()
    ]
    if not model_ids:
        return []
    return [
        match_id
        for (match_id,) in luotu_db.query(MatchResult.id)
        .filter(MatchResult.model_id.in_(model_ids))
        .all()
    ]


def _load_workbench_context(rows: list[PublishedItem]) -> tuple[dict[int, tuple[MatchResult, RawDataRecord]], dict[str, list[str]], dict[int, str]]:
    match_result_ids = [r.match_result_id for r in rows if r.match_result_id]
    if not match_result_ids:
        return {}, {}, {}

    luotu_db = SessionLocal()
    try:
        match_rows = (
            luotu_db.query(MatchResult, RawDataRecord)
            .join(RawDataRecord, RawDataRecord.id == MatchResult.raw_data_id)
            .filter(MatchResult.id.in_(match_result_ids))
            .all()
        )
        match_index = {mr.id: (mr, raw) for mr, raw in match_rows}
        model_id_to_code = {
            match_index[r.match_result_id][0].model_id: r.model_code
            for r in rows
            if r.match_result_id in match_index and r.model_code
        }
        alias_index: dict[str, list[str]] = {}
        if model_id_to_code:
            alias_rows = (
                luotu_db.query(ModelAlias.alias_code, ModelAlias.model_id)
                .filter(ModelAlias.model_id.in_(model_id_to_code.keys()))
                .all()
            )
            for alias_code, model_id in alias_rows:
                model_code = model_id_to_code.get(model_id)
                if model_code and alias_code:
                    alias_index.setdefault(model_code, []).append(alias_code)
        series_index = _series_by_match_result(luotu_db, match_result_ids)
        return match_index, alias_index, series_index
    finally:
        luotu_db.close()


def _build_query(db: Session, params: dict, visible_category_names: set[str] | None = None, series_match_ids: list[int] | None = None):
    try:
        q = filter_period(db.query(PublishedItem), PublishedItem, params.get("period_type", "month"), params.get("week"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    q = _filter_workbench_visible_categories(q, visible_category_names)

    if series_match_ids is not None:
        if series_match_ids:
            q = q.filter(PublishedItem.match_result_id.in_(series_match_ids))
        else:
            q = q.filter(False)

    if params.get("year") and params.get("quarter"):
        year = int(params["year"])
        start_m = year * 100 + (int(params["quarter"]) - 1) * 3 + 1
        end_m = year * 100 + int(params["quarter"]) * 3
        q = q.filter(PublishedItem.month >= start_m, PublishedItem.month <= end_m)
    elif params.get("year"):
        start_m = int(params["year"]) * 100 + 1
        end_m = int(params["year"]) * 100 + 12
        q = q.filter(PublishedItem.month >= start_m, PublishedItem.month <= end_m)
    if params.get("month"):
        q = q.filter(PublishedItem.month == int(params["month"]))
    if isinstance(params.get("country_code"), str):
        q = q.filter(PublishedItem.country_code == params["country_code"])
    if params.get("platform"):
        q = q.filter(PublishedItem.platform == params["platform"])
    if params.get("brand_code"):
        q = q.filter(PublishedItem.brand_code == params["brand_code"])
    if params.get("model_code"):
        q = q.filter(PublishedItem.model_code == params["model_code"])
    if params.get("category_name"):
        q = q.filter(PublishedItem.category_name == params["category_name"])
    if params.get("category_lv1"):
        q = q.filter(PublishedItem.category_lv1 == params["category_lv1"])
    if params.get("category_lv2"):
        q = q.filter(PublishedItem.category_lv2 == params["category_lv2"])
    if params.get("item_url"):
        q = q.filter(PublishedItem.item_url.ilike(f"%{params['item_url']}%"))
    if params.get("keyword"):
        q = q.filter(PublishedItem.item_name.ilike(f"%{params['keyword']}%"))
    if params.get("clean_job_id") is not None:
        q = q.filter(PublishedItem.clean_job_id == int(params["clean_job_id"]))

    return q


_EXPORT_DIR = Path(settings.EXPORT_DIR)


def _iter_published_items(q, page_size: int):
    """按 id 倒序 keyset 分页遍历查询结果。

    用 ``id < last_id`` 游标替代 ``OFFSET``：深分页时 OFFSET 会让 MySQL
    每页都从头扫描 offset 行（对百万行表呈平方级放大，是导出时磁盘读
    BPS 冲高的主因），游标分页每页只扫描本页数据。
    """
    last_id: int | None = None
    while True:
        page_q = q.filter(PublishedItem.id < last_id) if last_id is not None else q
        page_rows = page_q.order_by(PublishedItem.id.desc()).limit(page_size).all()
        if not page_rows:
            break
        yield page_rows
        last_id = page_rows[-1].id
        if len(page_rows) < page_size:
            break


def _run_wb_export_thread(job_id: int, params: dict):
    """后台线程：查询数据、构建 DataFrame、写 Excel，更新 job 状态。"""
    db = SessionLocal()          # luotu DB（存 job 记录）
    adb = AnalyticsSession()     # analytics DB（读数据）
    try:
        job = db.query(WorkbenchExportJob).filter_by(id=job_id).first()
        if not job:
            return
        job.status = "running"
        db.commit()
        _wb_progress[job_id] = 5

        # 1. 查询 PublishedItems（5→10%）
        visible_category_names = params.get("visible_category_names")
        series_match_ids = None
        if params.get("series"):
            series_match_ids = _series_match_result_ids(db, params.get("series"))
        q = _build_query(adb, params, visible_category_names, series_match_ids)

        total = q.count()
        if total == 0:
            job.status = "error"
            job.error_msg = "没有符合条件的数据"
            job.finished_at = datetime.utcnow()
            db.commit()
            return
        _wb_progress[job_id] = 10
        job.progress = 10
        db.commit()

        page_size = 5000
        spec_batch_size = 500
        processed = 0
        all_attr_names: set[str] = set()
        for page_rows in _iter_published_items(q, page_size):
            item_ids = [r.id for r in page_rows]
            for i in range(0, len(item_ids), spec_batch_size):
                batch = item_ids[i: i + spec_batch_size]
                if not batch:
                    continue
                names = (
                    adb.query(distinct(PublishedItemSpec.spec_name))
                    .filter(PublishedItemSpec.published_item_id.in_(batch))
                    .all()
                )
                all_attr_names.update(name for (name,) in names if name)
            processed += len(page_rows)
            _wb_progress[job_id] = 10 + int(25 * min(processed, total) / max(total, 1))

        attr_columns = [f"attr_{name}" for name in sorted(all_attr_names)]
        base_columns = [
            "月份", "周次", "平台", "宝贝名称", "品牌代码", "品牌名称", "型号代码", "产品系列", "型号名称", "店铺",
            "参考价格", "销量", "计算价格", "修正销量", "修正销售额", "一级类目", "二级类目", "三级类目", "宝贝链接",
        ]
        custom_export_fields = load_all_export_fields(db)
        include_price_raw = q.filter(PublishedItem.price_raw.isnot(None)).first() is not None
        if include_price_raw:
            base_columns.append("商品价格原文")
        include_market = q.filter(PublishedItem.country_code != "").first() is not None
        if include_market:
            base_columns.append("国家/地区")
        custom_fields_by_category = load_fields_by_category(db, export_only=True)
        cat_code_by_name: dict[str, str] = {}
        for cat in db.query(Category).order_by(Category.sort_order, Category.id).all():
            cat_code_by_name.setdefault(cat.name, cat.code)
        custom_columns = [field.field_label for field in custom_export_fields]
        custom_insert_at = base_columns.index("型号名称") + 1
        if custom_columns:
            base_columns = (
                base_columns[:custom_insert_at]
                + custom_columns
                + base_columns[custom_insert_at:]
            )
        _wb_progress[job_id] = 35

        # 2. 分页写 Excel（35→95%）
        _EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        token = uuid.uuid4().hex
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"分析数据_{ts}_{total}条.xlsx"
        filepath = _EXPORT_DIR / f"{token}_{filename}"
        workbook = Workbook(write_only=True)
        worksheet = workbook.create_sheet(title="分析数据")
        worksheet.append(base_columns + attr_columns)

        processed = 0
        for page_rows in _iter_published_items(q, page_size):
            item_ids = [r.id for r in page_rows]
            series_index = _series_by_match_result(db, [r.match_result_id for r in page_rows if r.match_result_id])
            page_custom_values = resolve_effective_values(
                db,
                [
                    {
                        "match_result_id": r.match_result_id,
                        "category_code": cat_code_by_name.get(r.category_name or "", ""),
                        "item_name": r.item_name,
                    }
                    for r in page_rows
                    if r.match_result_id
                ],
                custom_fields_by_category,
            )
            spec_index: dict[int, dict[str, str]] = {}
            for i in range(0, len(item_ids), spec_batch_size):
                batch = item_ids[i: i + spec_batch_size]
                if not batch:
                    continue
                spec_rows = (
                    adb.query(PublishedItemSpec)
                    .filter(PublishedItemSpec.published_item_id.in_(batch))
                    .all()
                )
                for s in spec_rows:
                    spec_index.setdefault(s.published_item_id, {})[s.spec_name] = s.spec_value or ""

            for r in page_rows:
                base_values = [
                    r.month,
                    export_week(r.week_of_month),
                    r.platform,
                    r.item_name,
                    r.brand_code,
                    first_brand_text(r.brand_name, r.brand_code),
                    r.model_code,
                    series_index.get(r.match_result_id) or "",
                    r.model_name or r.model_code,
                    r.shop_name,
                    float(r.ref_price) if r.ref_price is not None else None,
                    r.sales_qty,
                    float(r.calc_price) if r.calc_price is not None else None,
                    r.corrected_sales_qty,
                    float(r.corrected_sales_amount) if r.corrected_sales_amount is not None else None,
                    r.category_lv1,
                    r.category_lv2,
                    r.category_lv3,
                    r.item_url,
                ]
                if include_price_raw:
                    base_values.append(r.price_raw)
                if include_market:
                    base_values.append(r.country_code or "未标注")
                if custom_columns:
                    values = page_custom_values.get(r.match_result_id, {}) if r.match_result_id else {}
                    custom_values = [
                        values.get(field.field_key, {}).get("value") or ""
                        for field in custom_export_fields
                    ]
                    base_values = (
                        base_values[:custom_insert_at]
                        + custom_values
                        + base_values[custom_insert_at:]
                    )
                attrs = spec_index.get(r.id, {})
                worksheet.append(base_values + [attrs.get(name, "") for name in sorted(all_attr_names)])

            processed += len(page_rows)
            progress = 35 + int(60 * min(processed, total) / max(total, 1))
            _wb_progress[job_id] = progress
            job.progress = progress
            db.commit()

        workbook.save(str(filepath))
        _wb_progress[job_id] = 95

        # 6. 写 done（95→100%）
        job.status = "done"
        job.progress = 100
        job.file_token = token
        job.filename = filename
        job.finished_at = datetime.utcnow()
        db.commit()
        _wb_progress[job_id] = 100

    except Exception as e:
        try:
            job = db.query(WorkbenchExportJob).filter_by(id=job_id).first()
            if job:
                job.status = "error"
                job.error_msg = str(e)
                job.finished_at = datetime.utcnow()
                db.commit()
        except Exception:
            pass
    finally:
        _wb_progress.pop(job_id, None)
        db.close()
        adb.close()


@router.get("/filters")
def get_filters(
    category_name: Optional[str] = Query(None),
    db: Session = Depends(get_analytics_db),
    luotu_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """获取可用筛选枚举值"""
    visible_category_names = _visible_workbench_category_names(luotu_db, current_user)

    def _vals(col):
        q = db.query(distinct(col))
        if col is not PublishedItem.category_name:
            q = _filter_workbench_visible_categories(q, visible_category_names)
        values = [r[0] for r in q.all() if r[0] or (col is PublishedItem.country_code and r[0] == '')]
        if col is PublishedItem.category_name and visible_category_names is not None:
            values = [value for value in values if value in visible_category_names]
        return sorted(values)

    month_query = _filter_workbench_visible_categories(db.query(distinct(PublishedItem.month)), visible_category_names)
    months = sorted(
        [r[0] for r in month_query.all() if r[0]],
        reverse=True,
    )

    # 产品系列枚举：按所选品类（中文名）定位该品类下已发布数据的关联型号 series
    series_options: list[str] = []
    if category_name:
        cat = luotu_db.query(Category).filter(Category.name == category_name).first()
        cat_code = cat.code if cat else None
        if cat_code:
            mr_ids = [
                r[0] for r in db.query(distinct(PublishedItem.match_result_id))
                .filter(PublishedItem.match_result_id.isnot(None))
                .all()
            ]
            series_options = sorted({
                s for mr_id, s in _series_by_match_result(luotu_db, mr_ids).items()
                if s
            })
    return {
        "years": sorted({m // 100 for m in months}, reverse=True),
        "months": months,
        "markets": _vals(PublishedItem.country_code),
        "platforms": _vals(PublishedItem.platform),
        "brands": _vals(PublishedItem.brand_code),
        "models": _vals(PublishedItem.model_code),
        "categories": _vals(PublishedItem.category_name),
        "series": series_options,
    }


@router.get("/data")
def query_data(
    year: Optional[int] = Query(None),
    month: Optional[int] = Query(None),
    period_type: str = Query("month", pattern="^(month|week)$"),
    week: Optional[str] = Query(None),
    category_name: Optional[str] = Query(None),
    country_code: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    brand_code: Optional[str] = Query(None),
    model_code: Optional[str] = Query(None),
    series: Optional[str] = Query(None),
    item_url: Optional[str] = Query(None),
    category_lv1: Optional[str] = Query(None),
    category_lv2: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    clean_job_id: Optional[int] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_analytics_db),
    luotu_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    params = dict(
        year=year, month=month, period_type=period_type, week=week, category_name=category_name,
        country_code=country_code, platform=platform, brand_code=brand_code,
        model_code=model_code, item_url=item_url,
        category_lv1=category_lv1,
        category_lv2=category_lv2, keyword=keyword,
        clean_job_id=clean_job_id,
    )
    visible_category_names = _visible_workbench_category_names(luotu_db, current_user)
    _ensure_workbench_category_visible(visible_category_names, category_name)

    series_match_ids = None
    if series:
        # 产品系列：按型号定位（系列属于型号），避免对 published_items 全表扫描
        series_match_ids = _series_match_result_ids(luotu_db, series)
    q = _build_query(db, params, visible_category_names, series_match_ids)
    total = q.count()
    rows = (
        q.order_by(PublishedItem.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    match_index, alias_index, series_index = _load_workbench_context(rows)

    items = []
    for index, r in enumerate(rows, start=(page - 1) * page_size + 1):
        match_info = match_index.get(r.match_result_id)
        match_result = match_info[0] if match_info else None
        raw_data = match_info[1] if match_info else None
        items.append({
            "id": r.id,
            "sequence": index,
            "year": _year_from_month(r.month),
            "month": r.month,
            "week_of_month": r.week_of_month,
            "country_code": r.country_code,
            "platform": r.platform,
            "item_name": r.item_name,
            "item_image": r.item_image,
            "item_url": r.item_url,
            "brand_raw": raw_data.brand_raw if raw_data else None,
            "brand_code": r.brand_code,
            "brand_name": first_brand_text(r.brand_name, r.brand_code),
            "model_code": r.model_code,
            "model_name": r.model_name,
            "series": series_index.get(r.match_result_id),
            "model_aliases": alias_index.get(r.model_code or "", []),
            "judgement_type": _match_source_label(match_result.match_source if match_result else None),
            "operator": "-",
            "operated_at": format_beijing_datetime(match_result.updated_at if match_result else r.published_at),
            "shop_name": r.shop_name,
            "ref_price": float(r.ref_price) if r.ref_price is not None else None,
            "sales_qty": r.sales_qty,
            "price_raw": r.price_raw,
            "calc_price":             float(r.calc_price) if r.calc_price is not None else None,
            "corrected_sales_qty":    r.corrected_sales_qty,
            "corrected_sales_amount": float(r.corrected_sales_amount) if r.corrected_sales_amount is not None else None,
            "category_name": r.category_name,
            "category_lv0": r.category_lv0,
            "category_lv1": r.category_lv1,
            "category_lv2": r.category_lv2,
        })

    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.post("/export", status_code=202)
def export_data(
    payload: WorkbenchExportParams,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """异步触发工作台导出，立即返回 job_id。"""
    visible_category_names = _visible_workbench_category_names(db, current_user)
    _ensure_workbench_category_visible(visible_category_names, payload.category_name)
    params = {
        "year":          payload.year,
        "month":         payload.month,
        "period_type": payload.period_type,
        "week": payload.week,
        "category_name": payload.category_name,
        "country_code":  payload.country_code,
        "platform":      payload.platform,
        "brand_code":    payload.brand_code,
        "model_code":    payload.model_code,
        "series":        payload.series,
        "item_url":      payload.item_url,
        "keyword":       payload.keyword,
        "clean_job_id":  payload.clean_job_id,
        "quarter":       payload.quarter,
    }
    params = {k: v for k, v in params.items() if v not in (None, "", [])}
    if visible_category_names is not None:
        params["visible_category_names"] = sorted(visible_category_names)

    with reserve_async_export_capacity(db):
        job = WorkbenchExportJob(status="pending")
        db.add(job)
        db.commit()
        db.refresh(job)

    t = threading.Thread(
        target=_run_wb_export_thread,
        args=(job.id, params),
        daemon=True,
    )
    t.start()

    return {"job_id": job.id, "status": "pending"}


@router.get("/export/jobs/{job_id}")
def get_wb_export_job(job_id: int, db: Session = Depends(get_db)):
    """轮询工作台导出任务状态和进度。"""
    job = db.query(WorkbenchExportJob).filter_by(id=job_id).first()
    if not job or is_dispatch_export_job(job):
        raise HTTPException(status_code=404, detail="导出任务不存在")

    progress = _wb_progress.get(job_id, job.progress)
    download_url = (
        f"/api/workbench/download/{job.file_token}"
        if job.status == "done" and job.file_token
        else None
    )
    return {
        "job_id":       job.id,
        "status":       job.status,
        "progress":     progress,
        "download_url": download_url,
        "error_msg":    job.error_msg,
    }


@router.get("/item-attrs/{published_item_id}")
def get_item_attrs(
    published_item_id: int,
    db: Session = Depends(get_analytics_db),
):
    """按 published_item_id 返回属性列表 [{attr_name, attr_value}]"""
    specs = (
        db.query(PublishedItemSpec)
        .filter(PublishedItemSpec.published_item_id == published_item_id)
        .order_by(PublishedItemSpec.spec_name)
        .all()
    )
    return [{"attr_name": s.spec_name, "attr_value": s.spec_value} for s in specs]


@router.get("/download/{token}")
def download_export(token: str, db: Session = Depends(get_db)):
    """通过 token 下载导出文件。"""
    job = db.query(WorkbenchExportJob).filter_by(file_token=token).first()
    if not job or not job.filename or is_dispatch_export_job(job):
        raise HTTPException(status_code=404, detail="文件不存在或已过期")

    file_path = _EXPORT_DIR / f"{token}_{job.filename}"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件已被清理，请重新导出")

    return FileResponse(
        path=str(file_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(job.filename)}"},
    )
