"""Read-only, monthly link comparisons over completed dispatch results."""
from typing import Literal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.schemas import DispatchItem, RawDataRecord as Raw
from app.services.dispatch_coverage import previous_month
from app.services.dispatch_scope import latest_done_batch_subquery


LinkSort = Literal["sales_desc", "sales_asc", "brand_asc", "brand_desc", "change_desc", "change_asc"]


def _monthly_links(db: Session, codes: list[str] | None):
    latest = latest_done_batch_subquery(db)
    dispatched = (
        select(DispatchItem.raw_data_id)
        .join(latest, DispatchItem.batch_id == latest.c.batch_id)
        .where(DispatchItem.raw_data_id.isnot(None))
    )
    if codes is not None:
        dispatched = dispatched.where(DispatchItem.category_code.in_(codes))
    # Membership, not a join: one raw row can belong to several visible categories.
    return db.query(Raw).filter(
        Raw.id.in_(dispatched), Raw.week_of_month == 0, func.trim(Raw.item_url) != "",
    )


def link_options(db: Session, codes: list[str] | None):
    rows = _monthly_links(db, codes).with_entities(Raw.month, func.lower(Raw.platform)).distinct()
    months, platforms = set(), set()
    for month, platform in rows:
        if month and 100001 <= month <= 999912 and 1 <= month % 100 <= 12 and month != 209902:
            months.add(month)
            if platform:
                platforms.add(platform)
    return {"months": sorted(months, reverse=True), "platforms": sorted(platforms)}


def link_comparison(
    db: Session, codes: list[str] | None, month: int, platform: str, brand: str,
    sales_min: int | None, sales_max: int | None, change_min: float | None,
    change_max: float | None, sort: LinkSort, page: int, page_size: int,
):
    months = [previous_month(month, i) for i in range(4)]
    source = _monthly_links(db, codes).filter(Raw.month.in_(months))
    if platform:
        source = source.filter(func.lower(Raw.platform) == platform.lower())

    url = func.trim(Raw.item_url)
    if db.get_bind().dialect.name == "mysql":
        # The default collation ignores case, whereas URL paths and queries may not.
        url = func.binary(url)
    current_id = func.max(case((Raw.month == month, Raw.id)))
    # No ELSE: distinguish a missing month from a dispatched row with NULL quantity.
    totals = [
        func.sum(case((Raw.month == m, func.coalesce(Raw.sales_qty, 0)))).label(f"qty{i}")
        for i, m in enumerate(months)
    ]
    grouped = (
        source.with_entities(current_id.label("current_id"), *totals)
        .group_by(func.lower(Raw.platform), func.coalesce(Raw.country_code, ""), url)
        .having(current_id.isnot(None)).subquery()
    )
    g = grouped.c
    # Read display fields from one current row. A changed brand never breaks history.
    name = func.coalesce(func.nullif(func.trim(Raw.brand_std), ""), func.trim(Raw.brand_raw), "")
    change = func.round((g.qty0 - g.qty1) * 100.0 / func.nullif(func.abs(g.qty1), 0), 2)
    query = db.query(
        g.current_id, Raw.item_url, Raw.item_name, Raw.platform, Raw.country_code,
        name.label("brand"), g.qty0, g.qty1, g.qty2, g.qty3, change.label("change_pct"),
    ).select_from(grouped).join(Raw, Raw.id == g.current_id)
    if brand:
        query = query.filter(func.lower(name).contains(brand.lower(), autoescape=True))
    for field, low, high in ((g.qty0, sales_min, sales_max), (change, change_min, change_max)):
        if low is not None:
            query = query.filter(field >= low)
        if high is not None:
            query = query.filter(field <= high)

    key, direction = sort.split("_")
    field = {"sales": g.qty0, "brand": func.lower(name), "change": change}[key]
    order = field.desc() if direction == "desc" else field.asc()
    # Window totals cover the entire filtered set without re-running the four-month scan.
    rows = (
        query.add_columns(func.count().over().label("total"), func.sum(g.qty0).over().label("sales"))
        .order_by(field.is_(None), order, g.current_id)
        .offset((page - 1) * page_size).limit(page_size).all()
    )
    if rows:
        count, sales = rows[0].total, rows[0].sales
    elif page > 1:
        count, sales = query.with_entities(func.count(), func.sum(g.qty0)).one()
    else:
        count, sales = 0, 0
    return {
        "months": months, "total": count, "sales_qty": int(sales or 0),
        "rows": [
            {
                "id": row.current_id, "item_url": row.item_url.strip(), "item_name": row.item_name,
                "platform": (row.platform or "").lower(), "country_code": row.country_code,
                "brand": row.brand, "sales": [int(q) if q is not None else None
                                             for q in (row.qty0, row.qty1, row.qty2, row.qty3)],
                "change_pct": float(row.change_pct) if row.change_pct is not None else None,
            }
            for row in rows
        ],
    }
