"""One policy shared by management filters and both matching entry points."""
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import and_, or_, false, func, case, exists
from fastapi import HTTPException
from sqlalchemy.orm import object_session
from app.models.schemas import ItemUrlMapping


def processing_month(value: int | None = None) -> int:
    if value is None:
        now = datetime.now(ZoneInfo("Asia/Shanghai"))
        return now.year * 100 + now.month
    if not (101 <= value <= 999912 and 1 <= value % 100 <= 12):
        raise HTTPException(422, "处理月份须为有效年月，如 202611")
    return value


def previous_month(value: int) -> int | None:
    value = processing_month(value)
    year, month = divmod(value, 100)
    return year * 100 + month - 1 if month > 1 else ((year - 1) * 100 + 12 if year > 1 else None)


def enabled_expression(month: int | None = None, *, current_month_default: bool = True):
    prior = previous_month(processing_month(month)) if month is not None or current_month_default else None
    automatic = false()
    if prior:
        previous = ItemUrlMapping.__table__.alias("previous_url_mapping")
        # Presence, including an explicitly disabled version, suppresses the
        # undated fallback. Never bypass a user's exclusion of that month's URL.
        has_previous = exists().where(
            previous.c.platform == ItemUrlMapping.platform,
            previous.c.item_id == ItemUrlMapping.item_id,
            previous.c.data_period == prior,
        ).correlate(ItemUrlMapping.__table__)
        undated = or_(ItemUrlMapping.data_year.is_(None), ItemUrlMapping.data_month.is_(None))
        automatic = or_(ItemUrlMapping.data_period == prior, and_(undated, ~has_previous))
    return and_(ItemUrlMapping.is_enabled == 1, or_(ItemUrlMapping.enablement_auto == 0, func.coalesce(automatic, false())))


def is_mapping_enabled(mapping, month: int | None = None) -> bool:
    prior = previous_month(processing_month(month))
    if not mapping.is_enabled:
        return False
    if not mapping.enablement_auto:
        return True
    if not prior:
        return False
    if mapping.data_year is not None and mapping.data_month is not None:
        return mapping.data_year * 100 + mapping.data_month == prior
    db = object_session(mapping)
    # Missing dates need database context: never guess when handed a detached row.
    if db is None:
        return False
    return not db.query(ItemUrlMapping.id).filter(
        ItemUrlMapping.platform == mapping.platform, ItemUrlMapping.item_id == mapping.item_id,
        ItemUrlMapping.data_period == prior,
    ).first()


def confirmation_period(month: int | None) -> dict:
    """Use the confirmed data's business month; never guess from wall-clock time."""
    if month is not None and 101 <= month <= 999912 and 1 <= month % 100 <= 12:
        return {"data_year": month // 100, "data_month": month % 100}
    return {}


def mapping_priority(month: int | None):
    """Prefer the target previous month, then unknown dates, then manual versions."""
    prior = previous_month(month) if month is not None else None
    exact = ItemUrlMapping.data_period == prior if prior else false()
    return (case((exact, 0), (or_(ItemUrlMapping.data_year.is_(None), ItemUrlMapping.data_month.is_(None)), 1), else_=2),
            ItemUrlMapping.data_period.desc(), ItemUrlMapping.id.desc())
