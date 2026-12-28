"""One policy shared by management filters and both matching entry points."""
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import and_, or_, false, func, case
from fastapi import HTTPException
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
    automatic = and_(ItemUrlMapping.data_year == prior // 100, ItemUrlMapping.data_month == prior % 100) if prior else false()
    if month is None and not current_month_default:
        # Compatibility for legacy, unperiodized tasks and manually assigned links.
        return and_(ItemUrlMapping.is_enabled == 1, ItemUrlMapping.enablement_auto == 0,
                    ItemUrlMapping.data_year.is_(None), ItemUrlMapping.data_month.is_(None))
    return and_(ItemUrlMapping.is_enabled == 1, func.coalesce(automatic, false()))


def is_mapping_enabled(mapping, month: int | None = None) -> bool:
    prior = previous_month(processing_month(month))
    return bool(mapping.is_enabled and (
        prior and mapping.data_year == prior // 100 and mapping.data_month == prior % 100
    ))


def confirmation_period(month: int | None) -> dict:
    """Use the confirmed data's business month; never guess from wall-clock time."""
    if month is not None and 101 <= month <= 999912 and 1 <= month % 100 <= 12:
        return {"data_year": month // 100, "data_month": month % 100}
    return {}


def mapping_priority(month: int | None):
    """Stable ordering within the eligible period."""
    prior = previous_month(month) if month is not None else None
    exact = ItemUrlMapping.data_period == prior if prior else false()
    return (case((exact, 0), (or_(ItemUrlMapping.data_year.is_(None), ItemUrlMapping.data_month.is_(None)), 1), else_=2),
            ItemUrlMapping.data_period.desc(), ItemUrlMapping.id.desc())
