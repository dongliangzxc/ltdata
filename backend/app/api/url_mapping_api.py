# backend/app/api/url_mapping_api.py
"""URL→型号映射表 CRUD + Excel批量导入"""
from datetime import datetime
from typing import Optional
import io
import os
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, PositiveInt
from urllib.parse import quote
from sqlalchemy import and_, or_, case, func
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from app.services.url_mapping_periods import mapping_period_query, mapping_period
import openpyxl

from app.core.auth_deps import get_current_user
from app.core.permissions import visible_category_codes
from app.models.database import get_db
from app.models.schemas import (
    ItemUrlMapping, ItemUrlMappingIn, ItemUrlMappingOut,
    ModelRecord, CategoryExtraField,
    PaginatedResponse, Category, User,
)
from app.utils.url_utils import extract_item_id
from app.services.import_helper import save_tmp_file, read_columns, find_best_template, col_fingerprint
from app.services.url_mapping_enablement import enabled_expression, is_mapping_enabled, processing_month as resolve_processing_month
from app.services.url_mapping_importer import ImportModelLookup, upsert_url_import_rows
from app.services.catalog_import_lock import catalog_import_slot

router = APIRouter(prefix="/api/url-mappings", tags=["url-mappings"])

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "./uploads")

# 渠道名称 → platform 规范值
_PLATFORM_MAP = {
    "JD": "jd", "京东": "jd",
    "TMALL": "tmall", "天猫": "tmall", "TM": "tmall", "天猫全部": "tmall",
    "TAOBAO": "taobao", "淘宝": "taobao", "TB": "taobao",
    "SUNING": "suning", "苏宁": "suning",
    "快手": "kuaishou", "KUAISHOU": "kuaishou", "kuaishou": "kuaishou",
    "DOUYIN": "douyin", "抖音": "douyin", "DY": "douyin",
    "AMAZON": "amazon", "TIKTOK": "tiktok", "TikTok": "tiktok", "tiktok": "tiktok", "TK": "tiktok", "tk": "tiktok", "TT": "tiktok", "tt": "tiktok",
        "亚马逊": "amazon", "AMZ": "amazon",
    "SHOPEE": "shopee", "虾皮": "shopee", "西皮": "shopee",
}

_LEGACY_HEADPHONE_PLATFORMS = {"jd", "tmall", "taobao"}


def _clean_cell(value) -> str:
    """把 Excel 单元格读为去空白字符串；空值/NaN/None 归一为 ''（避免出现 'nan'）。"""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _visible_url_mapping_category_codes(db: Session, current_user: User) -> set[str] | None:
    all_codes = [code for code, in db.query(Category.code).order_by(Category.sort_order, Category.name).all()]
    if not all_codes:
        return None
    return set(visible_category_codes(current_user, all_codes))


def _ensure_url_mapping_category_visible(db: Session, current_user: User, selected_category_code: str | None) -> None:
    """按导入时选择的品类校验权限（不按型号归属品类拦截）。

    用户选择了自己有权限的品类即可导入；型号归属品类仅作参考，
    避免一个品牌跨多个品类时（如 360 门锁/摄像头）被型号品类拦截。
    """
    if not selected_category_code:
        return
    visible_codes = _visible_url_mapping_category_codes(db, current_user)
    if visible_codes is not None and selected_category_code not in visible_codes:
        raise HTTPException(status_code=403, detail="无权限访问该品类")


def _ensure_url_mapping_model_visible(db: Session, current_user: User, model: ModelRecord | None) -> None:
    """手动新增/编辑/删除单条映射时，校验型号归属品类在用户可见范围内。"""
    if not model or not model.category_code:
        return
    visible_codes = _visible_url_mapping_category_codes(db, current_user)
    if visible_codes is not None and model.category_code not in visible_codes:
        raise HTTPException(status_code=403, detail="无权限访问该品类")


def _category_has_series(db: Session, category_code: str | None) -> bool:
    """该品类是否配置了「产品系列」扩展字段（系列品类：品牌+系列+型号码 定位型号）。"""
    if not category_code:
        return False
    return db.query(CategoryExtraField).filter(
        CategoryExtraField.category_code == category_code,
        CategoryExtraField.field_key == "series",
    ).first() is not None


def _legacy_headphone_category(m: ItemUrlMapping) -> tuple[str | None, str | None]:
    platform = (m.platform or "").strip().lower()
    if m.model_id is None and m.brand_code and m.source is None and platform in _LEGACY_HEADPHONE_PLATFORMS:
        return "headphone", "耳机"
    return None, None


def _to_out(m: ItemUrlMapping, category: Category | None = None, processing_month: int | None = None, *, effective_enabled: bool | None = None) -> ItemUrlMappingOut:
    model = m.model
    model_category = getattr(model, "category", None) if model else None
    fallback_category_code, fallback_category_name = _legacy_headphone_category(m)
    category_code = m.category_code or (model.category_code if model else None) or fallback_category_code
    if category is None:
        category = model_category if (model_category and model_category.code == category_code) else None
    return ItemUrlMappingOut(
        id=m.id,
        platform=m.platform,
        item_id=m.item_id,
        item_url=m.item_url,
        model_id=m.model_id,
        price=float(m.price) if m.price is not None else None,
        brand_code=model.brand_code if model else m.brand_code,
        model_code=model.model_code if model else None,
        brand_name=model.brand_name if model else None,
        model_name=model.model_name if model else None,
        series=model.series if model else None,
        category_code=category_code,
        category_name=category.name if category else None,
        item_name=None,
        source=m.source,
        is_enabled=is_mapping_enabled(m, processing_month) if effective_enabled is None else effective_enabled,
        enablement_auto=bool(m.enablement_auto),
        data_year=m.data_year,
        data_month=m.data_month,
        operator=None,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


class UrlMappingConfirmPayload(BaseModel):
    temp_file_id: str
    mapping: dict
    ignore_columns: list = []
    category_code: str
    save_template_name: Optional[str] = None
    data_year: Optional[int] = Field(None, ge=1, le=9999)
    data_month: Optional[int] = Field(None, ge=1, le=12)


class UrlMappingBulkDeletePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category_code: str = Field(min_length=1)
    platform: Optional[str] = None
    brand: Optional[str] = None
    keyword: Optional[str] = None
    year: Optional[int] = Field(None, ge=1, le=9999)
    month: Optional[int] = Field(None, ge=1, le=12)
    start_month: Optional[int] = None
    end_month: Optional[int] = None
    enabled: Optional[bool] = None
    processing_month: Optional[int] = None
    expected_count: Optional[int] = Field(None, ge=0)
    include_ids: Optional[list[PositiveInt]] = None
    exclude_ids: list[PositiveInt] = Field(default_factory=list)


class UrlMappingBulkStatusPayload(UrlMappingBulkDeletePayload):
    is_enabled: Optional[bool] = Field(...)


@router.get("/template")
def download_url_mapping_template():
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "URL映射"
    sheet.append(["platform", "item_url", "brand_code", "model_code", "series", "price"])
    sheet.append(["jd", "https://item.jd.com/100123456.html", "SONY", "X95L", "", 1299.9])
    output = io.BytesIO()
    workbook.save(output)
    quoted_filename = quote("URL映射导入模板.xlsx")
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quoted_filename}"}
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


@router.post("/headers")
def url_mapping_headers(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """P10: Step 1 — read columns, suggest mapping template."""
    temp_file_id, save_path, filename = save_tmp_file(file, UPLOAD_DIR)
    columns = read_columns(save_path)
    best_tmpl, score = find_best_template(columns, "url", db)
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


@router.post("/confirm", dependencies=[Depends(catalog_import_slot)])
def url_mapping_confirm(
    payload: UrlMappingConfirmPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """P10: Step 2 — parse file with mapping, upsert item_url_mappings."""
    _ensure_url_mapping_category_visible(db, current_user, payload.category_code)

    tmp_dir = Path(UPLOAD_DIR) / "tmp"
    candidates = list(tmp_dir.glob(f"*{payload.temp_file_id}*")) if tmp_dir.exists() else []
    if not candidates:
        direct = tmp_dir / payload.temp_file_id
        if direct.exists():
            candidates = [direct]
    if not candidates:
        raise HTTPException(status_code=404, detail="Temp file not found or expired")
    file_path = candidates[0]

    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        try:
            df = pd.read_csv(file_path, dtype=str, encoding="utf-8-sig")
        except Exception:
            df = pd.read_csv(file_path, dtype=str, encoding="gbk")
    else:
        df = pd.read_excel(file_path, sheet_name=0, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]

    ignore_set = set(payload.ignore_columns)
    rename_map = {
        col: target
        for col, target in payload.mapping.items()
        if col in df.columns and col not in ignore_set
    }
    df = df.rename(columns=rename_map)

    inserted = 0
    updated = 0
    skipped = 0
    duplicates = 0
    errors = []
    warnings = []
    payload_fields = payload.model_fields_set
    # Parse/validate once before touching the database; use dict records so
    # unmapped Chinese headers cannot rename standard fields in itertuples().
    rows = []
    for i, row_dict in enumerate(df.to_dict(orient="records"), start=2):
        row = {key: _clean_cell(row_dict.get(key)) for key in
               ("platform", "item_url", "brand_code", "model_code", "series")}
        if not row["platform"] or not row["item_url"] or not row["brand_code"]:
            errors.append(f"Row {i}: missing required field")
            continue
        url_info = extract_item_id(row["item_url"])
        if not url_info:
            errors.append(f"Row {i}: cannot extract item_id from URL '{row['item_url']}'")
            continue
        row["platform"], row["item_id"] = url_info
        row["price"] = row_dict.get("price")
        row["row_number"] = i
        rows.append(row)

    is_series_category = _category_has_series(db, payload.category_code)
    model_lookup = ImportModelLookup(db, rows, payload.category_code, is_series_category).create_missing(rows)
    resolved_models = {}
    mapping_rows = []
    for row in rows:
        i = row["row_number"]
        brand_code, model_code = row["brand_code"], row["model_code"]
        series_value = row["series"] or None
        item_url, url_platform, item_id = row["item_url"], row["platform"], row["item_id"]
        model = None
        model_key = (brand_code, model_code, series_value if is_series_category else None)
        needs_model = (is_series_category and series_value) or model_code not in ("", "-", "—", "--", "未知")
        if needs_model:
            if model_key not in resolved_models:
                model = model_lookup.find(brand_code, model_code, series_value)
                resolved_models[model_key] = model
            model = resolved_models[model_key]
            if model is None:
                errors.append(f"Row {i}: model ({brand_code}, {series_value or model_code}) not found")
                continue
            if model.category_code and payload.category_code and model.category_code != payload.category_code:
                if len(warnings) < 20:
                    warnings.append(
                        f"Row {i}: 型号归属品类（{model.category_code}）与所选品类（{payload.category_code}）不一致，已按型号原品类挂接"
                    )

        price_raw = row.get("price")
        try:
            price = float(str(price_raw).strip()) if price_raw and str(price_raw).strip() not in ("", "nan", "None") else None
        except (ValueError, TypeError):
            price = None

        mapping_rows.append(dict(
            platform=url_platform, item_id=item_id, item_url=item_url,
            brand_code=brand_code, category_code=payload.category_code,
            model_id=model.id if model else None, price=price,
            source="url_import", data_year=payload.data_year, data_month=payload.data_month,
        ))

    try:
        inserted, updated, duplicates = upsert_url_import_rows(db, mapping_rows, payload_fields)
        if inserted > 0 or updated > 0:
            db.commit()
    except Exception:
        db.rollback()
        raise

    if payload.save_template_name and (inserted + updated) > 0:
        from app.models.schemas import ColumnTemplate
        tmpl = ColumnTemplate(
            name=payload.save_template_name,
            module="url",
            mapping=payload.mapping,
            ignore_columns=payload.ignore_columns,
            col_fingerprint=col_fingerprint(list(payload.mapping.keys())),
        )
        db.add(tmpl)
        try:
            db.commit()
        except Exception:
            db.rollback()

    return {"inserted": inserted, "updated": updated, "duplicates": duplicates, "skipped": skipped, "errors": errors, "warnings": warnings[:20]}


@router.post("/import", dependencies=[Depends(catalog_import_slot)])
def import_url_mappings(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    从 Excel rawdata sheet 批量导入 URL→型号 映射。
    期望列：渠道 / 网址 / 品牌码 / 型号码 / 单价
    采用 upsert（platform+item_id 冲突时更新 model_id 和 price）。
    """
    contents = file.file.read()
    wb = openpyxl.load_workbook(io.BytesIO(contents), read_only=True, data_only=True)

    # 优先找名为 rawdata 的 sheet，否则取第一个
    sheet = wb["rawdata"] if "rawdata" in wb.sheetnames else wb.active

    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return {"imported": 0, "skipped": 0, "errors": []}

    # 构建列名→列索引映射（第一行为表头）
    header = [str(c).strip() if c is not None else "" for c in rows[0]]
    col = {name: idx for idx, name in enumerate(header)}

    # 必需列：品牌码/型号码 可以用 品牌/型号 替代（rawdata sheet 有时只有后者）
    required = {"渠道", "网址"}
    required_brand = {"品牌码", "品牌"}   # 至少有其中一列
    required_model = {"型号码", "型号"}   # 至少有其中一列
    missing = required - set(col.keys())
    if missing:
        raise HTTPException(400, detail=f"Excel 缺少必需列：{missing}")
    if not (required_brand & set(col.keys())):
        raise HTTPException(400, detail="Excel 缺少品牌列（需要「品牌码」或「品牌」）")
    if not (required_model & set(col.keys())):
        raise HTTPException(400, detail="Excel 缺少型号列（需要「型号码」或「型号」）")

    # 构建 (brand_code, model_code) → model_id 缓存
    all_models = db.query(ModelRecord).all()
    model_lookup: dict[tuple[str, str], ModelRecord] = {
        (m.brand_code.upper().strip(), m.model_code.upper().strip()): m
        for m in all_models
    }

    imported = 0
    skipped = 0
    errors: list[str] = []
    seen_keys: set[tuple[str, str]] = set()  # 同一文件内去重，避免重复 INSERT

    for row_idx, row in enumerate(rows[1:], start=2):
        try:
            platform_raw = str(row[col["渠道"]] or "").strip().upper()
            platform = _PLATFORM_MAP.get(platform_raw)
            url = str(row[col["网址"]] or "").strip()
            brand_code_raw = row[col["品牌码"]] if "品牌码" in col else None
            if not brand_code_raw and "品牌" in col:
                brand_code_raw = row[col["品牌"]]
            brand_code = str(brand_code_raw or "").strip().upper()

            model_code_raw = row[col["型号码"]] if "型号码" in col else None
            if not model_code_raw and "型号" in col:
                model_code_raw = row[col["型号"]]
            model_code = str(model_code_raw or "").strip().upper()
            price_raw = row[col["单价"]] if "单价" in col else None
            price = float(price_raw) if price_raw not in (None, "") else None
        except Exception as e:
            errors.append(f"第{row_idx}行解析错误：{e}")
            skipped += 1
            continue

        if not platform or not url or not brand_code or not model_code:
            skipped += 1
            continue

        url_info = extract_item_id(url)
        if not url_info or url_info[0] != platform:
            skipped += 1
            continue

        _, item_id = url_info
        key = (platform, item_id)

        # 同文件内重复行：只保留最后一条（继续处理，覆盖 seen_keys）
        if key in seen_keys:
            skipped += 1
            continue
        seen_keys.add(key)

        model = model_lookup.get((brand_code, model_code))
        if not model:
            errors.append(f"第{row_idx}行：型号 [{brand_code}]{model_code} 不存在，已跳过")
            skipped += 1
            continue
        _ensure_url_mapping_model_visible(db, current_user, model)
        model_id = model.id

        # Upsert
        existing = db.query(ItemUrlMapping).filter_by(
            platform=platform, item_id=item_id, data_period=0
        ).first()
        if existing:
            existing.model_id = model_id
            existing.price = price
            existing.item_url = url
            existing.updated_at = datetime.utcnow()
            existing.source = 'url_import'
        else:
            db.add(ItemUrlMapping(
                platform=platform, item_id=item_id, item_url=url, model_id=model_id, price=price,
                source='url_import',
            ))
        imported += 1

    db.commit()
    return {"imported": imported, "skipped": skipped, "errors": errors[:20]}


def _filtered_url_mappings(
    db: Session,
    current_user: User,
    *,
    keyword: str | None = None,
    platform: str | None = None,
    brand: str | None = None,
    category_code: str | None = None,
    year: int | None = None,
    month: int | None = None,
    start_month: int | None = None,
    end_month: int | None = None,
    enabled: bool | None = None,
    processing_month: int | None = None,
    include_ids: list[int] | None = None,
    exclude_ids: list[int] | None = None,
):
    """列表、预览计数和删除共用筛选口径，品类及品牌与页面回显一致。"""
    if include_ids is not None and exclude_ids:
        raise HTTPException(422, "不能同时指定勾选和取消勾选的记录")
    for value in (start_month, end_month):
        if value is not None and not (101 <= value <= 999912 and 1 <= value % 100 <= 12):
            raise HTTPException(422, "月份范围须为有效年月，如 202610")
    if start_month is not None and end_month is not None and start_month > end_month:
        raise HTTPException(422, "开始月份不能晚于结束月份")
    processing_month = resolve_processing_month(processing_month)
    visible_codes = _visible_url_mapping_category_codes(db, current_user)
    q = db.query(ItemUrlMapping).outerjoin(ModelRecord, ItemUrlMapping.model_id == ModelRecord.id).filter(
        or_(ItemUrlMapping.brand_code.isnot(None), ItemUrlMapping.model_id.isnot(None))
    )
    legacy_headphone_filter = and_(
        ItemUrlMapping.model_id.is_(None),
        ItemUrlMapping.brand_code.isnot(None),
        ItemUrlMapping.source.is_(None),
        ItemUrlMapping.platform.in_(_LEGACY_HEADPHONE_PLATFORMS),
    )
    effective_category = func.coalesce(
        ItemUrlMapping.category_code,
        ModelRecord.category_code,
        case((legacy_headphone_filter, "headphone")),
    )
    if visible_codes is not None:
        q = q.filter(or_(
            effective_category.in_(visible_codes),
            and_(ItemUrlMapping.model_id.is_(None), effective_category.is_(None)),
        ))
    if platform:
        q = q.filter(ItemUrlMapping.platform == platform)
    if year is not None:
        q = q.filter(ItemUrlMapping.data_year == year)
    if month is not None:
        q = q.filter(ItemUrlMapping.data_month == month)
    mapping_month = ItemUrlMapping.data_year * 100 + ItemUrlMapping.data_month
    if start_month is not None:
        q = q.filter(mapping_month >= start_month)
    if end_month is not None:
        q = q.filter(mapping_month <= end_month)
    if enabled is not None:
        q = q.filter(enabled_expression(processing_month) if enabled else ~enabled_expression(processing_month))
    effective_brand = case(
        (ModelRecord.id.isnot(None), ModelRecord.brand_code),
        else_=ItemUrlMapping.brand_code,
    )
    if brand:
        brand_kw = f"%{brand}%"
        q = q.filter(or_(effective_brand.ilike(brand_kw), ModelRecord.brand_name.ilike(brand_kw)))
    if keyword:
        kw = f"%{keyword}%"
        q = q.filter(
            or_(
                ItemUrlMapping.item_id.ilike(kw),
                ModelRecord.model_code.ilike(kw),
                effective_brand.ilike(kw),
                ModelRecord.brand_name.ilike(kw),
            )
        )
    if category_code:
        q = q.filter(effective_category == category_code)
    if include_ids is not None:
        q = q.filter(ItemUrlMapping.id.in_(include_ids))
    if exclude_ids:
        q = q.filter(ItemUrlMapping.id.notin_(exclude_ids))
    return q


@router.get("", response_model=PaginatedResponse)
def list_url_mappings(
    keyword: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    category_code: Optional[str] = Query(None),
    year: Optional[int] = Query(None, ge=1, le=9999),
    month: Optional[int] = Query(None, ge=1, le=12),
    start_month: Optional[int] = Query(None),
    end_month: Optional[int] = Query(None),
    enabled: Optional[bool] = Query(None),
    processing_month: Optional[int] = Query(None),
    require_category: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if require_category and not category_code:
        raise HTTPException(status_code=400, detail="请先选择品类")
    processing_month = resolve_processing_month(processing_month)
    q = _filtered_url_mappings(
        db, current_user, keyword=keyword, platform=platform, brand=brand,
        category_code=category_code, year=year, month=month,
        start_month=start_month, end_month=end_month, enabled=enabled, processing_month=processing_month,
    )
    total = q.count()
    rows = (
        q.options(joinedload(ItemUrlMapping.model).joinedload(ModelRecord.category))
        .order_by(ItemUrlMapping.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    enabled_ids = {rid for rid, in db.query(ItemUrlMapping.id).filter(
        ItemUrlMapping.id.in_([r.id for r in rows]), enabled_expression(processing_month),
    ).all()} if rows else set()
    record_category_codes = {m.category_code for m in rows if m.category_code}
    category_by_code = {
        c.code: c
        for c in db.query(Category).filter(Category.code.in_(record_category_codes)).all()
    } if record_category_codes else {}
    return PaginatedResponse(
        total=total, page=page, page_size=page_size,
        items=[_to_out(r, category_by_code.get(r.category_code), processing_month, effective_enabled=r.id in enabled_ids) for r in rows],
    )


@router.post("", response_model=ItemUrlMappingOut)
def create_url_mapping(
    payload: ItemUrlMappingIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    model_for_brand = db.query(ModelRecord).filter_by(id=payload.model_id).first() if payload.model_id else None
    if not model_for_brand:
        raise HTTPException(404, "型号不存在")
    _ensure_url_mapping_model_visible(db, current_user, model_for_brand)
    existing = db.query(ItemUrlMapping).filter_by(
        platform=payload.platform, item_id=payload.item_id,
        data_period=mapping_period(payload.data_year, payload.data_month)
    ).first()
    if existing:
        raise HTTPException(409, "该平台、商品ID和确认月份的映射已存在，请编辑对应月份记录")
    m = ItemUrlMapping(
        platform=payload.platform,
        item_id=payload.item_id,
        item_url=payload.item_url,
        brand_code=model_for_brand.brand_code if model_for_brand else payload.brand_code,
        model_id=payload.model_id,
        category_code=payload.category_code or (model_for_brand.category_code if model_for_brand else None),
        price=payload.price,
        source='manual',
        data_year=payload.data_year,
        data_month=payload.data_month,
    )
    db.add(m)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该平台、商品ID和确认月份的映射已存在")
    db.refresh(m)
    return _to_out(m)


@router.put("/{mapping_id}", response_model=ItemUrlMappingOut)
def update_url_mapping(
    mapping_id: int,
    payload: ItemUrlMappingIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    m = db.query(ItemUrlMapping).filter_by(id=mapping_id).first()
    if not m:
        raise HTTPException(404, "映射记录不存在")
    existing_model = db.query(ModelRecord).filter_by(id=m.model_id).first() if m.model_id else None
    _ensure_url_mapping_model_visible(db, current_user, existing_model)
    model_for_brand = db.query(ModelRecord).filter_by(id=payload.model_id).first() if payload.model_id else None
    if not model_for_brand:
        raise HTTPException(404, "型号不存在")
    _ensure_url_mapping_model_visible(db, current_user, model_for_brand)
    m.platform = payload.platform
    m.item_id = payload.item_id
    m.item_url = payload.item_url
    m.brand_code = model_for_brand.brand_code if model_for_brand else payload.brand_code
    m.model_id = payload.model_id
    m.category_code = payload.category_code or (model_for_brand.category_code if model_for_brand else None)
    m.price = payload.price
    for name in ("data_year", "data_month"):
        if name in payload.model_fields_set:
            setattr(m, name, getattr(payload, name))
    m.updated_at = datetime.utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "目标月份已有该链接映射，未覆盖任何记录")
    db.refresh(m)
    return _to_out(m)


@router.delete("/{mapping_id}")
def delete_url_mapping(
    mapping_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    m = db.query(ItemUrlMapping).filter_by(id=mapping_id).first()
    if not m:
        raise HTTPException(404, "映射记录不存在")
    existing_model = db.query(ModelRecord).filter_by(id=m.model_id).first() if m.model_id else None
    _ensure_url_mapping_model_visible(db, current_user, existing_model)
    db.delete(m)
    db.commit()
    return {"deleted": True}


@router.get("/category-count")
def url_mapping_category_count(
    category_code: str = Query(..., min_length=1),
    platform: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    year: Optional[int] = Query(None, ge=1, le=9999),
    month: Optional[int] = Query(None, ge=1, le=12),
    start_month: Optional[int] = Query(None),
    end_month: Optional[int] = Query(None),
    enabled: Optional[bool] = Query(None),
    processing_month: Optional[int] = Query(None),
    include_ids: Optional[list[PositiveInt]] = Query(None),
    exclude_ids: Optional[list[PositiveInt]] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_url_mapping_category_visible(db, current_user, category_code)
    count = _filtered_url_mappings(
        db, current_user, category_code=category_code, platform=platform,
        brand=brand, keyword=keyword, year=year, month=month,
        start_month=start_month, end_month=end_month, enabled=enabled, processing_month=processing_month,
        include_ids=include_ids, exclude_ids=exclude_ids,
    ).count()
    return {"category_code": category_code, "count": count}


@router.post("/bulk-delete")
def bulk_delete_url_mappings(
    payload: UrlMappingBulkDeletePayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """按筛选及跨页勾选范围删除映射，保留型号等其他业务数据。"""
    _ensure_url_mapping_category_visible(db, current_user, payload.category_code)
    q = _filtered_url_mappings(
        db, current_user, **payload.model_dump(exclude={"expected_count"}),
    )
    ids = [row[0] for row in q.with_entities(ItemUrlMapping.id).with_for_update().all()]
    if payload.expected_count is not None and len(ids) != payload.expected_count:
        raise HTTPException(409, "筛选结果数量已变化，请重新打开批量删除并确认")
    deleted = 0
    chunk_size = 1000
    for start in range(0, len(ids), chunk_size):
        chunk = ids[start:start + chunk_size]
        deleted += (
            db.query(ItemUrlMapping)
            .filter(ItemUrlMapping.id.in_(chunk))
            .delete(synchronize_session=False)
        )
    db.commit()
    return {"category_code": payload.category_code, "deleted": deleted}


@router.post("/bulk-status")
def bulk_set_url_mapping_status(
    payload: UrlMappingBulkStatusPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """按当前品类、月份等筛选及跨页勾选批量启停，不改变型号或已有结果。"""
    _ensure_url_mapping_category_visible(db, current_user, payload.category_code)
    q = _filtered_url_mappings(
        db, current_user, **payload.model_dump(exclude={"expected_count", "is_enabled"}),
    )
    ids = [row[0] for row in q.with_entities(ItemUrlMapping.id).with_for_update().all()]
    if payload.expected_count is not None and len(ids) != payload.expected_count:
        raise HTTPException(409, "筛选结果数量已变化，请刷新后重试")
    updated = 0
    for start in range(0, len(ids), 1000):
        updated += db.query(ItemUrlMapping).filter(
            ItemUrlMapping.id.in_(ids[start:start + 1000]),
            or_(ItemUrlMapping.enablement_auto != int(payload.is_enabled is None),
                ItemUrlMapping.is_enabled != int(payload.is_enabled is not False)),
        ).update({ItemUrlMapping.is_enabled: int(payload.is_enabled is not False),
                  ItemUrlMapping.enablement_auto: int(payload.is_enabled is None)}, synchronize_session=False)
    db.commit()
    return {"category_code": payload.category_code, "matched": len(ids), "updated": updated,
            "is_enabled": payload.is_enabled}
