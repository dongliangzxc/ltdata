"""
导出服务：基于型号匹配结果，按品类分 Sheet 导出。
- 已匹配/已确认的条目 → 按 category_name 分 Sheet，含动态规格列
- 待确认条目 → 单独"待确认" Sheet，无规格列
- URL 映射待确认（text_only）→ 按品类分 Sheet，命名"{品类}-URL映射待确认"
- 争议复核 / 已排除 / 已忽略 → 分别一个总 Sheet，基础列
- 干扰项过滤 → 单独 Sheet，基础列 + 命中关键词/规则/原因；仅导出未恢复项
- 规格列按品类过滤：每个 Sheet 只显示本品类（category_code）的规格列
- 约定：models.category_name 与 metadata_specs.category_code 使用相同的品类码（如 SOUNDBAR）
- 规格值从 model_specs 查询
"""
from app.services.data_period import export_week
import uuid
from pathlib import Path

from openpyxl import Workbook
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.services.brand_display import first_brand_text
from app.services.price_values import display_price
from app.models.schemas import (
    MatchResult, RawDataRecord, ModelRecord,
    ModelSpec, MetadataSpec,
    Category, CleanJobRecord, FilteredItem,
    CleanedDataRecord, BrandRecord,
)
from app.core.config import settings
from app.services.custom_fields import (
    load_fields_by_category,
    resolve_effective_values,
)

# 基础列：字段名 → 中文表头
BASE_COLS = [
    ("platform",      "平台"),
    ("month",         "月"),
    ("week_of_month", "周"),
    ("category_lv1",  "Lv1类目名称"),
    ("category_lv2",  "Lv2类目名称"),
    ("category_lv3",  "Lv3类目名称"),
    ("category_lv4",  "Lv4类目名称"),
    ("category_lv5",  "Lv5类目名称"),
    ("item_id",       "宝贝ID"),
    ("item_url",      "宝贝链接"),
    ("item_name",     "宝贝名称"),
    ("item_image",    "宝贝图片"),
    ("ref_price",     "参考价格"),
    ("brand_raw",     "宝贝品牌"),
    ("shop_name",     "宝贝店铺名称"),
    ("sales_qty",     "销量"),
    ("sales_amount",  "销售额"),
    ("price",         "价格"),
    ("brand_std",     "原品牌"),
    ("brand_name",    "入库品牌"),
    ("model_name",    "型号"),
]

BASE_FIELD_NAMES = [f for f, _ in BASE_COLS]
BASE_CN_NAMES    = [cn for _, cn in BASE_COLS]
ATTRS_SHEET = "待补型号属性"
STAGED_HEADERS = BASE_CN_NAMES + ["产品系列", "型号ID"]

# 「已处理」Sheet 的品类扩展字段列（取 models 对应列）
MATCHED_EXTRA_COLS = [
    ("series", "产品系列"),
]
MATCHED_EXTRA_FIELD_NAMES = [f for f, _ in MATCHED_EXTRA_COLS]
MATCHED_EXTRA_CN_NAMES    = [cn for _, cn in MATCHED_EXTRA_COLS]

# 「已处理」Sheet 的调整口径列：原始价格/销量/销售额之外，同时保留调整后值。
MATCHED_ADJUSTMENT_COLS = [
    ("price_coefficient",  "价格调整系数"),
    ("adjusted_price",     "调整后价格"),
    ("sales_coefficient",  "销量调整系数"),
    ("adjusted_sales_qty", "调整后销量"),
    ("adjusted_sales_amount", "调整后销售额"),
]
MATCHED_ADJUSTMENT_FIELD_NAMES = [f for f, _ in MATCHED_ADJUSTMENT_COLS]
MATCHED_ADJUSTMENT_CN_NAMES = [cn for _, cn in MATCHED_ADJUSTMENT_COLS]


def _matched_base_field_names() -> list[str]:
    """「已处理」Sheet 列顺序：品牌 → 产品系列 → 机型（系列插在「型号」之前）。"""
    names = []
    for f in BASE_FIELD_NAMES:
        if f == "model_name":
            names.extend(MATCHED_EXTRA_FIELD_NAMES)
        names.append(f)
    return names


def _matched_base_cn_names() -> list[str]:
    names = []
    for cn in BASE_CN_NAMES:
        if cn == "型号":
            names.extend(MATCHED_EXTRA_CN_NAMES)
        names.append(cn)
    return names


PAGE_SIZE = 5000
EXPORTABLE_CLEAN_JOB_STATUSES = ("reviewing", "done", "published")

# 已确认的历史字段改名：表头继续采用当前定义，仅读取同品类的旧值。
# 当前名称存在（包括人工清空）时优先，避免旧值覆盖新的维护结果。
SPEC_NAME_ALIASES = {
    "camera": {
        "使用场景": "使用场所",
        "双目/多目": "单目&多目",
        "是否带屏": "大屏",
    },
    "smart_lock": {
        "续航方式": "续航方案",
        "人员检测": "人员监测",
        "人脸识别": "人脸识别开锁",
        "指静脉": "指静脉开锁",
        "掌静脉": "掌静脉开锁",
    },
}


def _export_spec_value(category_code: str, specs: dict[str, str], name: str):
    if name in specs:
        return specs[name]
    legacy_name = SPEC_NAME_ALIASES.get(category_code, {}).get(name)
    return specs.get(legacy_name, "") if legacy_name else ""


def _iter_keyset(query, id_col, page_size: int = PAGE_SIZE):
    """按主键升序 keyset 分页遍历查询结果。

    用 ``id > last_id`` 游标替代 ``OFFSET``：深分页时 OFFSET 会让 MySQL
    每页都从头扫描 offset 行（对几十万行任务呈平方级放大，是导出时磁盘
    读 BPS 冲高的主因），游标分页每页只扫描本页数据。
    """
    last_id = None
    while True:
        page_query = query.filter(id_col > last_id) if last_id is not None else query
        rows = page_query.order_by(id_col).limit(page_size).all()
        if not rows:
            break
        yield rows
        last_id = rows[-1][0].id
        if len(rows) < page_size:
            break


def _sheet_name(name: str, used_names: set[str]) -> str:
    base = (name or "Sheet")[:31]
    candidate = base
    index = 2
    while candidate in used_names:
        suffix = f"_{index}"
        candidate = f"{base[:31 - len(suffix)]}{suffix}"
        index += 1
    used_names.add(candidate)
    return candidate


def _base_row(
    rd: RawDataRecord,
    model: ModelRecord | None = None,
    brand_name_fallback: str | None = None,
    brand_name_override: str | None = None,
    match_result: MatchResult | None = None,
    cleaned: CleanedDataRecord | None = None,
) -> dict:
    row = {}
    for field in BASE_FIELD_NAMES + MATCHED_EXTRA_FIELD_NAMES + MATCHED_ADJUSTMENT_FIELD_NAMES:
        if field == "price":
            row[field] = display_price(rd)
        elif field == "brand_std":
            row[field] = rd.brand_std or rd.brand_raw or ""
        elif field == "model_code":
            row[field] = model.model_code if model else ""
        elif field == "brand_name":
            if brand_name_override is not None:
                row[field] = first_brand_text(brand_name_override) or ""
            elif model:
                # 型号品牌名称可能为空（如自动建号只写了品牌码），回退品牌码，
                # 再退回清洗品牌，避免已匹配数据「入库品牌」为空。
                row[field] = first_brand_text(model.brand_name, model.brand_code, brand_name_fallback) or ""
            else:
                row[field] = first_brand_text(brand_name_fallback) or ""
        elif field == "model_name":
            # 型号名称可能为空（如 URL 映射导入自动建号、历史数据未补别名），
            # 此时回退到型号码，避免已匹配数据导出时「型号」整列为空。
            row[field] = (model.model_name or model.model_code or "") if model else ""
        elif field == "series":
            row[field] = model.series if model else ""
        elif field == "price_coefficient":
            if match_result and match_result.adjusted_price is not None and rd.price not in (None, 0):
                row[field] = round(float(match_result.adjusted_price) / float(rd.price), 4)
            else:
                row[field] = None
        elif field == "adjusted_price":
            row[field] = (
                float(match_result.adjusted_price)
                if match_result and match_result.adjusted_price is not None
                else float(rd.price) if rd.price is not None else None
            )
        elif field == "sales_coefficient":
            row[field] = (
                float(match_result.sales_coefficient)
                if match_result and match_result.sales_coefficient is not None
                else None
            )
        elif field == "adjusted_sales_qty":
            base_qty = (
                cleaned.corrected_sales_qty
                if cleaned and cleaned.corrected_sales_qty is not None
                else rd.sales_qty
            )
            coefficient = match_result.sales_coefficient if match_result else None
            row[field] = (
                round(base_qty * float(coefficient))
                if base_qty is not None and coefficient is not None
                else base_qty
            )
        elif field == "adjusted_sales_amount":
            base_amount = (
                cleaned.corrected_sales_amount
                if cleaned and cleaned.corrected_sales_amount is not None
                else rd.sales_amount
            )
            coefficient = match_result.sales_coefficient if match_result else None
            row[field] = (
                round(float(base_amount) * float(coefficient), 2)
                if base_amount is not None and coefficient is not None
                else float(base_amount) if base_amount is not None else None
            )
        else:
            row[field] = export_week(getattr(rd, field, None)) if field == "week_of_month" else getattr(rd, field, None)
    return row


def _cleaned_brand_info(
    db: Session, clean_job_ids: list[int]
) -> tuple[dict[tuple[int, int], str], dict[tuple[int, int], str], dict[str, str | None]]:
    """返回：
    - fallback（无型号行「入库品牌」）= cleaned_data.brand_std → brand_name
    - manual（「只清洗品牌」人工设的品牌，与自动值不同时）= brand_code
    - brand_names：brand_code → brand_name（用于把人工品牌码映射成品牌名）
    """
    from app.services.data_cleaner import _load_brand_alias_map

    rows = (
        db.query(
            CleanedDataRecord.clean_job_id,
            CleanedDataRecord.raw_data_id,
            CleanedDataRecord.brand_std,
            RawDataRecord.brand_raw,
            RawDataRecord.brand_std,
        )
        .join(RawDataRecord, CleanedDataRecord.raw_data_id == RawDataRecord.id)
        .filter(CleanedDataRecord.clean_job_id.in_(clean_job_ids))
        .all()
    )
    if not rows:
        return {}, {}, {}
    codes = {cd_std for _, _, cd_std, _, _ in rows if cd_std}
    brand_names = {
        code: name
        for code, name in db.query(BrandRecord.brand_code, BrandRecord.brand_name)
        .filter(BrandRecord.brand_code.in_(codes))
        .all()
    }
    alias_map = _load_brand_alias_map(db)
    actionable_rows = (
        db.query(MatchResult.clean_job_id, MatchResult.raw_data_id)
        .filter(
            MatchResult.clean_job_id.in_(clean_job_ids),
            MatchResult.match_status.in_(("pending", "text_only", "disputed")),
            MatchResult.is_disabled == 0,
        )
        .all()
    )
    actionable_keys = {(job_id, raw_id) for job_id, raw_id in actionable_rows}
    fallback: dict[tuple[int, int], str] = {}
    manual: dict[tuple[int, int], str] = {}
    for job_id, raw_id, cd_std, rd_raw, rd_std in rows:
        if not cd_std:
            continue
        key = (job_id, raw_id)
        fallback[key] = first_brand_text(brand_names.get(cd_std), cd_std)
        auto = rd_std
        if rd_raw:
            hit = alias_map.get(rd_raw.upper())
            if hit:
                auto = hit
        if not auto:
            auto = rd_raw
        if cd_std != auto and key in actionable_keys:
            manual[key] = cd_std
    return fallback, manual, brand_names


def _spec_map_for_models(db: Session, model_ids: list[int]) -> dict[int, dict[str, str]]:
    spec_map: dict[int, dict[str, str]] = {}
    if not model_ids:
        return spec_map
    spec_rows = db.query(ModelSpec).filter(ModelSpec.model_id.in_(model_ids)).all()
    for s in spec_rows:
        spec_map.setdefault(s.model_id, {})[s.spec_name] = s.spec_value or ""
    return spec_map



def _job_months(job: CleanJobRecord) -> set[int]:
    scope = job.source_scope
    months = []
    if isinstance(scope, dict):
        scope_months = scope.get("months")
        if isinstance(scope_months, list):
            months = scope_months
    if not months:
        month = getattr(job, "month", None)
        if month is not None:
            months = [month]
    parsed: set[int] = set()
    for month in months:
        try:
            parsed.add(int(month))
        except (TypeError, ValueError):
            continue
    return parsed


def _filter_clean_job_ids(
    db: Session,
    *,
    months: list[int],
    category_code: str,
    platforms: list[str],
    period_type: str = "month",
    weeks: list[int] | None = None,
    include_unfinished: bool = False,
) -> list[int]:
    month_set = {int(month) for month in months}
    category_code = str(category_code).strip()
    platform_set = {str(platform).strip() for platform in platforms if str(platform).strip()}
    jobs = (
        db.query(CleanJobRecord)
        .filter(
            CleanJobRecord.status.in_(EXPORTABLE_CLEAN_JOB_STATUSES + (("queued", "created", "cleaning", "matching", "processing", "failed", "error") if include_unfinished else ())),
            CleanJobRecord.category_code.isnot(None),
            CleanJobRecord.platform.isnot(None),
        )
        .order_by(CleanJobRecord.id)
        .all()
    )
    return [
        job.id
        for job in jobs
        if str(job.category_code or "").strip() == category_code
        and str(job.platform or "").strip() in platform_set
        and _job_months(job).intersection(month_set)
        and (bool(job.week_of_month) == (period_type == "week"))
        and (not weeks or job.week_of_month in weeks)
    ]


def export_match_job(
    db: Session,
    clean_job_id: int,
    filename_prefix: str = "已处理数据",
) -> list[dict]:
    return _export_match_jobs(db, [clean_job_id], filename_prefix)


def export_match_filters(
    db: Session,
    months: list[int],
    category_code: str,
    platforms: list[str],
    period_type: str = "month",
    weeks: list[int] | None = None,
    filename_prefix: str = "已处理数据",
) -> list[dict]:
    clean_job_ids = _filter_clean_job_ids(
        db,
        months=months,
        category_code=category_code,
        platforms=platforms,
        period_type=period_type,
        weeks=weeks,
    )
    if not clean_job_ids:
        return []
    return _export_match_jobs(db, clean_job_ids, filename_prefix)


def _export_match_jobs(
    db: Session,
    clean_job_ids: list[int],
    filename_prefix: str = "已处理数据",
) -> list[dict]:
    """
    生成导出文件，返回 [{"filename": ..., "token": ..., "path": ..., "rows": ..., "pending_rows": ...}]
    """
    cat_map: dict[str, str] = {
        c.code: c.name
        for c in db.query(Category).all()
    }
    custom_fields_by_category = load_fields_by_category(db, export_only=True)

    all_spec_defs = db.query(MetadataSpec).order_by(MetadataSpec.category_code, MetadataSpec.sort_order, MetadataSpec.spec_name, MetadataSpec.id).all()
    category_spec_names: dict[str, list[str]] = {}
    for s in all_spec_defs:
        category_spec_names.setdefault(s.category_code, []).append(s.spec_name)

    matched_query = (
        db.query(MatchResult, RawDataRecord, ModelRecord, CleanedDataRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .join(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .outerjoin(
            CleanedDataRecord,
            and_(
                CleanedDataRecord.clean_job_id == MatchResult.clean_job_id,
                CleanedDataRecord.raw_data_id == MatchResult.raw_data_id,
            ),
        )
        .filter(
            MatchResult.clean_job_id.in_(clean_job_ids),
            MatchResult.match_status.in_(["url_matched", "matched", "confirmed", "ai_confirmed"]),
            MatchResult.is_disabled == 0,
        )
    )
    pending_query = (
        db.query(MatchResult, RawDataRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .filter(
            MatchResult.clean_job_id.in_(clean_job_ids),
            MatchResult.match_status == "pending",
            MatchResult.is_disabled == 0,
        )
    )
    text_only_query = (
        db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .join(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .filter(
            MatchResult.clean_job_id.in_(clean_job_ids),
            MatchResult.match_status == "text_only",
            MatchResult.is_disabled == 0,
        )
    )
    # 争议复核 / 已排除：可能未绑定 model_id，使用外连接
    disputed_query = (
        db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .filter(
            MatchResult.clean_job_id.in_(clean_job_ids),
            MatchResult.match_status == "disputed",
            MatchResult.is_disabled == 0,
        )
    )
    excluded_query = (
        db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .filter(
            MatchResult.clean_job_id.in_(clean_job_ids),
            MatchResult.match_status == "excluded",
            MatchResult.is_disabled == 0,
        )
    )
    ignored_query = (
        db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .filter(
            MatchResult.clean_job_id.in_(clean_job_ids),
            MatchResult.match_status == "ignored",
            MatchResult.is_disabled == 0,
        )
    )
    # 干扰项过滤：来自独立表 filtered_items，仅导出未恢复条目
    filtered_query = (
        db.query(FilteredItem, RawDataRecord)
        .join(RawDataRecord, FilteredItem.raw_data_id == RawDataRecord.id)
        .filter(
            FilteredItem.clean_job_id.in_(clean_job_ids),
            FilteredItem.is_recovered == 0,
        )
    )

    staged_queries = {
        status: db.query(MatchResult, RawDataRecord, ModelRecord)
        .join(RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id)
        .outerjoin(ModelRecord, MatchResult.model_id == ModelRecord.id)
        .filter(MatchResult.clean_job_id.in_(clean_job_ids), MatchResult.match_status == status,
                MatchResult.is_disabled == 0)
        for status in ("model_pending", "attrs_pending")
    }
    staged_counts = {status: query.count() for status, query in staged_queries.items()}
    matched_total = matched_query.count()
    pending_total = pending_query.count()
    text_only_total = text_only_query.count()
    disputed_total = disputed_query.count()
    excluded_total = excluded_query.count()
    ignored_total = ignored_query.count()
    filtered_total = filtered_query.count()
    if (matched_total == 0 and pending_total == 0 and text_only_total == 0
            and disputed_total == 0 and excluded_total == 0 and ignored_total == 0
            and filtered_total == 0 and not sum(staged_counts.values())):
        return []

    export_dir = Path(settings.EXPORT_DIR)
    token = uuid.uuid4().hex
    safe_name = f"{filename_prefix}.xlsx"
    file_path = export_dir / f"{token}_{safe_name}"

    used_sheet_names: set[str] = set()
    category_sheets: dict[str, tuple] = {}
    text_only_sheets: dict[str, tuple] = {}
    workbook = Workbook(write_only=True)

    def get_category_sheet(cat: str, cat_code: str):
        if cat not in category_sheets:
            spec_names = [
                sn for sn in category_spec_names.get(cat_code, [])
                if sn not in MATCHED_EXTRA_CN_NAMES
            ]
            custom_fields = custom_fields_by_category.get(cat_code, [])
            worksheet = workbook.create_sheet(title=_sheet_name(f"{cat}-已处理", used_sheet_names))
            worksheet.append(
                _matched_base_cn_names()
                + [field.field_label for field in custom_fields]
                + MATCHED_ADJUSTMENT_CN_NAMES
                + spec_names
            )
            category_sheets[cat] = (worksheet, spec_names, custom_fields)
        return category_sheets[cat]

    def get_text_only_sheet(cat: str, cat_code: str):
        if cat not in text_only_sheets:
            custom_fields = custom_fields_by_category.get(cat_code, [])
            worksheet = workbook.create_sheet(title=_sheet_name(f"{cat}-URL映射待确认", used_sheet_names))
            worksheet.append(BASE_CN_NAMES + [field.field_label for field in custom_fields])
            text_only_sheets[cat] = (worksheet, custom_fields)
        return text_only_sheets[cat]

    cleaned_brand_names, manual_brands, brand_names = _cleaned_brand_info(db, clean_job_ids)

    def _brand_override(job_id: int, raw_id: int) -> str | None:
        code = manual_brands.get((job_id, raw_id))
        if not code:
            return None
        return first_brand_text(brand_names.get(code), code)

    for matched_rows in _iter_keyset(matched_query, MatchResult.id):
        spec_map = _spec_map_for_models(db, list({mr.model_id for mr, _, _, _ in matched_rows}))
        page_custom_values = resolve_effective_values(
            db,
            [
                {
                    "match_result_id": mr.id,
                    "category_code": model.category_code or "",
                    "item_name": rd.item_name,
                }
                for mr, rd, model, _cleaned in matched_rows
            ],
            custom_fields_by_category,
        )
        for mr, rd, model, cleaned in matched_rows:
            row = _base_row(
                rd, model,
                brand_name_fallback=cleaned_brand_names.get((mr.clean_job_id, rd.id)),
                brand_name_override=_brand_override(mr.clean_job_id, rd.id),
                match_result=mr,
                cleaned=cleaned,
            )
            cat_code = model.category_code or ""
            cat = cat_map.get(cat_code, cat_code) or "未知品类"
            worksheet, spec_names, custom_fields = get_category_sheet(cat, cat_code)
            model_specs = {**spec_map.get(mr.model_id, {}), **(mr.task_specs or {})}
            custom_values = page_custom_values.get(mr.id, {})
            worksheet.append(
                [row.get(field) for field in _matched_base_field_names()]
                + [
                    custom_values.get(field.field_key, {}).get("value") or ""
                    for field in custom_fields
                ]
                + [row.get(field) for field in MATCHED_ADJUSTMENT_FIELD_NAMES]
                + [_export_spec_value(cat_code, model_specs, sn) for sn in spec_names]
            )

    pending_sheet = None
    for pending_rows in _iter_keyset(pending_query, MatchResult.id):
        if pending_sheet is None:
            pending_sheet = workbook.create_sheet(title=_sheet_name("待确认", used_sheet_names))
            pending_sheet.append(BASE_CN_NAMES)
        for mr, rd in pending_rows:
            row = _base_row(
                rd,
                brand_name_fallback=cleaned_brand_names.get((mr.clean_job_id, rd.id)),
                brand_name_override=_brand_override(mr.clean_job_id, rd.id),
            )
            pending_sheet.append([row.get(field) for field in BASE_FIELD_NAMES])

    for text_only_rows in _iter_keyset(text_only_query, MatchResult.id):
        page_custom_values = resolve_effective_values(
            db,
            [
                {
                    "match_result_id": mr.id,
                    "category_code": model.category_code or "",
                    "item_name": rd.item_name,
                }
                for mr, rd, model in text_only_rows
            ],
            custom_fields_by_category,
        )
        for mr, rd, model in text_only_rows:
            row = _base_row(
                rd, model,
                cleaned_brand_names.get((mr.clean_job_id, rd.id)),
                _brand_override(mr.clean_job_id, rd.id),
            )
            cat_code = model.category_code or ""
            cat = cat_map.get(cat_code, cat_code) or "未知品类"
            worksheet, custom_fields = get_text_only_sheet(cat, cat_code)
            custom_values = page_custom_values.get(mr.id, {})
            worksheet.append(
                [row.get(field) for field in BASE_FIELD_NAMES]
                + [
                    custom_values.get(field.field_key, {}).get("value") or ""
                    for field in custom_fields
                ]
            )

    def _write_simple_match_sheet(title: str, total: int, query):
        """争议复核 / 已排除等单表 Sheet：基础列 + 可选品牌/型号（model_id 可能为空）。"""
        if total == 0:
            return
        sheet = workbook.create_sheet(title=_sheet_name(title, used_sheet_names))
        sheet.append(BASE_CN_NAMES)
        for rows in _iter_keyset(query, MatchResult.id):
            for mr, rd, model in rows:
                row = _base_row(
                    rd, model,
                    cleaned_brand_names.get((mr.clean_job_id, rd.id)),
                    _brand_override(mr.clean_job_id, rd.id),
                )
                sheet.append([row.get(field) for field in BASE_FIELD_NAMES])

    _write_simple_match_sheet("争议复核", disputed_total, disputed_query)
    _write_simple_match_sheet("已排除", excluded_total, excluded_query)
    _write_simple_match_sheet("已忽略", ignored_total, ignored_query)
    for status, title in (("model_pending", "机型待核对"), ("attrs_pending", ATTRS_SHEET)):
        if staged_counts[status]:
            sheet = workbook.create_sheet(title=_sheet_name(title, used_sheet_names))
            sheet.append(STAGED_HEADERS)
            for batch in _iter_keyset(staged_queries[status], MatchResult.id):
                for mr, rd, model in batch:
                    row = _base_row(rd, model, cleaned_brand_names.get((mr.clean_job_id, rd.id)),
                                    _brand_override(mr.clean_job_id, rd.id))
                    sheet.append([row.get(field) for field in BASE_FIELD_NAMES]
                                 + [model.series if model else None, mr.model_id])

    if filtered_total > 0:
        FILTERED_EXTRA_COLS = ["命中关键词", "命中规则", "命中原因"]
        filtered_sheet = workbook.create_sheet(title=_sheet_name("干扰项过滤", used_sheet_names))
        filtered_sheet.append(BASE_CN_NAMES + FILTERED_EXTRA_COLS)
        for filtered_rows in _iter_keyset(filtered_query, FilteredItem.id):
            for fi, rd in filtered_rows:
                row = _base_row(rd)
                filtered_sheet.append(
                    [row.get(field) for field in BASE_FIELD_NAMES]
                    + [fi.matched_keyword or "", fi.intervention_rule_name or "", fi.matched_reason or ""]
                )

    workbook.save(str(file_path))

    return [{
        "filename": safe_name,
        "token": token,
        "path": str(file_path),
        "rows": matched_total,
        "pending_rows": pending_total,
    }]
