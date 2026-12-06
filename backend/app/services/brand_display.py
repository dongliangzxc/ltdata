"""Shared display/export fallback; never mutate stored identity fields."""


def first_brand_text(*values: str | None) -> str | None:
    for value in values:
        if value is not None and value.strip():
            return value.strip()
    return None
