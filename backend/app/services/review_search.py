"""Keyword semantics shared by review queues, counters and filtered archives."""
import re

from sqlalchemy import or_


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
