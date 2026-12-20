"""Keyword semantics shared by review queues, counters and filtered archives."""
import json
import re

from fastapi import HTTPException
from sqlalchemy import or_

from app.models.schemas import RawDataRecord


def search_terms(keyword: str | None) -> list[str]:
    """Split pasted lists, ignoring empty and duplicate terms, preserving IDs as text."""
    return list(dict.fromkeys(term for term in re.split(r"[\s,，;；、]+", keyword or "") if term))


def contains_any(columns, keyword: str | None):
    terms = search_terms(keyword)
    if not terms:
        return None
    # Escape LIKE metacharacters so pasted IDs/brands are literal substrings.
    patterns = ["%" + term.replace("/", "//").replace("%", "/%").replace("_", "/_") + "%" for term in terms]
    return or_(*(column.ilike(pattern, escape="/") for column in columns for pattern in patterns))


def field_keywords(allowed: set[str], search_by: str, keyword: str | None,
                   search_filters: str | None, *, split_terms: bool = True) -> dict[str, str]:
    """Decode the same field map for GETs and batch filters. Keep older single-field clients."""
    if search_filters is None:
        values = {search_by if search_by in allowed else "item_name": keyword or ""}
    else:
        try:
            values = json.loads(search_filters)
        except (TypeError, ValueError, RecursionError):
            raise HTTPException(422, "筛选条件格式错误") from None
        if (not isinstance(values, dict) or not values or keyword
                or not values.keys() <= allowed or not all(isinstance(v, str) for v in values.values())):
            raise HTTPException(422, "请使用支持的搜索字段和文本关键词")
    return {key: value.strip() for key, value in values.items()
            if (search_terms(value) if split_terms else value.strip())}


def apply_ranges(q, filters):
    """Apply inclusive price and sales bounds before aggregation, sorting or pagination."""
    for key, column in (("price", RawDataRecord.price), ("sales", RawDataRecord.sales_qty)):
        lower, upper = filters.get(key + "_min"), filters.get(key + "_max")
        if lower is not None:
            q = q.filter(column >= lower)
        if upper is not None:
            q = q.filter(column <= upper)
    return q
