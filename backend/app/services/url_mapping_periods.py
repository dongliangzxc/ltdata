"""Monthly URL versions: an unknown period is distinct from every known month."""
from app.models.schemas import ItemUrlMapping
from app.services.url_mapping_enablement import confirmation_period, enabled_expression, mapping_priority


def mapping_period(year=None, month=None):
    return (year or 0) * 100 + (month or 0)


def mapping_period_query(db, platform, item_id, year=None, month=None):
    return db.query(ItemUrlMapping).filter(
        ItemUrlMapping.platform == platform, ItemUrlMapping.item_id == item_id,
        ItemUrlMapping.data_period == mapping_period(year, month),
    )


def write_confirmed_mapping(db, raw, model, source="match_confirm"):
    """Atomic upsert of only the raw row's business month; preserve manual mode."""
    if not raw or not raw.platform or not raw.item_id or not raw.item_url:
        return False
    period = confirmation_period(raw.month)
    existing = mapping_period_query(db, raw.platform, raw.item_id, **{
        "year": period.get("data_year"), "month": period.get("data_month"),
    }).first()
    changed = existing is None or (existing.model_id, existing.brand_code, existing.item_url) != (model.id, model.brand_code, raw.item_url)
    from app.services.url_mapping_importer import upsert_url_import_rows
    upsert_url_import_rows(db, [dict(
        platform=raw.platform, item_id=raw.item_id, item_url=raw.item_url,
        model_id=model.id, brand_code=model.brand_code, category_code=model.category_code,
        price=raw.price, source=source, data_year=period.get("data_year"), data_month=period.get("data_month"),
    )], {"data_year", "data_month"}, update_url=True)
    # Direct SQL upserts must also refresh already-loaded ORM instances.
    if existing is not None:
        db.expire(existing)
    return changed


def mapping_for_business_month(db, platform, item_id, month):
    """Review shows this month's confirmed version, or its effective input version."""
    period=confirmation_period(month)
    own=mapping_period_query(db, platform, item_id, period.get("data_year"), period.get("data_month")).first()
    if own is not None:
        return own
    return db.query(ItemUrlMapping).filter(
        ItemUrlMapping.platform==platform, ItemUrlMapping.item_id==item_id,
        enabled_expression(month, current_month_default=False),
    ).order_by(*mapping_priority(month)).first()
