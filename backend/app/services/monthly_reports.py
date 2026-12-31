"""Bounded monthly pivots over published data. Dimensions never become raw SQL."""
from collections import defaultdict
from io import BytesIO
import re
from typing import Literal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func

from app.models.analytics_db import PublishedItem as Item, PublishedItemSpec as Spec
from app.models.schemas import CleanJobRecord as Job, MetadataSpec
from app.services.exporter import SPEC_NAME_ALIASES

FIELDS = {"brand": "品牌", "platform": "平台", "model": "型号", "shop": "店铺"}
METRICS = {
    "qty": "销量", "amount": "销额（元）", "avg": "均价（元）",
    "qty_share": "销量占比", "amount_share": "销额占比",
    "qty_yoy": "销量同比", "qty_mom": "销量环比",
    "amount_yoy": "销额同比", "amount_mom": "销额环比",
    "avg_yoy": "均价同比", "avg_mom": "均价环比",
}
MAX_CELLS = 50000


class Sheet(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=31)
    row: str
    column: str = ""
    metrics: list[str] = Field(min_length=1, max_length=len(METRICS))


class Design(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    basis: Literal["original", "corrected"] = "corrected"
    missing: Literal["blank", "legacy_zero"] = "blank"
    market: str | None = Field(default=None, max_length=8)
    platforms: list[str] = Field(default_factory=list, max_length=50)
    brands: list[str] = Field(default_factory=list, max_length=100)
    sheets: list[Sheet] = Field(min_length=1, max_length=12)


def fields(db, code):
    specs = db.query(MetadataSpec.spec_name).filter_by(category_code=code).order_by(
        MetadataSpec.sort_order, MetadataSpec.id)
    return {**FIELDS, **{"spec:" + name: name for name, in specs}}


def validate(design, labels):
    names = set()
    for s in design.sheets:
        if (s.name.casefold() in names or re.search(r"[\x00-\x1f\\/*?:\[\]]", s.name)
                or s.name.startswith("'") or s.name.endswith("'") or s.name.casefold() == "history"):
            raise ValueError("工作表名称重复或含 Excel 不支持的字符")
        names.add(s.name.casefold())
        if s.row not in labels or (s.column and s.column not in labels) or s.row == s.column:
            raise ValueError(f"请检查「{s.name}」的行列字段，不能重复或使用已移除的属性")
        if len(set(s.metrics)) != len(s.metrics) or not set(s.metrics) <= METRICS.keys():
            raise ValueError("指标无效或重复")
    if any(not v or len(v) > 200 or ILLEGAL_CHARACTERS_RE.search(v)
           for v in design.brands + design.platforms):
        raise ValueError("筛选值无效")


def source(db, analytics, category):
    # PublishedItem only stores a display name. A name can map to multiple codes.
    code = func.coalesce(func.nullif(Job.category_code, ""), Job.dispatch_category_code)
    jobs = [i for i, in db.query(Job.id).filter(code == category.code, Job.week_of_month == 0)]
    return analytics.query(Item).filter(Item.clean_job_id.in_(jobs), Item.week_of_month == 0,
                                        Item.category_name == category.name)


def display(*columns):
    return func.coalesce(*(func.nullif(func.trim(c), "") for c in columns), "（未填写）")


def dimensions():
    return {"brand": display(Item.brand_name, Item.brand_code), "platform": display(Item.platform),
            "model": display(Item.model_name, Item.model_code), "shop": display(Item.shop_name)}


def periods(month):
    return month, month - 100, month - 1 if month % 100 != 1 else month - 89


def aggregate(query, sheet, basis, months, code, missing="blank"):
    dims = dimensions()
    attrs = [f for f in (sheet.row, sheet.column) if f.startswith("spec:")]
    if attrs:
        # Collapse duplicate attribute rows before joining so neither quantity nor value is multiplied.
        scoped = query.with_entities(Item.id).subquery()
        names = set()
        def spec_value(name):
            names.add(name)
            current = func.max(case((Spec.spec_name == name, Spec.spec_value)))
            old = SPEC_NAME_ALIASES.get(code, {}).get(name)
            if not old:
                return current
            names.add(old)
            legacy = func.max(case((Spec.spec_name == old, Spec.spec_value)))
            present = func.count(case((Spec.spec_name == name, 1)))
            return case((present > 0, current), else_=legacy)

        specs = query.session.query(
            Spec.published_item_id,
            *(spec_value(key[5:]).label(f"s{i}") for i, key in enumerate(attrs))
        ).join(scoped, scoped.c.id == Spec.published_item_id).filter(
            Spec.spec_name.in_(names)
        ).group_by(Spec.published_item_id).subquery()
        query = query.outerjoin(specs, specs.c.published_item_id == Item.id)
        for i, key in enumerate(attrs):
            dims[key] = display(specs.c[f"s{i}"])
    axes = [dims[sheet.row]] + ([dims[sheet.column]] if sheet.column else [])
    qty, amount = Item.sales_qty, Item.sales_amount
    if basis == "corrected":
        qty = func.coalesce(Item.corrected_sales_qty, qty)
        amount = func.coalesce(Item.corrected_sales_amount, amount)
    if missing == "legacy_zero":
        qty, amount = func.coalesce(qty, 0), func.coalesce(amount, 0)
    groups = query.with_entities(
        Item.month, *axes, func.sum(qty), func.sum(amount), func.count(), func.count(qty), func.count(amount)
    ).group_by(Item.month, *axes).limit(MAX_CELLS + 1).all()
    if len(groups) > MAX_CELLS:
        raise ValueError("分组过多，请缩小品牌或平台范围")
    totals = defaultdict(lambda: [0, 0])
    rows, cols = set(), set()
    for g in groups:
        month, row, col = g[0], g[1], g[2] if sheet.column else None
        if month == months[0]:
            rows.add(row)
            cols.add(col)
        for r in (row, None):
            for c in ((col, None) if sheet.column else (None,)):
                t = totals[month, r, c]
                # A partial sum would make missing amounts look like free sales.
                for i in (0, 1):
                    if g[-2+i] != g[-3] or t[i] is None:
                        t[i] = None
                    else:
                        t[i] += g[-5+i]
    return totals, sorted(rows), sorted(cols) if sheet.column else []


def ratio(n, d):
    return float(n / d) if d and n is not None else None


def measure(t, key):
    if not t:
        return None
    return ratio(t[1], t[0]) if key == "avg" else t[0 if key == "qty" else 1]


def metric(totals, months, row, col, key):
    base, _, change = key.partition("_")
    value = measure(totals.get((months[0], row, col)), base)
    if change == "share":
        return ratio(value, measure(totals.get((months[0], None, col)), base))
    if change:
        previous = measure(totals.get((months[1 if change == "yoy" else 2], row, col)), base)
        growth = ratio(value, previous)
        return None if growth is None else growth - 1
    return float(value) if value is not None else None


def generate(db, analytics, category, month, design):
    labels = fields(db, category.code)
    validate(design, labels)
    months = periods(month)
    query = source(db, analytics, category).filter(Item.month.in_(months))
    for field, selected in (("brand", design.brands), ("platform", design.platforms)):
        if selected:
            query = query.filter(dimensions()[field].in_(selected))
    if design.market is not None:
        query = query.filter(Item.country_code == design.market)
    markets = query.with_entities(Item.country_code).distinct().limit(2).all()
    if len(markets) > 1:
        raise ValueError("本月或对比期涉及多个市场，请指定一个国家/地区后再生成")
    market = markets[0][0] if markets else ""
    qty, amount = Item.sales_qty, Item.sales_amount
    if design.basis == "corrected":
        qty, amount = func.coalesce(Item.corrected_sales_qty, qty), func.coalesce(Item.corrected_sales_amount, amount)
    missing = query.with_entities(Item.month, func.count(), func.count(qty), func.count(amount)).group_by(Item.month).all()
    notes = [f"{m} 共{n}条，缺销量{n-q}条、缺销额{n-a}条（覆盖率 {q/n:.1%} / {a/n:.1%}）"
             for m,n,q,a in sorted(missing) if n != q or n != a]
    report = {"missing": design.missing, "market": market, "warnings": notes, "category": category.name, "code": category.code, "month": month,
              "basis": design.basis, "platforms": design.platforms, "brands": design.brands, "sheets": []}
    remaining = MAX_CELLS
    for s in design.sheets:
        totals, rows, cols = aggregate(query, s, design.basis, months, category.code, design.missing)
        if not rows:
            raise ValueError("该月没有符合条件的已发布月度数据，请检查月份、筛选条件或发布状态")
        width = (len(cols) + 1) * len(s.metrics)
        remaining -= (len(rows) + 1) * (width + 1)
        if width > 200 or remaining < 0:
            raise ValueError("超过 200 个指标列或整份 5 万格，请减少指标或缩小筛选范围")
        columns = [(c, k) for c in cols + [None] for k in s.metrics]
        title = labels[s.row] + (" / " + labels[s.column] if cols else "")
        headers = [title] + [((c or "合计") + " · " if cols else "") + METRICS[k] for c, k in columns]
        report["sheets"].append({
            "name": s.name, "headers": headers, "metrics": [k for _, k in columns],
            "rows": [[r or "合计"] + [metric(totals, months, r, c, k) for c, k in columns]
                     for r in rows + [None]],
        })
    return report


def workbook(report):
    book = Workbook()
    book.remove(book.active)
    basis = "修正优先" if report["basis"] == "corrected" else "原始"
    caption = f'{report["month"]}  {report["category"]}（{report["code"]}）  {basis}'
    filters = "平台 " + ("、".join(report["platforms"]) or "全部") + "    品牌 " + ("、".join(report["brands"]) or "全部")
    filters += "    市场 " + (report.get("market") or "未标注")
    if report.get("warnings"):
        policy = "旧口径，缺值按零，仅供对账" if report.get("missing") == "legacy_zero" else "缺值不计为零，受影响指标留空"
        filters += f"    {policy}。" + "。".join(report["warnings"])
    for sheet in report["sheets"]:
        ws = book.create_sheet(sheet["name"])
        ws.freeze_panes = "B4"
        for i, row in enumerate([[caption], [filters], sheet["headers"], *sheet["rows"]], 1):
            for j, value in enumerate(row, 1):
                cell = ws.cell(i, j)
                if isinstance(value, str):
                    cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
                    cell.data_type = "s"  # Even a brand beginning with '=' is plain text.
                elif value is not None:
                    cell.value = value
                    key = sheet["metrics"][j - 2]
                    cell.number_format = "0.00%" if "_" in key else "#,##0" if key == "qty" else "#,##0.00"
                if i in (1, 3, len(sheet["rows"]) + 3):
                    cell.font = Font(bold=True, color="FFFFFF" if i == 3 else "133C67")
                    cell.fill = PatternFill("solid", fgColor="165CAB" if i == 3 else "E6F3FF")
                if i == 3:
                    ws.column_dimensions[get_column_letter(j)].width = min(65, max(22, 2 * len(value) + 4))
        for i in (1, 2):
            ws.merge_cells(start_row=i, end_row=i, start_column=1, end_column=ws.max_column)
    data = BytesIO()
    book.save(data)
    return data.getvalue()
